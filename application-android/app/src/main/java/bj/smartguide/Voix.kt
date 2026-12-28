package bj.smartguide

import android.content.Context
import android.os.Bundle
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import java.util.Locale

/**
 * Dit les phrases une par une. Une phrase commencée n'est jamais coupée, sauf
 * si la personne appuie pour parler. Toutes les fonctions sont appelées sur
 * le fil `cerveau`.
 */
class Voix(contexte: Context, private val poste: (() -> Unit) -> Unit, private val note: (String) -> Unit) {
    private val attente = ArrayDeque<String>()
    private var enCours: String? = null
    private var prete = false
    private var numero = 0
    private var ensuite: (() -> Unit)? = null   // à faire quand tout est dit

    private lateinit var tts: TextToSpeech

    init {
        tts = TextToSpeech(contexte) { statut ->
            poste {
                val langue = if (statut == TextToSpeech.SUCCESS) tts.setLanguage(Locale.FRANCE) else -9
                if (langue < 0) note("voix : français indisponible ($statut, $langue)")
                tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                    override fun onStart(id: String) {}
                    override fun onDone(id: String) = poste { finie(id) }
                    @Deprecated("remplacée par la version avec code")
                    override fun onError(id: String) = poste { finie(id) }
                    override fun onError(id: String, code: Int) = poste { note("voix : erreur $code"); finie(id) }
                })
                prete = true
                suivante()
            }
        }
    }

    fun dit(texte: String, remplace: Boolean) {
        if (remplace) attente.clear()
        attente.addLast(texte)
        suivante()
    }

    fun quandToutEstDit(action: () -> Unit) { ensuite = action; suivante() }

    fun taisToi() {
        attente.clear(); ensuite = null; enCours = null
        if (prete) tts.stop()
    }

    private fun finie(id: String) { if (id == enCours) { enCours = null; suivante() } }

    private fun suivante() {
        if (!prete || enCours != null) return
        val texte = attente.removeFirstOrNull()
        if (texte == null) {
            val action = ensuite; ensuite = null
            action?.invoke()
            return
        }
        val id = "p${numero++}"
        enCours = id
        if (tts.speak(texte, TextToSpeech.QUEUE_ADD, Bundle(), id) != TextToSpeech.SUCCESS) {
            note("voix : phrase refusée"); enCours = null; suivante()
        }
    }

    fun ferme() { tts.stop(); tts.shutdown() }
}
