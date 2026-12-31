package bj.smartguide

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer

/**
 * Reconnaissance vocale d'Android, en français. À utiliser sur le fil principal.
 * `resultat(texte, erreur)` est appelé une seule fois par écoute : texte vide si
 * la personne n'a rien dit, erreur non nulle si l'écoute est impossible.
 */
class Oreille(private val contexte: Context, private val resultat: (String, String?) -> Unit) {
    private val fil = Handler(Looper.getMainLooper())
    private var moteur: SpeechRecognizer? = null
    private var session = 0
    var active = false
        private set

    /**
     * `attente` : secondes laissées pour commencer à parler (0 : touche tenue,
     * sans limite). `mots` : l'écoute finit dès que l'un d'eux est entendu.
     */
    fun ecoute(attente: Double = 0.0, mots: List<String> = emptyList()) {
        annule()
        if (!SpeechRecognizer.isRecognitionAvailable(contexte)) {
            resultat("", "La reconnaissance vocale n'est pas installée sur ce téléphone.")
            return
        }
        val s = ++session
        active = true
        val m = SpeechRecognizer.createSpeechRecognizer(contexte)
        moteur = m
        var parle = false
        fun attendu(b: Bundle?) = b?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
            ?.firstOrNull { h -> h.lowercase().split(Regex("[^\\p{L}]+")).any { it in mots } }
        m.setRecognitionListener(object : RecognitionListener {
            override fun onResults(r: Bundle) =
                fini(s, attendu(r) ?: r.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull() ?: "", null)
            override fun onError(code: Int) = fini(s, "", when (code) {
                SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> null
                SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT, SpeechRecognizer.ERROR_SERVER ->
                    "Je ne peux pas vous comprendre sans connexion Internet."
                SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "Je n'ai pas l'autorisation d'utiliser le micro."
                else -> "La reconnaissance vocale ne répond pas. Erreur $code."
            })
            override fun onReadyForSpeech(p: Bundle?) {
                if (attente > 0) {
                    fil.postDelayed({ if (!parle) fini(s, "", null) }, (attente * 1000).toLong())
                    // Bruit continu : ne pas attendre un silence qui ne viendra pas.
                    fil.postDelayed({ if (s == session) moteur?.stopListening() }, (attente * 1000).toLong() + 2500)
                }
            }
            override fun onBeginningOfSpeech() { parle = true }
            override fun onRmsChanged(v: Float) {}
            override fun onBufferReceived(b: ByteArray?) {}
            override fun onEndOfSpeech() {}
            override fun onPartialResults(b: Bundle?) { attendu(b)?.let { fini(s, it, null) } }
            override fun onEvent(t: Int, b: Bundle?) {}
        })
        m.startListening(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "fr-FR")
            .putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 5)
            .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, mots.isNotEmpty()))
        fil.postDelayed({ fini(s, "", null) }, 15000)   // moteur bloqué : ne jamais attendre sans fin
    }

    /** Touche relâchée : la phrase est finie, on attend le texte. */
    fun termine() { moteur?.stopListening() }

    fun annule() { session++; libere() }

    private fun fini(s: Int, texte: String, erreur: String?) {
        if (s != session || !active) return
        libere()
        resultat(texte, erreur)
    }

    private fun libere() {
        active = false
        moteur?.let { it.cancel(); it.destroy() }
        moteur = null
    }
}
