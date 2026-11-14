package dev.moggr.launcher

import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.AutomaticGainControl
import android.media.audiofx.NoiseSuppressor
import android.os.PowerManager
import android.os.SystemClock
import android.util.Log
import com.k2fsa.sherpa.onnx.FeatureConfig
import com.k2fsa.sherpa.onnx.KeywordSpotter
import com.k2fsa.sherpa.onnx.KeywordSpotterConfig
import com.k2fsa.sherpa.onnx.OnlineModelConfig
import com.k2fsa.sherpa.onnx.OnlineTransducerModelConfig

private const val RATE = 16_000
private const val CHUNK = 3_200 // 200 ms of audio per read
private const val PREROLL = 2   // chunks from just before a sound, so the "Hey" of "Hey Zoro" isn't clipped
private const val CLIP_PREROLL = 6 // 1.2 s before the hit go into a wake turn's recording: the wake phrase itself
// During a long sound (people talking, TV) one stream that has run for seconds misses a "Hey Zoro" said into it: on the
// same audio, offline, hits fell from ~75% to ~17% when the phrase came 1.4-3 s into the sound. So two streams take
// turns restarting every RESTART chunks of sound (with the pre-roll), and the phrase always lands early in one of them.
private const val RESTART = 6
// ponytail: 2 chunks (400 ms) for the deck to silence Zoro after a "Hey Zoro" mid-answer; set from U1's measurements.
private const val BARGE_SKIP = 2

/** 16-bit PCM to the -1..1 floats the keyword spotter expects, written into [out] (no allocation per chunk). */
fun pcmToFloat(buf: ShortArray, n: Int, out: FloatArray = FloatArray(n)): FloatArray {
    for (i in 0 until n) out[i] = buf[i] / 32768f
    return out
}

/** Root-mean-square level of a chunk, in 16-bit sample units (0..32768). */
fun rms(buf: ShortArray, n: Int): Double {
    var sum = 0.0
    for (i in 0 until n) sum += buf[i].toDouble() * buf[i]
    return if (n > 0) Math.sqrt(sum / n) else 0.0
}

/**
 * Skips wake-word inference while the room is silent: the model costs the same on silence as on speech.
 * Learns the room's noise floor from quiet chunks and opens on a chunk [margin] times above it (never below [min]),
 * then stays open for [hang] quieter chunks so the keyword's tail decodes.
 */
// ponytail: min 12 and margin 3 (+10 dB) are starting points; set them from the `kws stats` / `kws seg` logs.
class EnergyGate(@Volatile var min: Double = 12.0, @Volatile var margin: Double = 3.0, private val hang: Int = 8) {
    private var quiet = Int.MAX_VALUE
    private var loudRun = 0
    var floor = Double.NaN
        private set
    val isOpen get() = quiet <= hang
    val threshold get() = if (floor.isNaN()) min else maxOf(min, floor * margin)

    /** Feeds one chunk's level; true while that chunk should go to the spotter. */
    fun offer(level: Double): Boolean {
        val loud = level >= threshold
        loudRun = if (loud) loudRun + 1 else 0
        // Quiet chunks set the floor (it falls fast, rises slowly); 10 s of nonstop "sound" is the room itself (a fan, TV).
        if (!loud || loudRun > 50) {
            floor = if (floor.isNaN()) level else floor + (level - floor) * (if (level < floor) 0.3 else 0.02)
        }
        quiet = if (loud) 0 else if (quiet == Int.MAX_VALUE) quiet else quiet + 1
        return isOpen
    }

    /** A new recorder: forget the open/hang state, keep the learned room floor. */
    fun close() { quiet = Int.MAX_VALUE; loudRun = 0 }
}

/**
 * The wake word's evidence for tuning: one `kws seg` line per gate opening (hit=false rows are the misses) and a
 * `kws stats` line a minute (room floor, how often the gate is open, the loudest sound it stayed shut for).
 */
