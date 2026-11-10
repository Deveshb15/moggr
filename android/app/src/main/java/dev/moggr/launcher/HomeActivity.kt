package dev.moggr.launcher

import android.annotation.SuppressLint
import android.app.Activity
import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.os.Build
import android.os.Bundle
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

const val OFFLINE_URL = "file:///android_asset/offline.html"

class HomeActivity : Activity() {
    private lateinit var web: WebView
    private val bridge by lazy { Bridge(applicationContext) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        window.setDecorFitsSystemWindows(false)
        CookieManager.getInstance().setAcceptCookie(true)
        web = newWebView()
        setContentView(web)
        web.loadUrl(intent?.dataString?.takeIf(::isOwnUrl) ?: HOME_URL)
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 1) // for talking to Zoro
        }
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
            WakeWordService.start(this) // must start while visible; it keeps running behind other apps
        }
        immersive()
    }

    override fun onPause() {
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
            intent.action == WakeWordService.ACTION_WAKE ->
                if (isOwnUrl(web.url)) web.evaluateJavascript("window.moggr && window.moggr.wake && window.moggr.wake()", null)
                else WakeWordService.requestListening(this, true) // e.g. mid Spotify login: nothing to answer with
            isOwnUrl(data) -> web.loadUrl(data!!)
            isOwnUrl(web.url) -> web.evaluateJavascript("location.hash='#/home'", null)
            else -> web.loadUrl(HOME_URL) // e.g. a half-finished Spotify login: Home always gets you out
        }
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
            val micOk = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
            val audio = PermissionRequest.RESOURCE_AUDIO_CAPTURE
            if (micOk && isOwnUrl(request.origin.toString()) && audio in request.resources) request.grant(arrayOf(audio))
            else request.deny()
        }
    }

    private inner class Client : WebViewClient() {
        // Track the main frame's origin on the main thread; the bridge only answers while it's ours.
        override fun onPageStarted(view: WebView, url: String?, favicon: android.graphics.Bitmap?) {
            bridge.trusted = isOwnUrl(url)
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
