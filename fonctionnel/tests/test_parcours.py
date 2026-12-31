"""Parcours à la voix : accueil, choix, orientation, trajet, questions, arrivée."""
import json
import os
import time

import cartes
import geo
import parcours
from osm import plan_depuis_osm
from parcours import Parcours
from suivi import Suiveur

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def plan(tmp_path):
    d = json.load(open(os.path.join(ICI, "exemple", "carte_exemple.json"), encoding="utf-8"))
    centre = d.pop("centre")   # l'application n'a pas de « Maison »
    f = tmp_path / "c.json"
    f.write_text(json.dumps(d), encoding="utf-8")
    return plan_depuis_osm(str(f)), centre


def dits(actions):
    return " ".join(a["dire"] for a in actions if "dire" in a)


def ecoute(actions):
    return bool(actions) and "ecouter" in actions[-1]


def au_menu(tmp_path):
    p = Parcours()
    pl, centre = plan(tmp_path)
    assert "Bonjour" in dits(p.demarre())
    assert p.position(*centre, None, 0.0, 0.0) == [{"charger_carte": list(centre)}]
    a = p.carte(pl)
    return p, a


class Marcheur:
    """Personne qui marche, avec une boussole."""
    def __init__(self, p, cap=0.0, t=10.0):
        self.p, self.cap, self.t, self.journal = p, cap, t, []
        self.ici = p.mesure.position

    def passe(self, duree, vitesse=0.0):
        fin = self.t + duree
        while self.t < fin:
            self.t += 0.25
            self.ici = geo.deplace(self.ici, self.cap, vitesse * 0.25)
            self.p.direction(self.cap, self.t)
            if abs(self.t - round(self.t)) < 1e-9:
                self.p.position(*self.ici, self.cap if vitesse else None, vitesse, self.t, 5.0)
            a = self.p.tic(self.t)
            self.journal += [x["dire"] for x in a if "dire" in x]

    def suit_le_trajet(self, limite=400):
        while self.p.etat == "guidage" and limite > 0:
            s = self.p.suiveur
            av, _ = Suiveur(s.points).projette(self.ici) if s.s is None else s.projette(self.ici)
            self.cap = geo.cap(self.ici, s.point(av + 3))
            self.passe(0.25, 1.2)
            limite -= 0.25


def test_un_lieu_a_la_fois_et_oui(tmp_path):
    p, a = au_menu(tmp_path)
    noms = [p.plan.nom(i) for i, _ in p.liste]
    assert "Maison" not in dits(a) and noms[0] in dits(a) and noms[1] not in dits(a)
    assert a[-1]["attente"] == 3 and "oui" in a[-1]["mots"]
    assert "suite" not in dits(a) and "numéro" not in dits(a)
    assert noms[1] in dits(p.parole("", 1))                 # silence : suivant
    assert noms[2] in dits(p.parole("non", 2))              # non : suivant
    assert noms[3] in dits(p.parole("brouhaha", 3))         # bruit : suivant
    a = p.parole("Oui.", 4)
    assert f"C'est parti pour {noms[3]}" in dits(a) and p.etat == "orientation"


def test_fin_de_liste_puis_silence(tmp_path):
    p, _ = au_menu(tmp_path)
    n, tout = len(p.liste), []
    for k in range(2 * n):
        tout.append(p.parole("", k))
    assert "Je reprends au début" in dits(tout[n - 1])
    assert p.etat == "menu_pause" and not ecoute(tout[-1])
    assert "Voici les lieux" in dits(p.parole("liste", 99)) and p.etat == "menu"


def depart(tmp_path, cap_faux=150):
    p, _ = au_menu(tmp_path)
    p.parole("", 5); p.parole("", 7); a = p.parole("oui", 9)
    assert "C'est parti" in dits(a) and p.etat == "orientation"
    m = Marcheur(p, (p._cap_depart() + cap_faux) % 360, 10.0)
    return p, m


def test_ne_dit_pas_d_avancer_si_mal_tourne(tmp_path):
    p, m = depart(tmp_path)
    m.passe(10)
    assert p.etat == "orientation" and "derrière vous" in m.journal[0]
    assert not any("vancez" in x for x in m.journal)
    m.cap = p._cap_depart(); m.passe(2)
    assert m.journal[-1] == "C'est bon, avancez." and p.etat == "guidage"


def test_trajet_complet(tmp_path):
    p, m = depart(tmp_path, 0)
    m.passe(2); m.suit_le_trajet()
    assert p.etat == "fin", m.journal
    assert "arrivé près de" in " ".join(m.journal)
    assert not any("quitté" in x for x in m.journal), m.journal
    assert "Voici les lieux" in dits(p.parole("oui", m.t))


def test_questions_en_marchant(tmp_path):
    p, m = depart(tmp_path, 0)
    m.passe(2); m.passe(5, 1.2)
    assert "Rue principale" in dits(p.parole("où suis-je ?", m.t))
    assert "Il reste" in dits(p.parole("combien de temps reste-t-il", m.t))
    assert dits(p.parole("répète", m.t)) == p.derniere
    assert "pas encore active" in dits(p.parole("qu'y a-t-il devant moi", m.t))
    a = p.parole("arrête", m.t)
    assert ecoute(a) and p.tic(m.t + 1) == []        # pas de consigne pendant la question
    assert "on continue" in dits(p.parole("non", m.t)) and p.etat == "guidage"
    p.parole("arrête", m.t)
    a = p.parole("oui", m.t)
    assert "arrêté" in dits(a) and p.etat == "menu"


def test_erreur_de_chemin(tmp_path):
    p, m = depart(tmp_path, 0)
    m.passe(2); m.passe(8, 1.2)
    m.cap = (m.cap + 90) % 360
    m.passe(40, 1.2)
    assert any("Arrêtez-vous" in x for x in m.journal), m.journal
    assert any("tournez-vous" in x for x in m.journal)


def test_sans_boussole(tmp_path):
    p, m = depart(tmp_path)
    p.direction = lambda *a: None
    m.passe(6)
    assert "Avancez doucement" in " ".join(m.journal) and p.etat == "guidage"


def test_carte_gardee_puis_retelechargee(tmp_path, monkeypatch):
    appels = []
    monkeypatch.setattr(cartes, "_telecharge", lambda pos: appels.append(pos) or {"elements": [1]})
    d = str(tmp_path)
    cartes.obtient(6.37, 2.35, d); cartes.obtient(6.371, 2.35, d)
    assert len(appels) == 1                          # 110 m plus loin : même carte
    cartes.obtient(6.38, 2.35, d)
    assert len(appels) == 2                          # 1,1 km plus loin : nouvelle carte

    def panne(pos):
        raise OSError("pas de réseau")
    monkeypatch.setattr(cartes, "_telecharge", panne)
    f = cartes.obtient(6.38, 2.35, d)
    c = json.load(open(f)); c["date"] = 0; json.dump(c, open(f, "w"))
    assert cartes.obtient(6.38, 2.35, d) == f        # ancienne, sans réseau : on la garde


def test_pas_de_reseau(tmp_path):
    p = Parcours(); p.position(6.37, 2.35, None, 0, 0)
    assert "Internet" in dits(p.carte_impossible())
    assert p.parole("réessaie", 1)[-1] == {"charger_carte": [6.37, 2.35]}


def test_pas_de_long_silence_pendant_le_chargement(tmp_path):
    p = Parcours(); p.position(6.37, 2.35, None, 0, 100.0)
    assert p.tic(101) == [] and "un instant" in dits(p.tic(102.1))
    assert p.tic(110) == [] and "un instant" in dits(p.tic(115))