class KwsStats(private val log: (String) -> Unit = { Log.i("moggr", it) }, private val now: () -> Long = SystemClock::elapsedRealtime) {
    var decodeNs = 0L
    private var chunks = 0
    private var opened = 0
    private var closedMax = 0.0
    private var since = now()
    private var segAt = -1L
    private var segPeak = 0.0
    private var segSum = 0.0
    private var segN = 0

    fun chunk(level: Double, open: Boolean, gate: EnergyGate) {
        chunks++
        if (open) {
            if (segAt < 0) segAt = now()
            opened++; segN++; segSum += level; segPeak = maxOf(segPeak, level)
        } else closedMax = maxOf(closedMax, level)
        if (now() - since < 60_000) return
        log("kws stats floor=${gate.floor.toInt()} threshold=${gate.threshold.toInt()} open=${100 * opened / chunks}%" +
            " closedMax=${closedMax.toInt()} decode=${decodeNs / 1_000_000}ms")
        chunks = 0; opened = 0; closedMax = 0.0; decodeNs = 0; since = now()
    }

    /** The gate closed (hit=false), the keyword fired (hit=true), or the mic paused mid-sound (quietly: no line). */
    fun segEnd(hit: Boolean, quietly: Boolean = false) {
        if (segAt < 0) return
        if (!quietly) log("kws seg dur=${now() - segAt}ms peak=${segPeak.toInt()} mean=${(segSum / segN).toInt()} hit=$hit")
        segAt = -1; segPeak = 0.0; segSum = 0.0; segN = 0
    }
}

/**
 * A calibration keyword line for sherpa's createStream, e.g. "▁HE Y ▁ Z OR O :1.5 #0.20 @HEY_ZORO"; several keywords
 * are joined by "/". Checked here because a bad line reaches native code: every token must be the model's own.
 */
fun keywordLineOk(line: String, tokens: Set<String>): Boolean = line.isNotBlank() && line.split("/").all { kw ->
    val parts = kw.trim().split(Regex("\\s+"))
    parts.any { it in tokens } && parts.all { p ->
        when (p.firstOrNull()) {
            ':' -> p.drop(1).toFloatOrNull()?.let { it > 0f } == true
            '#' -> p.drop(1).toFloatOrNull()?.let { it > 0f && it < 1f } == true
            '@' -> p.length > 1
            else -> p in tokens
        }
    }
}

/**
 * When a wake turn's recording ends, fed one 200 ms chunk level (PCM RMS) at a time: "wait", "done" (speech, then
 * [endSilenceMs] of quiet, or [maxMs]) or "none" (no speech within [noSpeechMs]). Mirrors the deck's `vadStep`.
 * Right after the hit come the end of "Zoro" and the chime, which reaches the mic ~200-600 ms late (measured on the
 * Moto), so nothing counts as your question until the first quiet chunk after [chimeMs]; sound that runs on unbroken
 * past [runOnMs] is a question said in one breath with the wake word.
 */
class TurnEndpointer(private val chunkMs: Int = 200, private val minLevel: Double = 131.0, private val startRatio: Double = 2.5,
                     private val endSilenceMs: Int = 400, private val noSpeechMs: Int = 6000, private val maxMs: Int = 15000,
                     private val chimeMs: Int = 400, private val runOnMs: Int = 1200) {
    var elapsed = 0
        private set
    var speechAt = -1
        private set
    private var lastLoud = 0
    private var settled = false // the wake phrase's tail and the chime are over

    fun step(level: Double, floor: Double): String {
        elapsed += chunkMs
        val loud = level > maxOf(minLevel, if (floor.isNaN()) 0.0 else floor * startRatio)
        if (!loud && elapsed > chimeMs) settled = true
        if (loud) {
            lastLoud = elapsed
            if (speechAt < 0 && (settled || elapsed >= runOnMs)) speechAt = elapsed
        }
        if (speechAt < 0) return if (elapsed >= noSpeechMs) "none" else "wait"
        return if (elapsed >= maxMs || elapsed - lastLoud >= endSilenceMs) "done" else "wait"
    }
}

