"""Carte de la zone, chargée toute seule autour de la personne.

La personne ne choisit jamais de carte : on garde celle du téléphone si elle
couvre l'endroit où l'on se trouve, sinon on la télécharge.
"""
import json
import os
import time
import urllib.parse
import urllib.request

import geo
from osm import REQUETE, boite

RAYON_LIEUX = 1000   # m : lieux proposés à la personne
RAYON_RUES = 1500    # m : rues chargées, pour qu'un détour reste sur la carte
DEPLACEMENT_MAX = 300  # m : au-delà, la carte enregistrée ne convient plus
AGE_MAX = 30 * 24 * 3600  # s

SERVEURS = ["https://overpass-api.de/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter",
            "https://overpass.private.coffee/api/interpreter"]


def _enregistree(fichier, position):
    """Carte enregistrée si elle convient ici, sinon None."""
    try:
        with open(fichier, encoding="utf-8") as f:
            carte = json.load(f)
        if geo.distance(carte["centre_zone"], position) <= DEPLACEMENT_MAX:
            return carte
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _telecharge(position, essais=2, attente=4):
    b = ",".join(str(x) for x in boite(position, RAYON_RUES))
    corps = urllib.parse.urlencode({"data": REQUETE.format(b=b)}).encode()
    erreur = None
    for tour in range(essais):
        for serveur in SERVEURS:
            try:
                r = urllib.request.Request(serveur, corps, {"User-Agent": "SmartGuide (projet de memoire)"})
                with urllib.request.urlopen(r, timeout=60) as reponse:
                    carte = json.loads(reponse.read().decode("utf-8"))
                if carte.get("elements"):
                    return carte
                erreur = "réponse vide"
            except (OSError, ValueError) as e:
                erreur = str(e)
        if tour + 1 < essais:
            time.sleep(attente)
    raise OSError(f"carte non téléchargée ({erreur})")


def obtient(lat, lon, dossier):
    """Chemin du fichier de carte couvrant la position. Lève OSError si la
    carte manque et qu'on ne peut pas la télécharger."""
    fichier = os.path.join(dossier, "carte_zone.json")
    position = (lat, lon)
    carte = _enregistree(fichier, position)
    if carte is not None and time.time() - carte.get("date", 0) <= AGE_MAX:
        return fichier
    try:
        nouvelle = _telecharge(position)
    except OSError:
        if carte is not None:
            return fichier  # ancienne, mais elle couvre l'endroit
        raise
    nouvelle["centre_zone"] = [lat, lon]
    nouvelle["date"] = time.time()
    with open(fichier + ".tmp", "w", encoding="utf-8") as f:
        json.dump(nouvelle, f, ensure_ascii=False)
    os.replace(fichier + ".tmp", fichier)
    return fichier
