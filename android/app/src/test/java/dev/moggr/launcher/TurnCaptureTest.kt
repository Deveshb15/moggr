package dev.moggr.launcher

import java.nio.ByteBuffer
import java.nio.ByteOrder
import org.junit.Assert.assertEquals
import org.junit.Test

class TurnCaptureTest {
    private val loud = 2000.0
    private val quiet = 20.0

    /** Feeds levels (one per 200 ms chunk) until the endpointer decides; returns the decision and when. */
    private fun run(ep: TurnEndpointer, levels: List<Double>, floor: Double = 30.0): Pair<String, Int> {
        for (l in levels) { val s = ep.step(l, floor); if (s != "wait") return s to ep.elapsed }
        return "wait" to ep.elapsed
    }

    @Test
    fun speechThenQuietEndsAfterTheEndSilence() {
        val (s, at) = run(TurnEndpointer(), List(3) { quiet } + List(5) { loud } + List(10) { quiet })
        assertEquals("done", s)
        assertEquals((3 + 5) * 200 + 400, at) // 400 ms after the last loud chunk
    }

    @Test
    fun aShortPauseMidSentenceKeepsRecording() {
        val (s, _) = run(TurnEndpointer(), List(4) { loud } + List(1) { quiet } + List(4) { loud })
        assertEquals("wait", s)
    }

    @Test
    fun noSpeechEndsAsNone() {
        assertEquals("none" to 6000, run(TurnEndpointer(), List(40) { quiet }))
    }

    @Test
    fun theChimeAloneIsNotSpeech() {
        assertEquals("none", run(TurnEndpointer(), List(2) { loud } + List(40) { quiet }).first)
    }

    @Test
    fun aQuestionSaidInOneBreathWithTheWakeWordCounts() {
        val ep = TurnEndpointer()
        assertEquals("done", run(ep, List(8) { loud } + List(5) { quiet }).first)
        assertEquals(1200, ep.speechAt) // unbroken sound past the run-on mark is speech
    }

    @Test
    fun aLateChimeDoesNotEndTheTurnBeforeTheQuestion() {
        // Measured on the Moto (kws capture levels, floor 203): the chime lands at 200-600 ms, then you pause and ask.
        // This used to end as "done" at 1200 ms with only the chime recorded, and the server heard nothing.
        val ep = TurnEndpointer()
        val (s, at) = run(ep, listOf(244.0, 3837.0, 2570.0, 235.0, 212.0, 211.0, 230.0, 4619.0, 6900.0, 6568.0, 3578.0) +
            List(5) { 220.0 }, floor = 203.0)
        assertEquals("done", s)
        assertEquals(1600, ep.speechAt)
        assertEquals(2200 + 400, at)
    }

    @Test
    fun endlessSpeechStopsAtTheMaximum() {
        assertEquals("done" to 15000, run(TurnEndpointer(), List(100) { loud }))
    }

    @Test
    fun aLoudRoomNeedsALouderVoice() {
        // floor 1000 x 2.5 = 2500: a 2000 voice is room noise there
        assertEquals("none", run(TurnEndpointer(), List(40) { loud }, floor = 1000.0).first)
    }

    @Test
    fun wavHeaderDescribes16kMono16Bit() {
        val wav = wavBytes(listOf(shortArrayOf(1, -1, 3), shortArrayOf(7)))
        val b = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
        assertEquals("RIFF", String(wav, 0, 4)); assertEquals("WAVE", String(wav, 8, 4))
        assertEquals(1, b.getShort(20).toInt()); assertEquals(1, b.getShort(22).toInt()) // PCM, mono
        assertEquals(16000, b.getInt(24)); assertEquals(16, b.getShort(34).toInt())
        assertEquals(8, b.getInt(40)); assertEquals(44 + 8, wav.size) // 4 samples, in order
        assertEquals(listOf<Short>(1, -1, 3, 7), (0 until 4).map { b.getShort(44 + it * 2) })
    }
}
