"""Parcours complet de la personne, à la voix, sans écran ni choix de carte.

Accueil → lecture des lieux proches, trois par trois → choix par numéro ou
par nom → confirmation → orientation → guidage → arrivée.

Ce module ne dépend ni du téléphone ni du casque : il reçoit ce qui se passe
(position, boussole, phrase entendue) et renvoie ce qu'il faut faire, sous
forme d'une liste d'actions :

    {"dire": "texte", "remplace": bool}   phrase à dire. `remplace` : elle
                                          prend la place des phrases qui
                                          attendent (jamais de celle en cours)
    {"ecouter": True}                     quand tout est dit : bip, puis écoute
    {"charger_carte": [lat, lon]}         préparer la carte de cet endroit

L'hôte appelle `tic` environ 4 fois par seconde, sauf pendant l'écoute.
"""
import re

import geo
from cartes import RAYON_LIEUX
from commandes import _contient, candidats_destination, normalise
from guidage import Guide, metres, mot_direction
from osm import plan_depuis_osm
from position import Mesure
from suivi import Suiveur

PAR_GROUPE = 3
SILENCES_MAX = 3        # après, on attend que la personne appuie pour parler
VITESSE_MARCHE = 1.0    # m/s, prudente
NOMBRES = ["Un", "Deux", "Trois"]
MOTS_NOMBRES = [("1", "un", "une", "premier", "premiere", "numero un"),
                ("2", "deux", "deuxieme", "second", "seconde"),
                ("3", "trois", "troisieme")]
RAPPEL_BOUTON = "Pour me parler, tenez une touche de volume."


def _a(phrase, *mots):
    return any(_contient(phrase, m) for m in mots)


def dire(texte, remplace=False):
    return {"dire": texte, "remplace": remplace}


ECOUTER = {"ecouter": True}


def ouvre_plan(fichier_carte):
    """Plan des rues et des lieux (à faire hors du fil principal : quelques secondes)."""
    return plan_depuis_osm(fichier_carte)


