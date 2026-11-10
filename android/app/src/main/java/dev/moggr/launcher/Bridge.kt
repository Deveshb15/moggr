package dev.moggr.launcher

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Build
import android.os.VibrationEffect
import android.os.VibratorManager
import android.util.Base64
import android.webkit.JavascriptInterface
import java.io.ByteArrayOutputStream
import java.net.URI
import org.json.JSONArray
import org.json.JSONObject

const val HOST = "moggr.example.com"
const val HOME_URL = "https://$HOST/"

/** True only for pages moggr itself serves. Everything else opens outside the launcher and gets no bridge. */
fun isOwnUrl(url: String?): Boolean = runCatching {
    val u = URI(url ?: return false)
    u.scheme == "https" && u.host == HOST && (u.port == -1 || u.port == 443)
}.getOrDefault(false)

/** Pages allowed inside the launcher's WebView: moggr itself, plus Spotify's login for the OAuth round-trip. */
fun staysInWebView(url: String?): Boolean = isOwnUrl(url) || runCatching {
    val u = URI(url ?: return false)
    u.scheme == "https" && (u.host == "spotify.com" || u.host.endsWith(".spotify.com"))
}.getOrDefault(false)

data class AppEntry(val label: String, val pkg: String)

/** Launchable apps for the Apps screen: never moggr itself, sorted by name. */
fun visibleApps(all: List<AppEntry>, selfPkg: String): List<AppEntry> =
    all.filter { it.pkg != selfPkg }.distinctBy { it.pkg }.sortedBy { it.label.lowercase() }

/**
 * Exposed to the web shell as `window.MoggrAndroid`. JS calls arrive on a binder thread,
 * so the page origin is tracked by HomeActivity on the main thread and read here.
 */
class Bridge(private val ctx: Context) {
    @Volatile var trusted = false
    private var appsCache: String? = null

    @JavascriptInterface
    fun launch(pkg: String): Boolean {
        if (!trusted) return false
        val intent = ctx.packageManager.getLaunchIntentForPackage(pkg) ?: return false
        ctx.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        return true
    }

    @JavascriptInterface
    fun apps(): String {
        if (!trusted) return "[]"
        appsCache?.let { return it }
        val pm = ctx.packageManager
        val query = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        // ResolveInfoFlags only exists on Android 13+; the Moto runs 12.
        val launchers = if (Build.VERSION.SDK_INT >= 33) pm.queryIntentActivities(query, PackageManager.ResolveInfoFlags.of(0))
        else @Suppress("DEPRECATION") pm.queryIntentActivities(query, 0)
        val entries = visibleApps(launchers.map { AppEntry(it.loadLabel(pm).toString(), it.activityInfo.packageName) },
            ctx.packageName)
        val out = JSONArray()
        for (e in entries) {
            out.put(JSONObject().put("label", e.label).put("pkg", e.pkg).put("icon", iconDataUrl(pm, e.pkg)))
        }
        return out.toString().also { appsCache = it }
    }

    @JavascriptInterface
    fun haptic() {
        if (!trusted) return
        val vm = ctx.getSystemService(VibratorManager::class.java) ?: return
        vm.defaultVibrator.vibrate(VibrationEffect.createPredefined(VibrationEffect.EFFECT_TICK))
    }

    /** The web shell pauses the "Zoro" listener while a voice turn uses the mic. */
    @JavascriptInterface
    fun listen(on: Boolean) {
        if (trusted) WakeWordService.requestListening(ctx, on)
    }

    fun invalidateApps() { appsCache = null }

    private fun iconDataUrl(pm: PackageManager, pkg: String): String = runCatching {
        val d = pm.getApplicationIcon(pkg)
        val bmp = Bitmap.createBitmap(96, 96, Bitmap.Config.ARGB_8888)
        d.setBounds(0, 0, 96, 96)
        d.draw(Canvas(bmp))
        val bytes = ByteArrayOutputStream().also { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
        "data:image/png;base64," + Base64.encodeToString(bytes, Base64.NO_WRAP)
    }.getOrDefault("")
}
