"""SmartGuide dans le navigateur du téléphone (page web, sans Termux).

La page (web/index.html) fait tourner ce module avec Pyodide (Python dans le
navigateur). Elle s'occupe seulement de ce qui dépend du téléphone : le GPS
(environ une position par seconde), la voix et le bouton. Tout le reste est
le code de SmartGuide lui-même (carte, itinéraire, suivi, guidage), le même
que sur le casque.

La page appelle :
    s = Session(texte_de_la_carte)
    s.position(lat, lon, cap, vitesse, instant)  à chaque position du GPS
    s.appui("court" | "long", instant)           à chaque appui sur le bouton
    s.tic(instant)                               4 fois par seconde
Chaque appel renvoie la liste des phrases à dire (les nouvelles remplacent
celles qui n'ont pas encore été dites, sauf si `garder` est vrai).
"""
import json
import os
import tempfile

import geo
from guidage import Guide, metres
from osm import REQUETE, boite, plan_depuis_osm
from position import Mesure
from suivi import Suiveur


def requete_carte(lat, lon, rayon=1000):
    """Requête Overpass pour télécharger la carte autour d'un point ;
    la page l'envoie elle-même (le navigateur a Internet)."""
    return REQUETE.format(b=",".join(str(x) for x in boite((lat, lon), rayon)))


class Session:
    CADENCE_MAX = 3.0  # au-delà, la position est trop ancienne pour guider

    def __init__(self, texte_carte, centre=None):
        donnees = json.loads(texte_carte)
        if centre is not None and "centre" not in donnees:
            donnees["centre"] = list(centre)  # devient la destination « Maison »
        chemin = os.path.join(tempfile.gettempdir(), "carte_session.json")
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump(donnees, f, ensure_ascii=False)
        self.plan = plan_depuis_osm(chemin)
        self.lieux = {i: self.plan.lieux[i] for i in self.plan.destinations()}
        self.mesure = None        # dernière position GPS (Mesure)
        self.etat = "accueil"     # accueil, menu, guidage
        self.liste, self.i = [], 0
        self.lieu = None
        self.guide = self.suiveur = None
        self.dernier = ""
        self.attente_gps = False

    # ---------------------------------------------------------------- entrées
    def resume(self):
        return f"{len(self.lieux)} destinations, {len(self.plan.ignores)} ignorées (trop loin d'une rue)"

    def position(self, lat, lon, cap, vitesse, instant, precision=None):
        vitesse = None if vitesse is None or vitesse != vitesse else float(vitesse)  # NaN → None
        if cap is not None and (cap != cap or (vitesse or 0) <= 0.4):
            cap = None
        self.mesure = Mesure((lat, lon), cap, instant, vitesse, precision)
        # Pour les distances du menu : moyenne des dernières positions (moins de tremblements).
        self.recentes = [p for p in getattr(self, "recentes", []) if instant - p[2] <= 6] + [(lat, lon, instant)]
        if self.etat == "guidage" and self.suiveur is not None:
            self.suiveur.mesure(self.mesure)
            self._cap_neuf = cap
        if self.attente_gps:
            self.attente_gps = False
            if self.etat == "menu":
                return self._lit_lieu([])
        return []

    def appui(self, type_appui, instant):
        if self.etat == "guidage":
            if type_appui == "court":   # répéter la dernière consigne
                return [self.dernier] if self.dernier else []
            return self._arrete()        # appui long : arrêter le guidage
        if self.etat == "accueil":
            if type_appui == "court":
                return ["Appui long pour choisir une destination."]
            return self._ouvre_menu()
        # menu
        if type_appui == "court":
            self.i += 1
            avant = []
            if self.i >= len(self.liste):
                self.i, avant = 0, ["Retour au début de la liste."]
            return self._lit_lieu(avant)
        choix = self.liste[self.i]
        if choix is None:
            self.etat = "accueil"
            return ["Menu fermé.", "Appui long pour choisir une destination."]
        return self._demarre(choix, instant)

    def tic(self, instant):
        """Mise à jour du guidage entre deux positions (4 fois par seconde)."""
        if self.etat != "guidage" or self.mesure is None:
            return []
        cap, self._cap_neuf = getattr(self, "_cap_neuf", None), None
        position, avance = self.suiveur.estime(instant)
        etat = self.guide.mise_a_jour(position, cap, instant, avance=avance)
        phrases = list(etat.messages)
        if etat.recalcul and not etat.arrive:
            it = self.plan.itineraire(self.mesure.position, self.lieu)
            if it is not None:
                self.guide, self.suiveur = Guide(it), Suiveur(it.points)
                self.suiveur.mesure(self.mesure)
                phrases.append(self.guide.depart(self.mesure.position, self.mesure.cap))
        if etat.arrive:
            self.etat = "accueil"
            phrases.append("Appui long pour choisir une nouvelle destination.")
        if phrases:
            self.dernier = phrases[0] if etat.arrive else phrases[-1]
        return phrases

    def doit_garder(self):
        """Vrai si les phrases en attente ne doivent pas être remplacées
        (hors guidage : chaque annonce du menu compte)."""
        return self.etat != "guidage"

    # ---------------------------------------------------------------- menu
    def _ouvre_menu(self):
        self.etat = "menu"
        self.i = 0
        autres = [i for i in self.lieux if i != "maison"]
        if self.mesure is not None:
            autres.sort(key=lambda i: geo.distance(self._ici(), self.plan.point(i)))
        else:
            autres.sort(key=lambda i: self.lieux[i]["nom"])
        self.liste = (["maison"] if "maison" in self.lieux else []) + autres + [None]
        return self._lit_lieu(["Menu des destinations. Appui court : lieu suivant. Appui long : choisir."])

    def _lit_lieu(self, avant):
        lieu = self.liste[self.i]
        if lieu is None:
            return avant + ["Fermer le menu."]
        nom = self.lieux[lieu]["nom"]
        if self.mesure is None:
            return avant + [f"{nom}."]
        d = geo.distance(self._ici(), self.plan.point(lieu))
        return avant + [f"{nom}, {metres(d)}."]

    def _ici(self):
        r = getattr(self, "recentes", None) or [(*self.mesure.position, 0)]
        return (sum(p[0] for p in r) / len(r), sum(p[1] for p in r) / len(r))

    # ---------------------------------------------------------------- guidage
    def _demarre(self, lieu, instant):
        nom = self.lieux[lieu]["nom"]
        choisi = f"Vous avez choisi {nom}."
        if self.mesure is None or instant - self.mesure.instant > 30:
            self.attente_gps = True
            return [choisi, "Je cherche votre position GPS, patientez puis choisissez à nouveau."]
        it = self.plan.itineraire(self.mesure.position, lieu)
        self.etat = "accueil"
        if it is None:
            return [choisi, f"Je ne trouve pas de chemin vers {nom}.",
                    "Appui long pour choisir une destination."]
        if it.longueur() < 8:
            return [choisi, f"Vous êtes déjà à : {nom}."]
        self.lieu = lieu
        self.guide, self.suiveur = Guide(it), Suiveur(it.points)
        self.suiveur.mesure(self.mesure)
        self._cap_neuf = None
        self.etat = "guidage"
        depart = self.guide.depart(self.mesure.position, self.mesure.cap)
        self.dernier = depart
        return [choisi + " Je calcule l'itinéraire.", depart]

    def _arrete(self):
        self.etat = "accueil"
        self.guide = self.suiveur = None
        return ["Guidage arrêté.", "Appui long pour choisir une destination."]
