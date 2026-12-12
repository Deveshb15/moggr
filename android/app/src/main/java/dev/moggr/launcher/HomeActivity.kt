package dev.moggr.launcher

import android.annotation.SuppressLint
import android.app.Activity
import android.app.KeyguardManager
import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.util.Log
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.WindowManager
import android.webkit.CookieManager
import android.webkit.PermissionRequest
import android.webkit.WebChromeClient
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.window.OnBackInvokedDispatcher

val OFFLINE_URL = "file:///android_asset/offline.html#$HOME_URL" // the page reads home from its hash
/** Whether moggr holds the screen on, and the window brightness override (-1 = the phone's own setting). */
data class Screen(val keepOn: Boolean, val brightness: Float)

/** Awake, the deck holds the screen on (over the lock screen too) until the power button; Sleep lets it time out. */
fun screenPolicy(asleep: Boolean) =
    if (asleep) Screen(false, 0f) // black now; the phone's own timeout then turns the panel off
    else Screen(true, WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE)

class HomeActivity : Activity() {
    private lateinit var web: WebView
    private val bridge by lazy { Bridge(applicationContext) { ev -> runOnUiThread { onScreenEvent(ev) } } }
    private val here by lazy { Here(applicationContext) { bridge.here = it } }
    private var asleep = false
    private var pendingWake = false // a wake word that arrived before the page could answer: answered once it loads
    private var pageReady = false
    private var wakeAt = 0L // the wake word's time on the phone: the turn id that ties its log lines together
    private var pendingTurn: String? = null // a wake turn's recording that finished before the page had answered the wake
    private var applied: Screen? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.setDecorFitsSystemWindows(false)
        CookieManager.getInstance().setAcceptCookie(true)
        setShowWhenLocked(true) // a desk display: power-on shows the deck, not the (swipe) lock screen
        window.attributes = window.attributes.apply { preferredRefreshRate = 60f } // the panel's 120 Hz buys a desk display nothing
        // A relaunched task keeps its original intent (stateNotNeeded restores with no bundle), so check it's fresh.
        val freshWake = intent?.action == WakeWordService.ACTION_WAKE &&
            (SystemClock.elapsedRealtime() - intent.getLongExtra(WakeWordService.EXTRA_AT, 0)) in 0L until 15_000L // negative: from before a reboot
        if (freshWake) {
            pendingWake = true; wakeAt = intent.getLongExtra(WakeWordService.EXTRA_AT, 0)
            Log.i("moggr", "act wake turn=w$wakeAt cold=true")
        }
        web = newWebView()
        setContentView(web)
        web.loadUrl(intent?.dataString?.takeIf(::isOwnUrl) ?: HOME_URL)
        val missing = arrayOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.CAMERA, // talking to Zoro; "what's this?"
            Manifest.permission.ACCESS_COARSE_LOCATION) // weather and AQI for wherever the phone is
            .filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (missing.isNotEmpty()) requestPermissions(missing.toTypedArray(), 1)
        if (Build.VERSION.SDK_INT >= 33) {
            onBackInvokedDispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT) { back() }
        }
    }

    private fun newWebView() = WebView(this).apply {
        setBackgroundColor(Color.BLACK)
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.mediaPlaybackRequiresUserGesture = false
        webViewClient = Client()
        webChromeClient = Chrome()
        addJavascriptInterface(bridge, "MoggrAndroid")
    }

    override fun onResume() {
        super.onResume()
        bridge.invalidateApps() // apps may have been installed or removed meanwhile
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            WakeWordService.start(this, asleep) // must start while visible; it keeps running behind other apps
        }
        here.start() // also right after the first-launch permission prompt closes
        immersive()
    }

    override fun onStart() {
        super.onStart()
        web.onResume()
        applyScreen()
    }

    override fun onStop() {
        web.onPause() // page goes hidden: no rendering, throttled timers; the event stream stays up for notices
        super.onStop()
    }

    /** From the page: "sleep" / "awake" (Sleep button, notices), "turn" (a voice turn starts: wake up). */
    private fun onScreenEvent(ev: String) {
        when (ev) {
            "sleep" -> setAsleep(true)
            "awake", "turn" -> setAsleep(false)
        }
    }

    /** Sleep lasts through screen-off and power-on: only a tap on the deck ends it (and turns "Hey Zoro" back on). */
    private fun setAsleep(on: Boolean) {
        if (on != asleep) WakeWordService.requestSleep(this, on)
        asleep = on
        applyScreen()
    }

    private fun applyScreen() {
        val s = screenPolicy(asleep)
        if (s == applied) return
        applied = s
        if (s.keepOn) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        window.attributes = window.attributes.apply { screenBrightness = s.brightness }
    }

    override fun onPause() {
        here.stop()
        CookieManager.getInstance().flush() // keep the pairing cookie across reboots
        super.onPause()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) immersive()
    }

    /** Home pressed while moggr is already in front, or a pairing link sent over adb. */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        val data = intent.dataString
        when {
            intent.action == WakeWordService.ACTION_TURN_AUDIO -> {
                val at = intent.getLongExtra(WakeWordService.EXTRA_AT, 0)
                val outcome = intent.getStringExtra(WakeWordService.EXTRA_OUTCOME)?.takeIf { it.matches(Regex("[a-z]+")) } ?: "none"
                val js = "window.moggr && window.moggr.turnAudio && window.moggr.turnAudio($at, '$outcome')"
                when {
                    pageReady && isOwnUrl(web.url) -> web.evaluateJavascript(js, null)
                    pageReady -> { // e.g. offline: nobody to send it
                        WakeWordService.turnFile(this, at).delete()
                        WakeWordService.requestListening(this, true)
                    }
                    else -> pendingTurn = js
                }
            }
            intent.action == WakeWordService.ACTION_STOP -> { // "stop Zoro" while Zoro talks or thinks
                Log.i("moggr", "act stop pageReady=$pageReady")
                if (pageReady && isOwnUrl(web.url)) web.evaluateJavascript("window.moggr && window.moggr.stop && window.moggr.stop()", null)
            }
            intent.action == WakeWordService.ACTION_WAKE -> {
                wakeAt = intent.getLongExtra(WakeWordService.EXTRA_AT, 0)
                val locked = getSystemService(KeyguardManager::class.java)?.isKeyguardLocked == true
                Log.i("moggr", "act wake turn=w$wakeAt dt=${SystemClock.elapsedRealtime() - wakeAt}ms locked=$locked pageReady=$pageReady")
                setAsleep(false)
                if (!pageReady) pendingWake = true // still loading (e.g. relaunched after process death)
                else if (isOwnUrl(web.url)) answerWake(web)
                else WakeWordService.requestListening(this, true) // e.g. mid Spotify login: nothing to answer with
            }
            isOwnUrl(data) -> web.loadUrl(data!!)
            isOwnUrl(web.url) -> web.evaluateJavascript("location.hash='#/home'", null)
            else -> web.loadUrl(HOME_URL) // e.g. a half-finished Spotify login: Home always gets you out
        }
    }

    private fun answerWake(view: WebView) {
        Log.i("moggr", "act js turn=w$wakeAt dt=${SystemClock.elapsedRealtime() - wakeAt}ms")
        // true: the phone is already recording the question, so the page must not open its own mic
        view.evaluateJavascript("window.moggr && window.moggr.wake && window.moggr.wake($wakeAt, true)", null)
        pendingTurn?.let { view.evaluateJavascript(it, null) }
        pendingTurn = null
    }

    // Android 12 (the Moto) still delivers back here; 13+ uses the OnBackInvokedCallback registered in onCreate.
    @SuppressLint("GestureBackNavigation")
    @Deprecated("Android 12 still delivers back here")
    override fun onBackPressed() = back()

    // moggr is the Home screen, so back never exits; the web shell decides what back means.
    private fun back() {
        if (isOwnUrl(web.url)) web.evaluateJavascript("window.moggr && window.moggr.back && window.moggr.back()", null)
        else if (web.canGoBack()) web.goBack() else web.loadUrl(HOME_URL)
    }

    private fun immersive() {
        window.insetsController?.apply {
            hide(WindowInsets.Type.systemBars())
            systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        }
    }

    /** Lets moggr's own page (and only it) use the microphone, once Android has granted it to the app. */
    private inner class Chrome : WebChromeClient() {
        override fun onPermissionRequest(request: PermissionRequest) {
            val ok = { p: String -> checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED }
            val allowed = listOfNotNull(
                PermissionRequest.RESOURCE_AUDIO_CAPTURE.takeIf { ok(Manifest.permission.RECORD_AUDIO) },
                PermissionRequest.RESOURCE_VIDEO_CAPTURE.takeIf { ok(Manifest.permission.CAMERA) })
            val grant = request.resources.filter { it in allowed }
            // only the deck itself, and only what the phone has allowed; anything else is refused whole
            if (isOwnUrl(request.origin.toString()) && grant.size == request.resources.size) request.grant(grant.toTypedArray())
            else request.deny()
        }
    }

    private inner class Client : WebViewClient() {
        // Track the main frame's origin on the main thread; the bridge only answers while it's ours.
        override fun onPageStarted(view: WebView, url: String?, favicon: android.graphics.Bitmap?) {
            bridge.trusted = isOwnUrl(url)
            pageReady = false
        }

        override fun onPageFinished(view: WebView, url: String?) {
            pageReady = true
            if (!pendingWake) return
            pendingWake = false
            if (isOwnUrl(url)) answerWake(view)
            else { pendingTurn = null; WakeWordService.requestListening(this@HomeActivity, true) } // offline: nothing to answer with
        }

        override fun doUpdateVisitedHistory(view: WebView, url: String?, isReload: Boolean) {
            bridge.trusted = isOwnUrl(url)
        }

        override fun shouldOverrideUrlLoading(view: WebView, req: WebResourceRequest): Boolean {
            if (staysInWebView(req.url.toString())) return false
            runCatching { startActivity(Intent(Intent.ACTION_VIEW, req.url)) }
            return true
        }

        override fun onReceivedError(view: WebView, req: WebResourceRequest, err: WebResourceError) {
            if (req.isForMainFrame && isOwnUrl(req.url.toString())) view.loadUrl(OFFLINE_URL)
        }

        override fun onReceivedHttpError(view: WebView, req: WebResourceRequest, res: WebResourceResponse) {
            if (req.isForMainFrame && res.statusCode >= 500) view.loadUrl(OFFLINE_URL)
        }

        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            web = newWebView() // the old WebView is unusable; rebuild instead of crashing the launcher
            setContentView(web)
            web.loadUrl(HOME_URL)
            return true
        }
    }
}
