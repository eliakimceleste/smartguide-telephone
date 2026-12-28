"""Pont entre l'application (Kotlin) et le parcours (Python commun au casque).
Chaque appel renvoie la liste des actions en JSON."""
import json

import osm
import parcours
from cartes import obtient

_p = None
_plan = None


def ouvre(dossier):
    global _p
    osm.ICI = dossier            # l'application y a copié categories_osm.json
    _p = parcours.Parcours()


def appelle(nom, *args):
    return json.dumps(getattr(_p, nom)(*args) or [], ensure_ascii=False)


def prepare_carte(lat, lon, dossier):
    """Longue (téléchargement, calcul du plan) : à lancer hors du fil du guidage."""
    global _plan
    _plan = parcours.ouvre_plan(obtient(lat, lon, dossier))


def pose_carte():
    return json.dumps(_p.carte(_plan), ensure_ascii=False)


def etat():
    return _p.etat
