package dev.moggr.launcher

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class BridgeTest {
    @Test
    fun onlyMoggrsOwnHttpsOriginIsTrusted() {
        assertTrue(isOwnUrl("https://moggr.example.com/"))
        assertTrue(isOwnUrl("https://moggr.example.com/#/music"))
        assertFalse(isOwnUrl("http://moggr.example.com/"))
        assertFalse(isOwnUrl("https://moggr.example.com.evil.com/"))
        assertFalse(isOwnUrl("https://evil.com/?next=moggr.example.com"))
        assertFalse(isOwnUrl("https://moggr.example.com:8443/"))
        assertFalse(isOwnUrl("file:///android_asset/offline.html"))
        assertFalse(isOwnUrl("not a url"))
        assertFalse(isOwnUrl(null))
    }

    @Test
    fun spotifyLoginStaysInsideButIsNotTrusted() {
        assertTrue(staysInWebView("https://accounts.spotify.com/authorize?x=1"))
        assertFalse(isOwnUrl("https://accounts.spotify.com/authorize"))
        assertFalse(staysInWebView("https://notspotify.com/"))
        assertFalse(staysInWebView("https://evil.com/spotify.com"))
        assertFalse(staysInWebView("http://accounts.spotify.com/"))
    }

    @Test
    fun appListExcludesSelfDedupesAndSorts() {
        val got = visibleApps(listOf(
            AppEntry("YouTube", "com.google.android.youtube"),
            AppEntry("moggr", "dev.moggr.launcher"),
            AppEntry("chrome", "com.android.chrome"),
            AppEntry("YouTube", "com.google.android.youtube"),
        ), "dev.moggr.launcher")
        assertEquals(listOf("chrome", "YouTube"), got.map { it.label })
    }

    @Test
    fun pcmScalesToUnitRange() {
        val f = pcmToFloat(shortArrayOf(0, 16384, -32768, 32767), 3)
        assertEquals(3, f.size)
        assertEquals(0f, f[0]); assertEquals(0.5f, f[1]); assertEquals(-1f, f[2])
    }

    @Test
    fun listenerResumesItselfAfterAForgottenPause() {
        assertFalse(pausedTooLong(pausedAt = 0, now = 60_000))
        assertTrue(pausedTooLong(pausedAt = 0, now = 91_000))
    }
}
