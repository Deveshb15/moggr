package dev.moggr.launcher

import java.io.File
import kotlin.math.sin
import org.junit.Assert.assertEquals
import org.junit.Assume.assumeTrue
import org.junit.Test

class OwnerWakeTest {
    private val dir = File("src/main/assets/owner-kws")

    private fun model() = OwnerWake(File(dir, "melspectrogram.onnx").readBytes(), File(dir, "embedding_model.onnx").readBytes(),
        File(dir, "owner.onnx").readBytes())
    private fun signal(n: Int) = ShortArray(n) { i -> (3000 * sin(i * 0.05) + 1500 * sin(i * 0.31 + 1) * sin(i * 0.0007)).toInt().toShort() }
    private fun OwnerWake.feed(x: ShortArray, from: Int, to: Int) { for (i in from until to step 3200) push(x.copyOfRange(i, i + 3200), 3200) }

    @Test
    fun scoresLikeTheTrainingPipeline() {
        assumeTrue("owner model files are local only", File(dir, "owner.onnx").exists())
        model().use { w ->
            val x = signal(OwnerWake.WINDOW)
            assertEquals(0f, w.score(), 0f) // under 2 s heard: no score
            w.feed(x, 0, x.size)
            assertEquals(0.13290799f, w.score(), 1e-4f) // Python onnxruntime on the same files and signal (owner/ref_score.py)
        }
    }

    @Test
    fun reusedEmbeddingsScoreLikeAFreshWindow() {
        assumeTrue("owner model files are local only", File(dir, "owner.onnx").exists())
        val x = signal(OwnerWake.WINDOW + 5 * 3200)
        model().use { live -> model().use { fresh ->
            live.feed(x, 0, OwnerWake.WINDOW)
            for (c in 1..5) { // scored every chunk, as on the phone
                live.score(); live.feed(x, OwnerWake.WINDOW + (c - 1) * 3200, OwnerWake.WINDOW + c * 3200)
            }
            fresh.feed(x, 5 * 3200, x.size)
            assertEquals(fresh.score(), live.score(), 1e-5f)
        } }
    }
}
