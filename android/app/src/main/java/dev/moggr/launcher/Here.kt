package dev.moggr.launcher

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.location.Geocoder
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Looper
import java.util.concurrent.Executors
import org.json.JSONObject

/**
 * Where the phone is, city level, for the deck's weather and AQI. Network location only (no GPS), and only while
 * moggr is on screen: it's the home screen, so that's most of the day. Each fix arrives as JSON via [onFix].
 */
class Here(private val ctx: Context, private val onFix: (String) -> Unit) : LocationListener {
    private val lm = ctx.getSystemService(LocationManager::class.java)
    private val worker = Executors.newSingleThreadExecutor() // the geocoder blocks on the network

    @SuppressLint("MissingPermission") // checked just below
    fun start() {
        if (ctx.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) != PackageManager.PERMISSION_GRANTED) return
        if (lm == null || !lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER)) return
        lm.getLastKnownLocation(LocationManager.NETWORK_PROVIDER)?.let(::onLocationChanged)
        lm.requestLocationUpdates(LocationManager.NETWORK_PROVIDER, 15 * 60_000L, 2_000f, this, Looper.getMainLooper())
    }

    fun stop() {
        lm?.removeUpdates(this)
    }

    override fun onLocationChanged(loc: Location) {
        worker.execute {
            @Suppress("DEPRECATION") // the listener form is API 33+; the Moto runs 12
            val name = runCatching {
                Geocoder(ctx).getFromLocation(loc.latitude, loc.longitude, 1)?.firstOrNull()
                    ?.let { it.locality ?: it.subAdminArea ?: it.adminArea }
            }.getOrNull().orEmpty()
            onFix(JSONObject().put("lat", loc.latitude).put("lon", loc.longitude).put("acc", loc.accuracy.toDouble())
                .put("at", loc.time).put("name", name.take(60)).toString())
        }
    }
}
