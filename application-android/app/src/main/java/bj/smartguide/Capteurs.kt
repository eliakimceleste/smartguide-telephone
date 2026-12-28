package bj.smartguide

import android.annotation.SuppressLint
import android.content.Context
import android.hardware.GeomagneticField
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Bundle
import android.os.Looper
import android.os.SystemClock
import kotlin.math.atan2
import kotlin.math.hypot

/** GPS et boussole du téléphone. */
class Capteurs(contexte: Context, private val position: (Location) -> Unit, private val direction: (Double) -> Unit) {
    private val lieux = contexte.getSystemService(Context.LOCATION_SERVICE) as LocationManager
    private val capteurs = contexte.getSystemService(Context.SENSOR_SERVICE) as SensorManager
    private var dernierGps = -100000L
    private var declinaison = 0f
    private var derniereDirection = 0L
    val aBoussole = capteurs.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR) != null

    private val ecouteGps = object : LocationListener {
        override fun onLocationChanged(l: Location) {
            val t = SystemClock.elapsedRealtime()
            // La position du réseau ne sert qu'en attendant le GPS.
            if (l.provider == LocationManager.GPS_PROVIDER) dernierGps = t else if (t - dernierGps < 10000) return
            declinaison = GeomagneticField(l.latitude.toFloat(), l.longitude.toFloat(), l.altitude.toFloat(),
                System.currentTimeMillis()).declination
            position(l)
        }
        override fun onProviderEnabled(p: String) {}
        override fun onProviderDisabled(p: String) {}
        @Deprecated("nécessaire avant Android 10")
        override fun onStatusChanged(p: String?, s: Int, b: Bundle?) {}
    }

    private val ecouteBoussole = object : SensorEventListener {
        private val r = FloatArray(9)
        override fun onSensorChanged(e: SensorEvent) {
            val t = SystemClock.elapsedRealtime()
            if (t - derniereDirection < 200) return
            SensorManager.getRotationMatrixFromVector(r, e.values)
            // Direction « devant » : haut du téléphone s'il est à plat, dos du
            // téléphone (caméra) s'il est debout ; la somme convient entre les deux.
            val est = (r[1] - r[2]).toDouble(); val nord = (r[4] - r[5]).toDouble()
            if (hypot(est, nord) < 0.3) return
            derniereDirection = t
            direction((Math.toDegrees(atan2(est, nord)) + declinaison + 360) % 360)
        }
        override fun onAccuracyChanged(s: Sensor?, p: Int) {}
    }

    fun localisationActive() = lieux.isProviderEnabled(LocationManager.GPS_PROVIDER)

    @SuppressLint("MissingPermission")
    fun demarre() {
        for (source in listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER))
            if (source in lieux.allProviders) lieux.requestLocationUpdates(source, 1000L, 0f, ecouteGps, Looper.getMainLooper())
        capteurs.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR)?.let {
            capteurs.registerListener(ecouteBoussole, it, SensorManager.SENSOR_DELAY_UI)
        }
    }

    fun arrete() { lieux.removeUpdates(ecouteGps); capteurs.unregisterListener(ecouteBoussole) }
}
