package bj.smartguide

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.location.Location
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import android.os.VibrationEffect
import android.os.Vibrator
import android.util.Log
import android.view.KeyEvent
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONArray
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.concurrent.thread

/**
 * L'écran ne sert qu'à suivre un test : la personne n'a rien à y lire ni à y
 * toucher. Tout le parcours est décidé par le Python commun au casque.
 */
class MainActivity : Activity() {
    private val fil = HandlerThread("cerveau").apply { start() }
    private val cerveau by lazy { Handler(fil.looper) }
    private lateinit var pont: PyObject
    private lateinit var voix: Voix
    private lateinit var oreille: Oreille
    private lateinit var capteurs: Capteurs
    private lateinit var fichierJournal: File
    private var demarree = false
    private var enEcoute = false          // fil cerveau : pas de consigne pendant l'écoute
    private var toucheTenue = false
    private val bip by lazy { ToneGenerator(AudioManager.STREAM_MUSIC, 80) }

    private lateinit var vueEtat: TextView
    private lateinit var vuePhrase: TextView
    private lateinit var vueCapteurs: TextView
    private var infoGps = "GPS : en attente"
    private var infoCap = ""

    // ------------------------------------------------------------ démarrage
    override fun onCreate(etat: Bundle?) {
        super.onCreate(etat)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        volumeControlStream = AudioManager.STREAM_MUSIC
        construitEcran()
        fichierJournal = File(filesDir, "journal.txt").apply { writeText("") }
        val voulues = arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION, Manifest.permission.RECORD_AUDIO)
        if (voulues.all { checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED }) lance() else requestPermissions(voulues, 1)
    }

    override fun onRequestPermissionsResult(code: Int, noms: Array<String>, reponses: IntArray) {
        super.onRequestPermissionsResult(code, noms, reponses)
        lance()
    }

    private fun lance() {
        if (demarree) return
        demarree = true
        if (!Python.isStarted()) Python.start(AndroidPlatform(applicationContext))
        voix = Voix(this, { a -> cerveau.post { a() } }, ::note)
        oreille = Oreille(this) { texte, erreur -> cerveau.post { entendu(texte, erreur) } }
        capteurs = Capteurs(this, ::nouvellePosition, ::nouvelleDirection)
        cerveau.post {
            assets.open("categories_osm.json").use { e -> File(filesDir, "categories_osm.json").outputStream().use { e.copyTo(it) } }
            pont = Python.getInstance().getModule("pont")
            pont.callAttr("ouvre", filesDir.path)
            appelle("demarre")
            if (checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED)
                voix.dit("Je n'ai pas l'autorisation de vous localiser. Autorisez la position dans les réglages.", false)
            else runOnUiThread {
                if (!capteurs.localisationActive()) cerveau.post { voix.dit("La localisation du téléphone est éteinte. Activez-la.", false) }
                capteurs.demarre()
            }
            note("boussole : ${capteurs.aBoussole}")
            cerveau.postDelayed(::tic, 250)
        }
    }

    override fun onDestroy() {
        if (demarree) {
            capteurs.arrete(); oreille.annule()
            cerveau.removeCallbacksAndMessages(null)
            cerveau.post { voix.ferme() }
        }
        fil.quitSafely()
        super.onDestroy()
    }

    // ------------------------------------------------------------ cerveau (fil « cerveau »)
    private fun maintenant() = SystemClock.elapsedRealtime() / 1000.0

    private fun appelle(nom: String, vararg args: Any?) {
        try {
            execute(pont.callAttr("appelle", nom, *args).toString())
        } catch (e: Exception) { panne(e) }
    }

    private fun panne(e: Exception) {
        note("ERREUR ${e.message}")
        voix.dit("Une erreur est survenue. Arrêtez-vous et relancez l'application.", true)
    }

    private fun execute(json: String) {
        val actions = JSONArray(json)
        for (i in 0 until actions.length()) {
            val a = actions.getJSONObject(i)
            when {
                a.has("dire") -> {
                    val texte = a.getString("dire")
                    note("dit : $texte")
                    runOnUiThread { vuePhrase.text = texte }
                    voix.dit(texte, a.optBoolean("remplace"))
                }
                a.has("ecouter") -> {
                    val mots = a.getJSONArray("mots").let { m -> List(m.length()) { m.getString(it) } }
                    val attente = a.getDouble("attente")
                    voix.quandToutEstDit { ecouteAuto(attente, mots) }
                }
                a.has("charger_carte") -> a.getJSONArray("charger_carte").let { chargeCarte(it.getDouble(0), it.getDouble(1)) }
            }
        }
        if (actions.length() > 0) { val e = pont.callAttr("etat").toString(); runOnUiThread { vueEtat.text = e } }
    }

    private fun tic() {
        if (!enEcoute) appelle("tic", maintenant())
        cerveau.postDelayed(::tic, 250)
    }

    private fun chargeCarte(lat: Double, lon: Double) {
        note("carte : préparation")
        thread(name = "carte") {
            try {
                pont.callAttr("prepare_carte", lat, lon, filesDir.path)
                cerveau.post {
                    note("carte : prête")
                    try { execute(pont.callAttr("pose_carte").toString()) } catch (e: Exception) { panne(e) }
                }
            } catch (e: Exception) {
                note("carte : ${e.message}")
                cerveau.post { appelle("carte_impossible") }
            }
        }
    }

    // ------------------------------------------------------------ écoute
    private fun ecouteAuto(attente: Double, mots: List<String>) {
        enEcoute = true
        bip.startTone(ToneGenerator.TONE_PROP_BEEP, 150)
        cerveau.postDelayed({ if (enEcoute) runOnUiThread { if (!toucheTenue) oreille.ecoute(attente, mots) } }, 300)
    }

    private fun entendu(texte: String, erreur: String?) {
        enEcoute = false
        note("entendu : « $texte »" + (erreur?.let { " ($it)" } ?: ""))
        if (erreur != null) { voix.dit(erreur, true); return }
        appelle("parole", texte, maintenant())
    }

    /** Les deux touches de volume : tenir pour parler, relâcher à la fin. */
    override fun onKeyDown(code: Int, e: KeyEvent): Boolean {
        if (code != KeyEvent.KEYCODE_VOLUME_UP && code != KeyEvent.KEYCODE_VOLUME_DOWN) return super.onKeyDown(code, e)
        if (demarree && !toucheTenue && e.repeatCount == 0) {
            toucheTenue = true
            vibre()
            cerveau.post {
                enEcoute = true
                voix.taisToi()
                runOnUiThread { oreille.ecoute(); if (!toucheTenue) oreille.termine() }
            }
        }
        return true
    }

    override fun onKeyUp(code: Int, e: KeyEvent): Boolean {
        if (code != KeyEvent.KEYCODE_VOLUME_UP && code != KeyEvent.KEYCODE_VOLUME_DOWN) return super.onKeyUp(code, e)
        if (toucheTenue) { toucheTenue = false; oreille.termine() }
        return true
    }

    private fun vibre() {
        @Suppress("DEPRECATION") val v = getSystemService(VIBRATOR_SERVICE) as Vibrator
        if (Build.VERSION.SDK_INT >= 26) v.vibrate(VibrationEffect.createOneShot(60, VibrationEffect.DEFAULT_AMPLITUDE))
        else @Suppress("DEPRECATION") v.vibrate(60)
    }

    // ------------------------------------------------------------ capteurs (fil principal)
    private fun nouvellePosition(l: Location) {
        val vitesse = if (l.hasSpeed()) l.speed.toDouble() else null
        val cap = if (l.hasBearing()) l.bearing.toDouble() else null
        infoGps = "GPS : ± ${l.accuracy.toInt()} m" + (vitesse?.let { " · %.1f m/s".format(it) } ?: "")
        montreCapteurs()
        note("gps ${l.latitude} ${l.longitude} ± ${l.accuracy.toInt()} v=$vitesse cap=$cap ${l.provider}")
        cerveau.post { appelle("position", l.latitude, l.longitude, cap, vitesse, maintenant(), l.accuracy.toDouble()) }
    }

    private var derniereNote = 0L
    private fun nouvelleDirection(cap: Double) {
        infoCap = "Direction : ${cap.toInt()}°"
        montreCapteurs()
        val t = SystemClock.elapsedRealtime()
        if (t - derniereNote > 2000) { derniereNote = t; note("direction ${cap.toInt()}") }
        cerveau.post { appelle("direction", cap, maintenant()) }
    }

    // ------------------------------------------------------------ écran et journal (pour les tests)
    private fun construitEcran() {
        fun texte(taille: Float) = TextView(this).apply { textSize = taille; setTextColor(Color.WHITE); setPadding(0, 0, 0, 40) }
        vueEtat = texte(18f); vuePhrase = texte(30f); vueCapteurs = texte(18f)
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#06222E"))
            setPadding(50, 120, 50, 60)
            addView(vueEtat); addView(vuePhrase, LinearLayout.LayoutParams(-1, 0, 1f)); addView(vueCapteurs)
            addView(Button(context).apply { text = "Envoyer le journal du test"; setOnClickListener { envoieJournal() } })
        })
    }

    private fun montreCapteurs() { vueCapteurs.text = "$infoGps\n$infoCap" }

    private val heure = SimpleDateFormat("HH:mm:ss.SSS", Locale.FRANCE)

    @Synchronized
    private fun note(ligne: String) {
        Log.i("SmartGuide", ligne)
        fichierJournal.appendText("${heure.format(Date())}\t$ligne\n")
    }

    private fun envoieJournal() {
        val texte = fichierJournal.readText().takeLast(90000)
        startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, texte), "Journal SmartGuide"))
    }
}
