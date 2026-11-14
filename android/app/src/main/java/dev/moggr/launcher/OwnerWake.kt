package dev.moggr.launcher

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import java.nio.FloatBuffer

/**
 * "Hey Zoro" as the owner says it: a classifier trained on the owner's own attempts (openWakeWord-style: melspectrogram →
 * shared speech embedding → small MLP), run beside the generic keyword spotter, which misses the owner's fused "Ezoro".
 * Every chunk goes in through [push], also while the gate is closed; [score] looks at the last 2 s.
 * Contract (from training): int16-unit samples, mel 197×32 scaled /10+2, sixteen 76-frame patches every 8 frames.
 */
// ponytail: trained on one 30-min session; false wakes are measured only over ~13 min of room audio. Watch the
// `kws hit kw=OWNER` lines, and retrain on more of the owner's attempts and room hours before relying on it alone.
class OwnerWake(mel: ByteArray, embedding: ByteArray, classifier: ByteArray) : AutoCloseable {
    private val env = OrtEnvironment.getEnvironment()
    private val opts = OrtSession.SessionOptions().apply { setIntraOpNumThreads(1); setInterOpNumThreads(1) }
    private val melS = env.createSession(mel, opts)
    private val embS = env.createSession(embedding, opts)
    private val clfS = env.createSession(classifier, opts)
    private val ring = FloatArray(WINDOW)
    private var filled = 0
    private var total = 0L // samples pushed: places each mel frame in absolute time
    // Embeddings by absolute start frame. A patch's embedding depends only on its own 76 frames, and the window moves 20
    // frames per chunk, so two chunks on (40 = 5 patches) 11 of the 16 are already here: ~3× less work, same numbers.
    private val cache = HashMap<Long, FloatArray>()

    /** Appends one chunk (oldest samples drop off the front). */
    fun push(buf: ShortArray, n: Int) {
        ring.copyInto(ring, 0, n, WINDOW)
        for (i in 0 until n) ring[WINDOW - n + i] = buf[i].toFloat()
        filled = minOf(filled + n, WINDOW)
        total += n
    }

    /** Forget the audio so far: after the mic restarts, old sound must not join new sound. */
    fun reset() { filled = 0; cache.clear() }

    /** The model's confidence that the last 2 s end in "Hey Zoro", or 0 before 2 s of audio have arrived. */
    fun score(): Float {
        if (filled < WINDOW) return 0f
        val spec = run(melS, "input", ring, longArrayOf(1, WINDOW.toLong()))
        check(spec.size == FRAMES * BANDS) { "mel output ${spec.size}" }
        if (total % HOP != 0L) cache.clear() // off the frame grid: frames don't line up with cached ones
        val f0 = (total - WINDOW) / HOP
        val todo = (0 until PATCHES).filter { f0 + it * STEP !in cache }
        if (todo.isNotEmpty()) {
            val patches = FloatArray(todo.size * PATCH * BANDS)
            for ((i, p) in todo.withIndex()) for (t in 0 until PATCH) for (b in 0 until BANDS)
                patches[(i * PATCH + t) * BANDS + b] = spec[(p * STEP + t) * BANDS + b] / 10f + 2f
            val e = run(embS, "input_1", patches, longArrayOf(todo.size.toLong(), PATCH.toLong(), BANDS.toLong(), 1))
            for ((i, p) in todo.withIndex()) cache[f0 + p * STEP] = e.copyOfRange(i * EMB, (i + 1) * EMB)
        }
        cache.keys.removeAll { it < f0 - 2 * 20 } // keep two chunks back
        val z = FloatArray(PATCHES * EMB)
        for (p in 0 until PATCHES) cache.getValue(f0 + p * STEP).copyInto(z, p * EMB)
        return run(clfS, "features", z, longArrayOf(1, z.size.toLong())).single()
    }

    private fun run(s: OrtSession, name: String, data: FloatArray, shape: LongArray): FloatArray =
        OnnxTensor.createTensor(env, FloatBuffer.wrap(data), shape).use { input ->
            s.run(mapOf(name to input)).use { out ->
                val b = (out[0] as OnnxTensor).floatBuffer
                FloatArray(b.remaining()).also { b.get(it) }
            }
        }

    override fun close() { melS.close(); embS.close(); clfS.close(); opts.close() }

    companion object {
        const val THRESHOLD = 0.9992206692695618f // frozen above every validation negative; not tuned on test
        const val WINDOW = 32_000
        private const val FRAMES = 197
        private const val BANDS = 32
        private const val PATCH = 76
        private const val PATCHES = 16
        private const val STEP = 8 // frames between patches
        private const val HOP = 160 // samples per mel frame
        private const val EMB = 96
    }
}
