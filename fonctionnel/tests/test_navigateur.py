"""Page web : la session suit le menu au bouton et guide jusqu'à l'arrivée."""
import json
import os

import geo
from navigateur import Session, requete_carte
from suivi import Suiveur

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXTE = open(os.path.join(ICI, "exemple", "carte_exemple.json"), encoding="utf-8").read()


def test_menu_puis_guidage_jusqua_l_arrivee():
    s = Session(TEXTE)
    maison = s.plan.point("maison")
    s.position(*maison, None, 0.0, 0.0)
    assert s.appui("court", 0.5) == ["Appui long pour choisir une destination."]
    dits = s.appui("long", 1.0)
    assert dits[0].startswith("Menu des destinations") and dits[1].startswith("Maison")
    dits = s.appui("court", 2.0)                      # lieu le plus proche après la maison
    nom = dits[0].split(",")[0]
    dits = s.appui("long", 3.0)
    assert dits[0] == f"Vous avez choisi {nom}. Je calcule l'itinéraire."
    assert dits[1].startswith(f"Direction {nom}")
    trajet = Suiveur(s.guide.points)
    tout, t = [], 3.0
    while t < 200 and s.etat == "guidage":           # marche à 1,3 m/s, GPS à 1 Hz
        t += 0.25
        if abs(t - round(t)) < 1e-9:
            p = trajet.point((t - 4) * 1.3) if t > 4 else trajet.point(0)
            cap = geo.cap(p, trajet.point((t - 4) * 1.3 + 2))
            s.position(*p, cap, 1.3 if t > 4 else 0.0, t)
        tout += s.tic(t)
    assert f"Destination atteinte : {nom}." in tout
    assert s.etat == "accueil"


def test_fermer_le_menu_et_arret_du_guidage():
    s = Session(TEXTE)
    s.position(*s.plan.point("maison"), None, 0.0, 0.0)
    s.appui("long", 1.0)
    for k in range(len(s.liste) - 1):
        dits = s.appui("court", 2.0 + k)
    assert dits[-1] == "Fermer le menu."
    assert s.appui("long", 20.0)[0] == "Menu fermé."
    s.appui("long", 21.0); s.appui("court", 22.0)
    s.appui("long", 23.0)
    assert s.etat == "guidage"
    assert s.appui("court", 24.0)[0].startswith("Direction")   # répète
    assert s.appui("long", 25.0)[0] == "Guidage arrêté." and s.etat == "accueil"


def test_sans_gps_on_attend():
    s = Session(TEXTE)
    s.appui("long", 1.0)
    dits = s.appui("long", 2.0)
    assert "Je cherche votre position GPS" in dits[1] and s.etat == "menu"
    dits = s.position(*s.plan.point("maison"), None, 0.0, 3.0)
    assert dits and dits[0].startswith("Maison")


def test_requete_et_maison_au_centre():
    assert "[out:json]" in requete_carte(6.37, 2.36)
    donnees = json.loads(TEXTE); donnees.pop("centre", None)
    s = Session(json.dumps(donnees), centre=(6.4169551, 2.342))
    assert "maison" in s.lieux
