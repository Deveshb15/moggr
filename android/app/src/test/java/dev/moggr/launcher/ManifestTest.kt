package dev.moggr.launcher

import java.io.File
import javax.xml.parsers.DocumentBuilderFactory
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.w3c.dom.Element

class ManifestTest {
    private val ns = "http://schemas.android.com/apk/res/android"
    private val manifest = DocumentBuilderFactory.newInstance().apply { isNamespaceAware = true }
        .newDocumentBuilder().parse(File("src/main/AndroidManifest.xml"))

    private fun home(): Element {
        val acts = manifest.getElementsByTagName("activity")
        return (0 until acts.length).map { acts.item(it) as Element }
            .single { it.getAttributeNS(ns, "name") == ".HomeActivity" }
    }

    @Test
    fun homeActivityIsAHomeScreen() {
        val cats = home().getElementsByTagName("category")
        val names = (0 until cats.length).map { (cats.item(it) as Element).getAttributeNS(ns, "name") }
        assertTrue(names.containsAll(listOf("android.intent.category.HOME", "android.intent.category.DEFAULT")))
    }

    @Test
    fun homeActivityIsLandscapeSingleTask() {
        assertEquals("sensorLandscape", home().getAttributeNS(ns, "screenOrientation"))
        assertEquals("singleTask", home().getAttributeNS(ns, "launchMode"))
    }

    @Test
    fun locationIsCityLevelOnly() {
        val perms = manifest.getElementsByTagName("uses-permission")
        val names = (0 until perms.length).map { (perms.item(it) as Element).getAttributeNS(ns, "name") }
        assertTrue("android.permission.ACCESS_COARSE_LOCATION" in names)
        assertTrue(names.none { it == "android.permission.ACCESS_FINE_LOCATION" || it == "android.permission.ACCESS_BACKGROUND_LOCATION" })
    }
}
