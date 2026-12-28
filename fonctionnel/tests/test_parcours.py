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


def test_lecture_par_trois_et_choix_par_numero(tmp_path):
    p, a = au_menu(tmp_path)
    assert "Maison" not in dits(a)
    assert "Un :" in dits(a) and "Trois :" in dits(a) and "suite" in dits(a) and ecoute(a)
    deuxieme = p.plan.nom(p.liste[1][0])
    a = p.parole("Deux.", 1)
    assert deuxieme in dits(a) and "Oui ou non" in dits(a) and ecoute(a)
    a = p.parole("non", 2)
    assert p.etat == "menu" and "Un :" in dits(a)


def test_suite_puis_retour_au_debut(tmp_path):
    p, premier = au_menu(tmp_path)
    a = p.parole("suite", 1)
    assert p.plan.nom(p.liste[3][0]) in dits(a)
    a = p.parole("suite", 2)
    assert "fin de la liste" in dits(a) and p.plan.nom(p.liste[0][0]) in dits(a)


def test_nom_pas_encore_lu_et_faute(tmp_path):
    p, _ = au_menu(tmp_path)
    a = p.parole("je veux aller à l'église saint michel", 1)
    assert "Église Saint-Michel" in dits(a)
    p.parole("non", 2)
    a = p.parole("la farmacie", 3)       # la plus proche des pharmacies
    assert "Pharmacie" in dits(a) and p.etat == "confirmation"


def test_silence_et_incompris(tmp_path):
    p, _ = au_menu(tmp_path)
    assert "pas compris" in dits(p.parole("xyz brouhaha", 1))
    assert ecoute(p.parole("", 2)) and ecoute(p.parole("", 3))
    a = p.parole("", 4)
    assert "touche de volume" in dits(a) and not ecoute(a)
    assert p.etat == "menu" and p.parole("un", 60) and p.etat == "confirmation"


def depart(tmp_path, cap_faux=150):
    p, _ = au_menu(tmp_path)
    p.parole("trois", 5); a = p.parole("oui", 9)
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
    assert "Un :" in dits(p.parole("oui", m.t))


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