/**
 * The "I'm listening" chime (the deck's 660 -> 880 Hz sweep, ~180 ms), as 16-bit PCM. The phone plays it the moment
 * the wake word fires (it reaches the mic ~200-600 ms later), and [TurnEndpointer] waits for it to pass. Played by the
 * page it came even later, counted as the start of your question, and the recording ended before you spoke.
 */
fun chimePcm(rate: Int = 48_000): ShortArray {
    var phase = 0.0
    return ShortArray(rate * 2 / 10) { i ->
        val t = i.toDouble() / rate
        phase += 2 * Math.PI * (if (t < 0.12) 660 + 220 * t / 0.12 else 880.0) / rate
        val env = if (t < 0.02) t / 0.02 else maxOf(0.0, 1 - (t - 0.02) / 0.16)
        (Math.sin(phase) * env * 0.2 * 32767).toInt().toShort()
    }
}

/** 16-bit mono PCM chunks as one WAV file. */
fun wavBytes(chunks: List<ShortArray>, rate: Int = 16_000): ByteArray {
    val samples = chunks.sumOf { it.size }
    val b = java.nio.ByteBuffer.allocate(44 + samples * 2).order(java.nio.ByteOrder.LITTLE_ENDIAN)
    b.put("RIFF".toByteArray()).putInt(36 + samples * 2).put("WAVE".toByteArray())
    b.put("fmt ".toByteArray()).putInt(16).putShort(1).putShort(1).putInt(rate).putInt(rate * 2).putShort(2).putShort(16)
    b.put("data".toByteArray()).putInt(samples * 2)
    for (c in chunks) for (x in c) b.putShort(x)
    return b.array()
}

/** True when a paused listener has been paused so long that the web shell probably never resumed it. */
fun pausedTooLong(pausedAt: Long, now: Long, limitMs: Long = 90_000) = now - pausedAt > limitMs

/**
 * Listens on the microphone for "Hey Zoro" entirely on the phone (sherpa-onnx keyword spotting).
 * On a hit it frees the mic and asks HomeActivity to start a voice turn in the web shell.
 */
class WakeWordService : Service() {
    companion object {
        const val ACTION_WAKE = "dev.moggr.launcher.WAKE"
        const val ACTION_STOP = "dev.moggr.launcher.STOP" // "stop Zoro" while Zoro is talking or thinking
        const val EXTRA_AT = "at" // when the wake word fired, so a relaunch can't replay an old wake
        const val ACTION_TURN_AUDIO = "dev.moggr.launcher.TURN_AUDIO" // the wake turn's recording is ready (or empty)
        const val EXTRA_OUTCOME = "outcome" // "done" (a WAV is waiting), "none" (no speech), "cancel"
        private const val EXTRA_CANCEL_TURN = "cancelTurn"
        @Volatile private var cancelTurn = false

        fun turnFile(ctx: Context, at: Long) = java.io.File(ctx.cacheDir, "turn-$at.wav") // cacheDir is shared by both processes

        /** A tap while a wake turn is being recorded: stop and send nothing. */
        fun requestCancelTurn(ctx: Context) {
            ctx.startService(Intent(ctx, WakeWordService::class.java).putExtra(EXTRA_CANCEL_TURN, true))
        }
        @Volatile private var listening = true
        @Volatile private var busy = false // Zoro is talking or thinking: "stop Zoro" counts, a bare "Zoro" doesn't
        @Volatile private var pausedAt = 0L
        @Volatile private var asleep = false // Sleep on the deck: the mic stays off, whatever `listening` says

        private const val EXTRA_SLEEP = "sleep"

        private const val EXTRA_LISTEN = "listen"
        private const val EXTRA_BUSY = "busy"
        private const val EXTRA_GATE_MIN = "gateMin"
        private const val EXTRA_GATE_MARGIN = "gateMargin"
        private const val EXTRA_KEYWORDS = "keywords"
        @Volatile private var gateMin = Double.NaN
        @Volatile private var gateMargin = Double.NaN
        @Volatile private var keywords = "" // calibration override; "" = kws/keywords.txt
        @Volatile private var retune = false // a new keyword line: the loop starts a fresh stream with it

        /** Calibration: new gate settings (NaN keeps the current one) and keyword line ("" keeps it) from the deck. */
        fun requestTune(ctx: Context, min: Double, margin: Double, keywords: String = "") {
            ctx.startService(Intent(ctx, WakeWordService::class.java)
                .putExtra(EXTRA_GATE_MIN, min).putExtra(EXTRA_GATE_MARGIN, margin).putExtra(EXTRA_KEYWORDS, keywords))
        }

        /** From the launcher process: the service runs in its own process, so state travels as an intent. */
        fun requestListening(ctx: Context, on: Boolean, busy: Boolean = false) {
            ctx.startService(Intent(ctx, WakeWordService::class.java).putExtra(EXTRA_LISTEN, on).putExtra(EXTRA_BUSY, busy))
        }

        /** Inside the service process only. */
        private fun setListening(on: Boolean) {
            if (!on && listening) pausedAt = SystemClock.elapsedRealtime()
            listening = on
        }

        /** Sleep: nothing listens for "Hey Zoro" until the deck is woken by hand. */
        fun requestSleep(ctx: Context, on: Boolean) {
            ctx.startService(Intent(ctx, WakeWordService::class.java).putExtra(EXTRA_SLEEP, on))
        }

        /** Also re-sends the deck's sleep state, so a restarted launcher and the service agree. */
        fun start(ctx: Context, asleep: Boolean) =
            ctx.startForegroundService(Intent(ctx, WakeWordService::class.java).putExtra(EXTRA_SLEEP, asleep))
    }

