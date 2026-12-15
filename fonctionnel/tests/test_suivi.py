"""Guidage en temps réel : lecture NMEA, position collée au trajet, prévision, anticipation."""
import geo
from aides import PLAN, ident
from guidage import Guide
from position import Mesure, lit_rmc
from suivi import Suiveur


def _trajet():
    return PLAN.itineraire(PLAN.point("maison"), ident("Église Saint-Michel"))


def test_lecture_nmea():
    heure, lat, lon, vitesse, cap = lit_rmc("$GPRMC,101530.00,A,0622.19430,N,00221.43836,E,2.53,87.5,141126,,,A*5C")
    assert abs(lat - 6.369905) < 1e-6 and abs(lon - 2.357306) < 1e-6
    assert abs(vitesse - 1.3) < 0.01 and cap == 87.5
    assert lit_rmc("$GNRMC,101530.00,V,,,,,,,141126,,,N*00") is None  # position non valide
    assert lit_rmc("$GPGGA,101530.00,0622.19430,N,00221.43836,E,1,08,0.9,10,M,,M,,*47") is None


def test_colle_au_trajet():
    it = _trajet()
    s = Suiveur(it.points)
    p = s.point(50)
    a_cote = geo.deplace(p, 90, 6)  # 6 m sur le côté : le GPS tremble
    s.mesure(Mesure(a_cote, None, 0.0, 1.3))
    assert abs(s.s - 50) < 7 and s.ecart < 7
    position, _ = s.estime(0.0)
    assert min(geo.distance(position, q) for q in [s.point(x) for x in range(0, int(s.longueur))]) < 1.5


def test_immobile_ne_bouge_pas():
    s = Suiveur(_trajet().points)
    s.mesure(Mesure(s.point(30), None, 0.0, 0.0))
    for t, d in ((1, 5), (2, -4), (3, 6)):  # tremblements du GPS à l'arrêt
        s.mesure(Mesure(s.point(30 + d), None, float(t), 0.05))
    assert abs(s.s - 30) < 0.5 and s.v == 0.0


def test_prevision_entre_deux_mesures():
    s = Suiveur(_trajet().points)
    s.mesure(Mesure(s.point(20), None, 0.0, 1.3))
    s.mesure(Mesure(s.point(21.3), None, 1.0, 1.3))
    position, avance = s.estime(1.8)  # 0,8 s après la dernière mesure
    assert s.s + 0.8 < s.projette(position)[0] + 0.3
    assert 2.0 < avance < 5.0


def test_avance_annonce_le_virage_plus_tot():
    it = _trajet()
    s = Suiveur(it.points)
    k = sorted(Guide(it).virages)[-1]
    au_virage = s.cumul[k]

    def annonce_a(avance):
        g = Guide(it)
        for x in range(0, int(au_virage) + 1):
            e = g.mise_a_jour(s.point(x), None, float(x), avance=avance)
            if any("maintenant" in m and "gauche" in m for m in e.messages):
                return au_virage - x
    assert annonce_a(4.0) >= annonce_a(0.0) + 3.5


def _bruit(graine):
    """Tremblement réaliste du GPS : une dérive lente plus un bruit rapide (m)."""
    import random
    h = random.Random(graine)
    bx = by = 0.0
    while True:
        bx = 0.9 * bx + h.gauss(0, 1.2); by = 0.9 * by + h.gauss(0, 1.2)
        yield bx + h.gauss(0, 2), by + h.gauss(0, 2)


def test_immobile_sans_vitesse_reste_fixe():
    # Téléphone qui ne donne pas la vitesse (navigateur) : 2 minutes sans bouger.
    for graine in range(1, 9):
        s = Suiveur(_trajet().points)
        depart = s.point(30)
        b = _bruit(graine)
        for t in range(120):
            dx, dy = next(b)
            p = geo.deplace(geo.deplace(depart, 90, dx), 0, dy)
            s.mesure(Mesure(p, None, float(t), None, 8.0))
        assert abs(s.s - 30) < 4 and s.v == 0.0, (graine, s.s)


def test_rappels_identiques_a_l_arret():
    from navigateur import Session
    import os
    texte = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              "exemple", "carte_exemple.json"), encoding="utf-8").read()
    se = Session(texte)
    maison = se.plan.point("maison")
    se.position(*maison, None, None, 0.0, 8.0)
    se.appui("long", 0.5)
    while se.liste[se.i] is None or "glise" not in se.lieux[se.liste[se.i]]["nom"]:
        se.appui("court", 1.0)
    se.appui("long", 1.5)
    b, dits, t = _bruit(3), [], 2.0
    while t < 120:
        if abs(t - round(t)) < 1e-9:
            dx, dy = next(b)
            se.position(*geo.deplace(geo.deplace(maison, 90, dx), 0, dy), None, None, t, 8.0)
        dits += se.tic(t)
        t += 0.25
    rappels = [d for d in dits if d.startswith("Continuez")]
    assert len(rappels) >= 3 and len(set(rappels)) == 1, rappels
    assert not any("recalcule" in d for d in dits)


def test_depart_sans_vitesse_est_suivi():
    s = Suiveur(_trajet().points)
    b = _bruit(5)
    for t in range(0, 60):
        vrai = max(0.0, (t - 10) * 1.3)           # 10 s d'arrêt puis marche
        dx, dy = next(b)
        s.mesure(Mesure(geo.deplace(geo.deplace(s.point(vrai), 90, dx), 0, dy), None, float(t), None, 8.0))
        if t >= 25:
            assert abs(s.s - vrai) < 12, (t, s.s, vrai)