class Parcours:
    def __init__(self):
        self.etat = "accueil"   # accueil, carte, menu, confirmation, orientation, guidage, fin
        self.plan = None
        self.mesure = None
        self.boussole = None    # (cap en degrés, instant)
        self.groupe = 0
        self.lieu = None
        self.silences = 0
        self.question = None    # question oui/non posée pendant le trajet
        self.guide = self.suiveur = None
        self.derniere = ""      # dernière consigne, pour « répète »
        self.dernier_cap = -10.0
        self.attente_dite, self.patience = 0.0, False

    # ------------------------------------------------------------- démarrage
    def demarre(self):
        return [dire("Bonjour, je suis SmartGuide. Je cherche où nous sommes.")]

    def carte(self, plan):
        self.plan = plan
        if self.mesure is None:
            return []
        return self._menu()

    def carte_impossible(self):
        self.etat = "accueil_erreur"
        return [dire("Je n'arrive pas à charger la carte. Vérifiez la connexion Internet. "
                     "Pour réessayer, tenez une touche de volume et dites : réessaie.")]

    # ------------------------------------------------------------- capteurs
    def position(self, lat, lon, cap, vitesse, instant, precision=None):
        if cap is not None and (vitesse or 0) <= 0.4:
            cap = None
        self.mesure = Mesure((lat, lon), cap, instant, vitesse, precision)
        if self.etat == "accueil":
            self.etat = "carte"
            self.attente_dite = instant
            return [{"charger_carte": [lat, lon]}]
        if self.etat == "guidage":
            self.suiveur.mesure(self.mesure)
        return []

    def direction(self, cap, instant):
        """Direction dans laquelle la personne est tournée (boussole)."""
        self.boussole = (cap % 360, instant)

    def _cap(self, instant):
        if self.boussole is not None and instant - self.boussole[1] <= 1.5:
            return self.boussole[0]
        if self.mesure is not None and instant - self.mesure.instant <= 3:
            return self.mesure.cap
        return None

    # ------------------------------------------------------------- menu
    def _lieux_proches(self):
        """Lieux à moins de RAYON_LIEUX, du plus proche au plus loin, sans doublon de nom."""
        ici = self.mesure.position
        proches = sorted((geo.distance(ici, self.plan.point(i)), i) for i in self.plan.destinations())
        vus, liste = set(), []
        for d, i in proches:
            nom = normalise(self.plan.nom(i))
            if d <= RAYON_LIEUX and nom not in vus:
                vus.add(nom)
                liste.append((i, d))
        return liste

    def _menu(self, avant=""):
        self.liste = self._lieux_proches()
        self.groupe, self.silences = 0, 0
        if not self.liste:
            self.etat = "accueil_erreur"
            return [dire(avant + "Je ne connais aucun lieu à moins d'un kilomètre d'ici.")]
        self.etat = "menu"
        return self._lit_groupe(avant + "Voici les lieux proches. ")

    def _lit_groupe(self, avant=""):
        debut = self.groupe * PAR_GROUPE
        groupe = self.liste[debut:debut + PAR_GROUPE]
        lignes = [f"{NOMBRES[n]} : {self.plan.nom(i)}, à {metres(d)}." for n, (i, d) in enumerate(groupe)]
        consigne = "Dites un numéro, ou « suite »." if len(self.liste) > PAR_GROUPE else "Dites un numéro."
        return [dire(avant + " ".join(lignes)), dire(consigne), ECOUTER]

    def _entend_menu(self, phrase):
        if not phrase:
            return self._silence(self._lit_groupe)
        self.silences = 0
        if _a(phrase, "suite", "suivant", "suivants", "suivante", "autre", "autres", "encore"):
            self.groupe += 1
            if self.groupe * PAR_GROUPE >= len(self.liste):
                self.groupe = 0
                return self._lit_groupe("C'était la fin de la liste. Je reprends au début. ")
            return self._lit_groupe()
        if _a(phrase, "repete", "repeter", "redis"):
            return self._lit_groupe()
        # Un nom de lieu bien reconnu l'emporte (« école deux »), puis le numéro.
        lieux = {i: self.plan.lieux[i] for i, _ in self.liste}
        candidats, confiance = candidats_destination(phrase, lieux)
        numero = self._numero(phrase)
        if numero is not None and confiance < 1.0:
            debut = self.groupe * PAR_GROUPE + numero
            if debut < len(self.liste) and numero < PAR_GROUPE:
                return self._confirme(self.liste[debut][0])
        if candidats and confiance >= 0.7:
            distances = dict(self.liste)
            return self._confirme(min(candidats, key=distances.get))
        return self._lit_groupe("Je n'ai pas compris. ")

    @staticmethod
    def _numero(phrase):
        if len(phrase.split()) > 4:
            return None
        for n, mots in enumerate(MOTS_NOMBRES):
            if _a(phrase, *mots):
                return n
        return None

    def _silence(self, relit):
        self.silences += 1
        if self.silences >= SILENCES_MAX:
            self.silences = 0
            return [dire("Je n'entends rien. " + RAPPEL_BOUTON)]
        return relit()

    def _confirme(self, lieu):
        self.lieu, self.etat = lieu, "confirmation"
        return self._demande_confirmation()

    def _demande_confirmation(self, avant=""):
        d = geo.distance(self.mesure.position, self.plan.point(self.lieu))
        return [dire(f"{avant}{self.plan.nom(self.lieu)}, à {metres(d)}. Oui ou non ?"), ECOUTER]

    @staticmethod
    def _oui_non(phrase):
        if _a(phrase, "non", "pas"):
            return False
        if _a(phrase, "oui", "ouais", "ok", "d accord", "exact", "c est ca"):
            return True
        return None

    def _entend_confirmation(self, phrase, instant):
        if not phrase:
            return self._silence(self._demande_confirmation)
        self.silences = 0
        reponse = self._oui_non(phrase)
        if reponse is None:
            return self._demande_confirmation("Je n'ai pas compris. ")
        if not reponse:
            self.etat = "menu"
            return self._lit_groupe("D'accord. ")
        return self._pars(instant, premiere=True)

    # ------------------------------------------------------------- trajet
    def _pars(self, instant, premiere=False):
        nom = self.plan.nom(self.lieu)
        it = self.plan.itineraire(self.mesure.position, self.lieu)
        if it is None:
            return self._menu(f"Je ne trouve pas de chemin vers {nom}. ")
        if it.longueur() < 8:
            return self._arrivee()
        # Le début du trajet peut être collé à la personne : viser un point assez loin.
        self.guide, self.suiveur = Guide(it), Suiveur(it.points)
        self.suiveur.mesure(self.mesure)
        self.etat = "orientation"
        self.oriente_depuis = None
        self.mot_dit, self.dit_a = None, -100.0
        self.sans_cap_depuis = instant
        actions = []
        if premiere:
            actions.append(dire(f"C'est parti pour {nom}, {metres(it.longueur())} à pied. {RAPPEL_BOUTON}"))
        return actions

    def _cap_depart(self):
        """Direction du début du trajet, visée 12 m plus loin."""
        s = self.suiveur
        cible = s.point(min(s.longueur, (s.s or 0.0) + 12))
        return geo.cap(self.mesure.position, cible)

    def _tic_orientation(self, instant):
        cap = self._cap(instant)
        if cap is None:
            if instant - self.sans_cap_depuis < 4:
                return []
            self.etat = "guidage"    # pas de boussole : comme avant, la marche donnera la direction
            return [self._consigne("Avancez doucement, je vous indiquerai la direction.")]
        self.sans_cap_depuis = instant
        angle = geo.angle_relatif(self._cap_depart(), cap)
        if abs(angle) <= 20:
            if self.oriente_depuis is None:
                self.oriente_depuis = instant
            if instant - self.oriente_depuis >= 0.7:
                self.etat = "guidage"
                debut = "C'est bon, avancez." if self.mot_dit else "Vous êtes dans la bonne direction. Avancez."
                return [self._consigne(debut)]
            return []
        self.oriente_depuis = None
        mot = {"demi-tour": "derrière vous", "légèrement à droite": "un peu vers la droite",
               "légèrement à gauche": "un peu vers la gauche", "à droite": "vers la droite",
               "à gauche": "vers la gauche"}[mot_direction(angle)]
        if (mot != self.mot_dit and instant - self.dit_a >= 3) or instant - self.dit_a >= 7:
            self.mot_dit, self.dit_a = mot, instant
            return [self._consigne(f"Sans avancer, tournez-vous {mot}.")]
        return []

    def _consigne(self, texte):
        self.derniere = texte
        return dire(texte, remplace=True)

    def _tic_guidage(self, instant):
        cap = None
        if instant - self.dernier_cap >= 1.0:   # une lecture par seconde suffit
            cap, self.dernier_cap = self._cap(instant), instant
        position, avance = self.suiveur.estime(instant)
        etat = self.guide.mise_a_jour(position, cap, instant, avance=avance)
        if etat.arrive:
            return self._arrivee()
        if etat.recalcul:
            return [self._consigne("Arrêtez-vous. Vous avez quitté le trajet, je recalcule.")] + self._pars(instant)
        if etat.messages:
            return [self._consigne(" ".join(etat.messages))]
        return []

    def _arrivee(self):
        self.guide = self.suiveur = None
        self.etat, self.silences = "fin", 0
        return [dire(f"Vous êtes arrivé près de : {self.plan.nom(self.lieu)}.", remplace=True),
                dire("Voulez-vous aller ailleurs ? Oui ou non ?"), ECOUTER]

    def tic(self, instant):
        # Pas de long silence pendant le chargement : la personne ne voit pas l'écran.
        if self.etat == "carte" and instant - self.attente_dite >= (12 if self.patience else 2):
            self.attente_dite, self.patience = instant, True
            return [dire("Je prépare la carte, un instant.")]
        if self.question is not None or self.mesure is None:
            return []
        if self.etat == "orientation":
            return self._tic_orientation(instant)
        if self.etat == "guidage":
            return self._tic_guidage(instant)
        return []

    # ------------------------------------------------------------- parole
    def parole(self, texte, instant):
        """Phrase entendue (vide si la personne n'a rien dit)."""
        phrase = normalise(texte or "")
        if self.etat in ("accueil", "carte"):
            return [dire("Un instant, je prépare la carte.")]
        if self.etat == "accueil_erreur":
            if self.mesure is None:
                self.etat = "accueil"
                return []
            self.etat, self.attente_dite, self.patience = "carte", instant, True
            return [dire("Je réessaie."), {"charger_carte": list(self.mesure.position)}]
        if self.etat == "menu":
            return self._entend_menu(phrase)
        if self.etat == "confirmation":
            return self._entend_confirmation(phrase, instant)
        if self.etat == "fin":
            return self._entend_fin(phrase)
        return self._entend_trajet(phrase, instant)

    def _entend_fin(self, phrase):
        reponse = self._oui_non(phrase)
        if reponse is False or (not phrase and self.silences >= 1):
            self.silences = 0
            return [dire("D'accord. Pour repartir, tenez une touche de volume et dites oui.")]
        if reponse or _a(phrase, "ailleurs", "aller", "liste"):
            return self._menu()
        self.silences += 1
        return [dire("Voulez-vous aller ailleurs ? Oui ou non ?"), ECOUTER]

    def _entend_trajet(self, phrase, instant):
        if self.question is not None:
            question, self.question = self.question, None
            if self._oui_non(phrase):
                self.guide = self.suiveur = None
                return self._menu("Trajet arrêté. ")
            return [dire("D'accord, on continue. " + self.derniere, remplace=True)]
        if _a(phrase, "ailleurs", "changer", "change"):
            self.question = "ailleurs"
            return [dire("Voulez-vous changer de destination ? Oui ou non ?", remplace=True), ECOUTER]
        if _a(phrase, "arrete", "arreter", "stop", "annule", "annuler"):
            self.question = "arret"
            return [dire("Voulez-vous arrêter le trajet ? Oui ou non ?", remplace=True), ECOUTER]
        if _a(phrase, "repete", "repeter", "redis", "pardon"):
            return [dire(self.derniere or "Je n'ai encore rien dit.", remplace=True)]
        if _a(phrase, "combien", "temps", "distance", "loin", "reste"):
            return [dire(self._reste(), remplace=True)]
        if _a(phrase, "devant moi", "devant", "obstacle", "obstacles"):
            return [dire("La détection des obstacles n'est pas encore active dans cette version.", remplace=True)]
        if _a(phrase, "ou suis je", "ou je suis", "ou est ce que je suis", "ou on est", "position", "ou sommes nous"):
            return [dire(self._ou_suis_je(), remplace=True)]
        return [dire("Je n'ai pas compris. Vous pouvez demander : où suis-je, combien de temps, "
                     "répète, ou arrête.", remplace=True)]

    def _reste(self):
        d = max(0.0, self.suiveur.longueur - (self.suiveur.s or 0.0))
        minutes = max(1, round(d / VITESSE_MARCHE / 60))
        return (f"Il reste {metres(d)}, environ {minutes} minute{'s' if minutes > 1 else ''}, "
                f"jusqu'à {self.plan.nom(self.lieu)}.")

    def _ou_suis_je(self):
        ici = self.mesure.position
        rue = min(((geo.distance(ici, self.plan.point(i)), l["nom"]) for i, l in self.plan.lieux.items()
                   if not l.get("destination", True) and l["nom"]), default=None)
        lieu = min(((geo.distance(ici, self.plan.point(i)), self.plan.nom(i))
                    for i in self.plan.destinations()), default=None)
        texte = []
        if rue and rue[0] <= 40:
            texte.append(f"Vous êtes sur : {rue[1]}.")
        if lieu:
            texte.append(f"Le lieu le plus proche est {lieu[1]}, à {metres(lieu[0])}.")
        return " ".join(texte) or "Je ne connais pas le nom de cet endroit."