    @Volatile private var running = true
    private val tokens by lazy { assets.open("kws/tokens.txt").bufferedReader().readLines().map { it.substringBefore(' ') }.toSet() }
    private var worker: Thread? = null
    private var screenLock: PowerManager.WakeLock? = null // held in a field so GC can't release it early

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
        if (intent?.hasExtra(EXTRA_SLEEP) == true) {
            val on = intent.getBooleanExtra(EXTRA_SLEEP, false)
            if (on != asleep) Log.i("moggr", "kws asleep=$on")
            asleep = on
        }
        if (intent?.getBooleanExtra(EXTRA_CANCEL_TURN, false) == true) cancelTurn = true
        if (intent?.hasExtra(EXTRA_LISTEN) == true) {
            setListening(intent.getBooleanExtra(EXTRA_LISTEN, true))
            busy = intent.getBooleanExtra(EXTRA_BUSY, false)
        }
        if (intent?.hasExtra(EXTRA_GATE_MIN) == true) {
            intent.getDoubleExtra(EXTRA_GATE_MIN, Double.NaN).takeIf { it > 0 }?.let { gateMin = it }
            intent.getDoubleExtra(EXTRA_GATE_MARGIN, Double.NaN).takeIf { it > 0 }?.let { gateMargin = it }
            Log.i("moggr", "kws tune min=$gateMin margin=$gateMargin")
        }
        intent?.getStringExtra(EXTRA_KEYWORDS)?.trim()?.takeIf { it.isNotEmpty() && it != keywords }?.let { line ->
            if (keywordLineOk(line, tokens)) { keywords = line; retune = true; Log.i("moggr", "kws keywords=$line") }
            else Log.w("moggr", "kws keywords rejected: $line")
        }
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

    /** The owner-trained wake model, or null when its files aren't in this build (they stay out of git) or it fails. */
    private fun ownerWake(): OwnerWake? = runCatching {
        fun a(f: String) = assets.open("owner-kws/$f").use { it.readBytes() }
        OwnerWake(a("melspectrogram.onnx"), a("embedding_model.onnx"), a("owner.onnx"))
    }.onFailure { Log.w("moggr", "kws owner model off", it) }.getOrNull()

