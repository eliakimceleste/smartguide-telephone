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
