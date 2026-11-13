package dev.moggr.launcher

import android.view.WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class BatteryTest {
    @Test
    fun awakeHoldsTheScreenOnAtFullBrightnessAnyTime() {
        assertEquals(Screen(true, BRIGHTNESS_OVERRIDE_NONE), screenPolicy(false))
    }

    @Test
    fun sleepBlacksTheScreen() {
        assertEquals(Screen(false, 0f), screenPolicy(true))
    }

    @Test
    fun gateStaysShutInSilence() {
        val g = EnergyGate(min = 100.0, margin = 1.0, hang = 2)
        repeat(20) { assertFalse(g.offer(10.0)) }
    }

    @Test
    fun gateOpensOnSoundAndHangsForTheKeywordTail() {
        val g = EnergyGate(min = 100.0, margin = 1.0, hang = 2)
        assertTrue(g.offer(500.0))
        assertTrue(g.offer(10.0)) // hang 1
        assertTrue(g.offer(10.0)) // hang 2
        assertFalse(g.offer(10.0))
        assertTrue(g.offer(100.0)) // the threshold itself counts as sound
    }

    @Test
    fun gateLearnsAQuietRoomAndHearsSpeechTheOldFixedLevelMissed() {
        val g = EnergyGate(hang = 2)
        repeat(50) { assertFalse(g.offer(8.0)) }
        assertEquals(8.0, g.floor, 0.5)
        assertTrue(g.offer(30.0)) // under the old fixed level of 40, over the room's floor x3
    }

    @Test
    fun gateInALoudRoomNeedsALouderVoice() {
        val g = EnergyGate(hang = 2)
        repeat(200) { g.offer(60.0) } // a fan: "sound" at first, learned as the room after ~10 s
        assertFalse(g.isOpen)
        assertFalse(g.offer(90.0))
        assertTrue(g.offer(200.0))
    }

    @Test
    fun speechDoesNotRaiseTheFloor() {
        val g = EnergyGate(hang = 2)
        repeat(50) { g.offer(8.0) }
        repeat(10) { g.offer(500.0) } // 2 s of talking
        assertEquals(8.0, g.floor, 0.5)
    }

    @Test
    fun gateNeverOpensBelowItsMinimum() {
        val g = EnergyGate(hang = 2)
        repeat(50) { g.offer(1.0) } // near-silent room: floor x3 would be 3
        assertFalse(g.offer(5.0))
        assertTrue(g.offer(12.0))
    }

    @Test
    fun aNewRecorderForgetsTheOpenGateButKeepsTheRoom() {
        val g = EnergyGate(hang = 8)
        repeat(50) { g.offer(8.0) }
        g.offer(500.0)
        g.close()
        assertFalse(g.isOpen)
        assertEquals(8.0, g.floor, 0.5)
    }

    @Test
    fun everyGateOpeningIsLoggedWithWhetherTheKeywordFired() {
        val lines = mutableListOf<String>()
        var t = 0L
        val stats = KwsStats(log = { lines += it }, now = { t })
        val g = EnergyGate(hang = 0)
        repeat(5) { stats.chunk(8.0, g.offer(8.0), g); t += 200 }
        stats.chunk(60.0, g.offer(60.0), g); t += 200
        stats.segEnd(hit = false) // closed again without "Hey Zoro": a miss to look at
        assertEquals(listOf("kws seg dur=200ms peak=60 mean=60 hit=false"), lines)
        t += 60_000
        stats.chunk(8.0, g.offer(8.0), g)
        assertTrue(lines.last().startsWith("kws stats floor=8 threshold=24 open="))
        assertTrue(lines.last().contains("closedMax=8"))
    }

    @Test
    fun rmsOfAConstantIsItsMagnitude() {
        assertEquals(1000.0, rms(shortArrayOf(1000, -1000, 1000, -1000), 4), 1e-9)
        assertEquals(0.0, rms(shortArrayOf(), 0), 0.0)
    }

    private val toks = setOf("▁HE", "Y", "▁", "Z", "OR", "O", "R", "▁HI")

    @Test
    fun theShippedKeywordLineAndAVariantAreAccepted() {
        assertTrue(keywordLineOk("▁HE Y ▁ Z OR O :1.5 #0.20 @HEY_ZORO", toks))
        assertTrue(keywordLineOk("▁HE Y ▁ Z OR O :1.5 #0.2 @HEY_ZORO / ▁HE Y ▁ Z OR R O #0.3 @HEY_ZORRO", toks))
    }

    @Test
    fun aBadKeywordLineNeverReachesNativeCode() {
        assertFalse(keywordLineOk("", toks))
        assertFalse(keywordLineOk("hey zoro", toks)) // words, not the model's tokens
        assertFalse(keywordLineOk("▁HE Y ▁ Z OR O #1.5", toks)) // a threshold is a probability
        assertFalse(keywordLineOk("▁HE Y ▁ Z OR O :abc", toks))
        assertFalse(keywordLineOk(":1.5 #0.2 @ONLY_OPTIONS", toks))
        assertFalse(keywordLineOk("▁HE Y ▁ Z OR O / ", toks)) // an empty second keyword
    }
}