    @SuppressLint("MissingPermission") // started only after RECORD_AUDIO is granted (HomeActivity)
    private fun loop() {
        val kws = spotter()
        val owner = ownerWake()
        var ownerMax = 0f // this sound's best owner-model score, logged to tune its threshold
        Log.i("moggr", "kws model=fp32 owner=${owner != null} keywords=" + keywords.ifEmpty { assets.open("kws/keywords.txt").bufferedReader().readText().trim() })
        val streams = arrayOf(kws.createStream(keywords), kws.createStream(keywords))
        fun fresh(j: Int) { streams[j].release(); streams[j] = kws.createStream(keywords) }
        var soundChunks = 0 // chunks since the gate opened
        val buf = ShortArray(CHUNK)
        val ring = Array(PREROLL + 1) { FloatArray(CHUNK) } // the current chunk plus the pre-roll before it
        val clipRing = Array(CLIP_PREROLL) { ShortArray(CHUNK) } // raw audio before a hit, for the wake turn's recording
        var clipSlot = 0
        var clipFilled = 0
        var slot = 0
        val gate = EnergyGate()
        var unfed = 0 // chunks in the ring that the spotter hasn't seen yet
        var peak = 0.0
        var retryMs = 1_000L
        val stats = KwsStats()
        var rec: AudioRecord? = null
        var segAudio: ArrayList<ShortArray>? = null // debug only: this sound's audio, see dumpSeg
        while (running) {
            if (!listening && pausedTooLong(pausedAt, SystemClock.elapsedRealtime())) listening = true
            if (asleep || !listening) {
                rec?.release(); rec = null
                Thread.sleep(if (asleep) 500 else 100)
                continue
            }
            if (rec == null) {
                val r = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE,
                    AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, CHUNK * 2 * 4)
                if (r.state != AudioRecord.STATE_INITIALIZED) {
                    r.release(); Thread.sleep(retryMs); retryMs = minOf(retryMs * 2, 30_000L); continue
                }
                r.startRecording()
                rec = r
                fresh(0); fresh(1); soundChunks = 0 // fresh decoder state after a pause
                gate.close(); unfed = 0; peak = 0.0; owner?.reset(); ownerMax = 0f; stats.segEnd(hit = false, quietly = true) // nothing stale reaches the new stream
                logCapture(r)
            }
            val n = readChunk(rec, buf) { listening && !asleep }
            if (n < 0) { // a broken recorder: recreate it, backing off instead of spinning
                rec.release(); rec = null
                Thread.sleep(retryMs); retryMs = minOf(retryMs * 2, 30_000L)
                continue
            }
            if (n < CHUNK) continue // paused or stopping mid-chunk: the loop top handles it
            retryMs = 1_000L
            slot = (slot + 1) % ring.size
            pcmToFloat(buf, n, ring[slot])
            owner?.push(buf, n) // also while the gate is closed: the model needs the 2 s before a sound too
            buf.copyInto(clipRing[clipSlot]); clipSlot = (clipSlot + 1) % clipRing.size; clipFilled = minOf(clipFilled + 1, clipRing.size)
            val level = rms(buf, n)
            if (!gateMin.isNaN()) gate.min = gateMin
            if (!gateMargin.isNaN()) gate.margin = gateMargin
            val wasOpen = gate.isOpen
            val open = gate.offer(level)
            stats.chunk(level, open, gate)
            if (open && !wasOpen) segAudio = if (debugDir.isDirectory)
                ArrayList((minOf(clipFilled, PREROLL + 1) downTo 1).map { k -> clipRing[(clipSlot - k + clipRing.size) % clipRing.size].copyOf() })
            else null
            else if (open) segAudio?.takeIf { it.size < 40 }?.add(buf.copyOf())
            if (retune) { retune = false; fresh(0); fresh(1); soundChunks = 0 }
            if (!open) {
                if (wasOpen) { // gate closed without a hit: a "Hey Zoro" the spotter missed?
                    stats.segEnd(hit = false)
                    if (owner != null) Log.i("moggr", "kws owner max=$ownerMax")
                    dumpSeg(segAudio, "miss", peak); segAudio = null
                    // fresh streams: the spotter never sees the silence it skipped, so two sounds must not decode as one
                    fresh(0); fresh(1); soundChunks = 0
                }
                unfed = minOf(unfed + 1, PREROLL); peak = 0.0; ownerMax = 0f; continue
            }
            peak = maxOf(peak, level)
            if (soundChunks > 0 && soundChunks % RESTART == 0) { // one stream's turn to start over, from the pre-roll
                val j = (soundChunks / RESTART) % 2
                fresh(j)
                for (k in PREROLL downTo 1) streams[j].acceptWaveform(ring[(slot - k + ring.size) % ring.size], RATE)
            }
            // Just opened: feed the unseen pre-roll first, oldest to newest; then (k = 0) this chunk.
            for (k in unfed downTo 0) streams[0].acceptWaveform(ring[(slot - k + ring.size) % ring.size], RATE)
            unfed = 0
            if (soundChunks >= RESTART) streams[1].acceptWaveform(ring[slot], RATE)
            soundChunks++
            var hit = ""
            val t = System.nanoTime()
            for (st in if (soundChunks > RESTART) streams else arrayOf(streams[0])) {
                while (hit.isBlank() && kws.isReady(st)) {
                    kws.decode(st)
                    hit = kws.getResult(st).keyword // must be read after every decode step, or it's lost
                }
            }
            if (hit.isBlank() && owner != null) {
                val s = runCatching { owner.score() }.onFailure { Log.w("moggr", "kws owner score failed", it) }.getOrDefault(0f)
                ownerMax = maxOf(ownerMax, s)
                if (s >= OwnerWake.THRESHOLD) hit = "OWNER"
            }
            stats.decodeNs += System.nanoTime() - t
            if (hit == "STOP_ZORO" || (hit == "ZORO" && busy)) {
                // "stop Zoro" only means something while Zoro talks or thinks; a bare "Zoro" then is likely Zoro itself
                if (hit == "STOP_ZORO" && busy) startActivity(Intent(this, HomeActivity::class.java).setAction(ACTION_STOP)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                Log.i("moggr", "kws ${if (hit == "STOP_ZORO" && busy) "stop" else "skip"} kw=$hit busy=$busy peak=${peak.toInt()}")
                stats.segEnd(hit = true)
                fresh(0); fresh(1); soundChunks = 0
                continue
            }
            if (hit.isNotBlank()) {
                val at = SystemClock.elapsedRealtime()
                stats.segEnd(hit = true)
                dumpSeg(segAudio, "hit", peak); segAudio = null
                Log.i("moggr", "kws hit turn=w$at kw=$hit peak=${peak.toInt()} floor=${gate.floor.toInt()} owner=$ownerMax")
                chime()
                wakeScreen()
                startActivity(Intent(this, HomeActivity::class.java).setAction(ACTION_WAKE)
                    .putExtra(EXTRA_AT, at)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                // Keep recording straight into the question: no gap while the page would open its own mic.
                // Over Zoro's own voice the pre-roll is mostly Zoro: keep only what's said after the deck has stopped it.
                val barging = busy
                val pre = if (barging) emptyList()
                    else (clipFilled downTo 1).map { k -> clipRing[(clipSlot - k + clipRing.size) % clipRing.size].copyOf() }
                // Right after a start the gate may not know the room yet (NaN): then the quietest moment just before
                // "Hey Zoro" is the room, or room noise reads as your question and the turn records the full 15 s.
                val floor = gate.floor.takeUnless { it.isNaN() } ?: pre.minOfOrNull { rms(it, it.size) } ?: 200.0
                val outcome = captureTurn(rec, buf, pre, floor, at, skip = if (barging) BARGE_SKIP else 0)
                setListening(false) // free the mic; the web shell turns us back on when the conversation ends
                rec.release(); rec = null
                clipFilled = 0
                startActivity(Intent(this, HomeActivity::class.java).setAction(ACTION_TURN_AUDIO)
                    .putExtra(EXTRA_AT, at).putExtra(EXTRA_OUTCOME, outcome)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            }
        }
        rec?.release()
        streams.forEach { it.release() }
        kws.release()
        owner?.close()
    }

    /** Fills [buf] with one chunk while [go] holds; a short read is completed by the next, so no audio is dropped. */
    private fun readChunk(rec: AudioRecord, buf: ShortArray, go: () -> Boolean): Int {
        var n = 0
        while (n < CHUNK && running && go()) {
            val got = rec.read(buf, n, CHUNK - n)
            if (got < 0) return got
            if (got == 0) Thread.sleep(10) else n += got
        }
        return n
    }

    /** Records the wake turn (the pre-roll, then the question) until it ends; writes the WAV on "done". */
    private fun captureTurn(rec: AudioRecord, buf: ShortArray, pre: List<ShortArray>, floor: Double, at: Long,
                            skip: Int = 0): String {
        var skipping = skip // chunks dropped while the deck stops Zoro's voice (barge-in)
        cancelTurn = false
        val chunks = ArrayList(pre)
        val ep = TurnEndpointer()
        val levels = StringBuilder()
        var outcome = "none"
        while (running && !asleep) {
            if (cancelTurn) { outcome = "cancel"; break }
            val n = readChunk(rec, buf) { !asleep && !cancelTurn }
            if (n < CHUNK) { if (n < 0 || !cancelTurn) break else continue }
            if (skipping > 0) { skipping--; continue }
            chunks.add(buf.copyOf())
            val level = rms(buf, n)
            if (levels.length < 120) levels.append(level.toInt()).append(' ')
            val step = ep.step(level, floor)
            if (step != "wait") { outcome = step; break }
        }
        if (outcome == "done") runCatching { turnFile(this, at).writeBytes(wavBytes(chunks)) }.onFailure { outcome = "none" }
        Log.i("moggr", "kws capture turn=w$at outcome=$outcome dur=${ep.elapsed}ms speechAt=${ep.speechAt}ms pre=${pre.size} floor=${floor.toInt()} levels=$levels")
        return outcome
    }

    private fun logCapture(r: AudioRecord) {
        val raw = getSystemService(AudioManager::class.java)?.getProperty(AudioManager.PROPERTY_SUPPORT_AUDIO_SOURCE_UNPROCESSED)
        Log.i("moggr", "kws rec src=VOICE_RECOGNITION rate=$RATE session=${r.audioSessionId} agc=${AutomaticGainControl.isAvailable()}" +
            " ns=${NoiseSuppressor.isAvailable()} aec=${AcousticEchoCanceler.isAvailable()} unprocessed=$raw")
    }

    private val debugDir by lazy { java.io.File(cacheDir, "kws-debug") }

    /** Debug only, on when `adb shell run-as dev.moggr.launcher mkdir cache/kws-debug` exists: every sound the spotter
     *  heard as a WAV named by result (hit/miss) and peak, for tuning the wake word on real audio. Keeps the newest 80. */
    private fun dumpSeg(seg: List<ShortArray>?, result: String, peak: Double) {
        if (seg.isNullOrEmpty()) return
        runCatching {
            java.io.File(debugDir, "${System.currentTimeMillis()}-$result-${peak.toInt()}.wav").writeBytes(wavBytes(seg))
            debugDir.listFiles()?.sortedBy { it.name }?.dropLast(80)?.forEach { it.delete() }
        }
    }

    /** Plays [chimePcm] without blocking (a static track starts in a few ms); released once it has finished. */
    private fun chime() = runCatching {
        val pcm = chimePcm()
        val t = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA) // same volume as the deck's sounds
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
            .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT).setSampleRate(48_000)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setTransferMode(AudioTrack.MODE_STATIC).setBufferSizeInBytes(pcm.size * 2).build()
        t.write(pcm, 0, pcm.size)
        t.play()
        Thread { Thread.sleep(600); t.release() }.start()
    }.onFailure { Log.w("moggr", "kws chime failed", it) }

    /** Lights the screen if it's off, so "Hey Zoro" works in the dark; it then follows moggr's own screen policy. */
    @Suppress("DEPRECATION") // ACQUIRE_CAUSES_WAKEUP still works on Android 12 and needs no device-admin rights
    private fun wakeScreen() {
        val pm = getSystemService(PowerManager::class.java) ?: return
        if (pm.isInteractive) return
        screenLock = pm.newWakeLock(PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP, "moggr:wake")
            .apply { acquire(10_000) }
    }
}
