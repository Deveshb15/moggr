package dev.moggr.launcher

import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.SystemClock
import android.util.Log
import com.k2fsa.sherpa.onnx.FeatureConfig
import com.k2fsa.sherpa.onnx.KeywordSpotter
import com.k2fsa.sherpa.onnx.KeywordSpotterConfig
import com.k2fsa.sherpa.onnx.OnlineModelConfig
import com.k2fsa.sherpa.onnx.OnlineTransducerModelConfig

private const val RATE = 16_000
private const val CHUNK = 1_600 // 100 ms of audio per read

/** 16-bit PCM to the -1..1 floats the keyword spotter expects. */
fun pcmToFloat(buf: ShortArray, n: Int) = FloatArray(n) { buf[it] / 32768f }

/** True when a paused listener has been paused so long that the web shell probably never resumed it. */
fun pausedTooLong(pausedAt: Long, now: Long, limitMs: Long = 90_000) = now - pausedAt > limitMs

/**
 * Listens on the microphone for "Hey Zoro" entirely on the phone (sherpa-onnx keyword spotting).
 * On a hit it frees the mic and asks HomeActivity to start a voice turn in the web shell.
 */
class WakeWordService : Service() {
    companion object {
        const val ACTION_WAKE = "dev.moggr.launcher.WAKE"
        @Volatile private var listening = true
        @Volatile private var pausedAt = 0L

        private const val EXTRA_LISTEN = "listen"

        /** From the launcher process: the service runs in its own process, so state travels as an intent. */
        fun requestListening(ctx: Context, on: Boolean) {
            ctx.startService(Intent(ctx, WakeWordService::class.java).putExtra(EXTRA_LISTEN, on))
        }

        /** Inside the service process only. */
        private fun setListening(on: Boolean) {
            if (!on && listening) pausedAt = SystemClock.elapsedRealtime()
            listening = on
        }

        fun start(ctx: Context) = ctx.startForegroundService(Intent(ctx, WakeWordService::class.java))
    }

    @Volatile private var running = true
    private var worker: Thread? = null

    override fun onBind(intent: Intent?) = null

    override fun onCreate() {
        super.onCreate()
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel("wake", "Zoro wake word", NotificationManager.IMPORTANCE_MIN))
        val note = Notification.Builder(this, "wake")
            .setContentTitle("Listening for “Hey Zoro”")
            .setSmallIcon(R.mipmap.ic_launcher)
            .setOngoing(true)
            .build()
        startForeground(1, note, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        worker = Thread(::loop, "zoro-wake").also { it.start() }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.hasExtra(EXTRA_LISTEN) == true) setListening(intent.getBooleanExtra(EXTRA_LISTEN, true))
        return START_STICKY
    }

    override fun onDestroy() {
        running = false
        worker?.join(500)
        super.onDestroy()
    }

    private fun spotter() = KeywordSpotter(
        assets,
        KeywordSpotterConfig(
            featConfig = FeatureConfig(sampleRate = RATE, featureDim = 80),
            modelConfig = OnlineModelConfig(
                transducer = OnlineTransducerModelConfig(
                    encoder = "kws/encoder.onnx", decoder = "kws/decoder.onnx", joiner = "kws/joiner.onnx"),
                tokens = "kws/tokens.txt",
                numThreads = 1,
                modelType = "zipformer2",
            ),
            keywordsFile = "kws/keywords.txt",
        ),
    )

    @SuppressLint("MissingPermission") // started only after RECORD_AUDIO is granted (HomeActivity)
    private fun loop() {
        val kws = spotter()
        var stream = kws.createStream("")
        val buf = ShortArray(CHUNK)
        var rec: AudioRecord? = null
        while (running) {
            if (!listening && pausedTooLong(pausedAt, SystemClock.elapsedRealtime())) listening = true
            if (!listening) {
                rec?.release(); rec = null
                Thread.sleep(100)
                continue
            }
            if (rec == null) {
                val r = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE,
                    AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, CHUNK * 2 * 4)
                if (r.state != AudioRecord.STATE_INITIALIZED) { r.release(); Thread.sleep(1000); continue }
                r.startRecording()
                rec = r
                stream.release(); stream = kws.createStream("") // fresh decoder state after a pause
            }
            val n = rec.read(buf, 0, buf.size)
            if (n <= 0) { Thread.sleep(50); continue }
            val samples = pcmToFloat(buf, n)
            stream.acceptWaveform(samples, RATE)
            var hit = ""
            while (hit.isBlank() && kws.isReady(stream)) {
                kws.decode(stream)
                hit = kws.getResult(stream).keyword // must be read after every decode step, or it's lost
            }
            if (hit.isNotBlank()) {
                Log.i("moggr", "wake word: $hit")
                kws.reset(stream)
                setListening(false) // free the mic; the web shell turns us back on when the turn ends
                rec.release(); rec = null
                startActivity(Intent(this, HomeActivity::class.java).setAction(ACTION_WAKE)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            }
        }
        rec?.release()
        stream.release()
        kws.release()
    }
}
