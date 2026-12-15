"""Suivi en temps réel de la personne le long de son itinéraire.

Comme les applications de navigation, on ne se contente pas de la position
GPS brute :

1. Coller au trajet : chaque position est ramenée sur l'itinéraire (« map
   matching »). On suit l'avancement le long du trajet, en mètres ; les
   tremblements du GPS sur le côté disparaissent.
2. Prévoir : entre deux positions GPS, l'avancement continue à la vitesse de
   marche ; le guidage peut être mis à jour plusieurs fois par seconde.
3. Lisser : chaque nouvelle mesure corrige la prévision sans la remplacer
   brutalement ; à l'arrêt, les tremblements du GPS sont ignorés.
4. Anticiper : `avance` = distance parcourue pendant le temps de dire une
   consigne et d'y réagir ; le guidage annonce d'autant plus tôt.
"""
import bisect
import math

import geo


class Suiveur:
    def __init__(self, points, reaction=2.5, prevision_max=3.0, ecart_max=20.0,
                 correction=0.6, immobile=0.3, saut_immobile=8.0):
        self.points = points
        self.reaction = reaction            # secondes pour dire la consigne et y réagir
        self.prevision_max = prevision_max  # on ne prévoit pas plus loin (GPS perdu)
        self.ecart_max = ecart_max
        self.correction = correction        # part de la mesure dans la correction (0 à 1)
        self.immobile = immobile            # m/s : en dessous, la personne est à l'arrêt
        self.saut_immobile = saut_immobile  # à l'arrêt, on ignore les sauts plus petits
        self.origine = points[0]
        self.xy = [geo._plan(self.origine, p) for p in points]
        self.cumul = [0.0]
        for (ax, ay), (bx, by) in zip(self.xy, self.xy[1:]):
            self.cumul.append(self.cumul[-1] + math.hypot(bx - ax, by - ay))
        self.longueur = self.cumul[-1]
        self.s = None        # avancement le long du trajet (m)
        self.v = 0.0         # vitesse le long du trajet (m/s)
        self.t = None        # instant de la dernière mesure
        self.ecart = 0.0     # distance de la dernière mesure brute au trajet (m)
        self.brute = None    # dernière position GPS brute

    # ---------------------------------------------------------------- géométrie
    def projette(self, position):
        """(avancement en m, écart au trajet en m) du point du trajet le plus proche.
        Une fois le suivi lancé, on cherche près de l'avancement actuel, pour
        ne pas sauter sur une autre partie du trajet qui passerait à côté."""
        px, py = geo._plan(self.origine, position)
        meilleur = None
        for k in range(len(self.xy) - 1):
            if self.s is not None and not (self.cumul[k] - 40 <= self.s <= self.cumul[k + 1] + 80):
                continue
            (ax, ay), (bx, by) = self.xy[k], self.xy[k + 1]
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy
            t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
            d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if meilleur is None or d < meilleur[1]:
                meilleur = (self.cumul[k] + t * (self.cumul[k + 1] - self.cumul[k]), d)
        if meilleur is None:  # fenêtre vide (ne devrait pas arriver) : tout le trajet
            s, self.s = self.s, None
            meilleur = self.projette(position)
            self.s = s
        return meilleur

    def point(self, s):
        """Point du trajet à `s` mètres du départ."""
        s = max(0.0, min(self.longueur, s))
        k = max(0, min(len(self.points) - 2, bisect.bisect_right(self.cumul, s) - 1))
        l = self.cumul[k + 1] - self.cumul[k]
        t = 0.0 if l == 0 else (s - self.cumul[k]) / l
        (a0, a1), (b0, b1) = self.points[k], self.points[k + 1]
        return (a0 + t * (b0 - a0), a1 + t * (b1 - a1))

    # ---------------------------------------------------------------- suivi
    def mesure(self, m):
        """Prend en compte une nouvelle position GPS (Mesure).

        À l'arrêt, la position est figée : les tremblements du GPS sont
        ignorés. On repart quand le GPS donne une vitesse de marche ou, s'il
        n'en donne pas, quand les positions s'éloignent nettement et
        durablement du point d'arrêt (plus que l'erreur annoncée du GPS)."""
        s_mesure, self.ecart = self.projette(m.position)
        self.brute = m.position
        vitesse_gps = None if m.vitesse is None else max(0.0, min(3.0, m.vitesse))
        self.histo = [(t, x) for t, x in getattr(self, "histo", []) if m.instant - t <= 8] + [(m.instant, s_mesure)]
        if self.s is None:
            self.s, self.t = s_mesure, m.instant
            self.arret = not (vitesse_gps is not None and vitesse_gps >= self.immobile)
            self.v = 0.0 if self.arret else vitesse_gps
            return
        dt = max(0.05, m.instant - self.t)
        seuil = max(self.saut_immobile, 0.8 * (m.precision or 0.0))
        recentes = sorted(x for t, x in self.histo if m.instant - t <= 3.5)
        mediane = recentes[len(recentes) // 2]
        if vitesse_gps is not None:
            en_marche = vitesse_gps >= self.immobile or abs(s_mesure - self.s) >= 2 * seuil
        elif self.arret:
            # Sans vitesse : repartir si les dernières positions (médiane, pour
            # ignorer un saut isolé) sont nettement loin du point d'arrêt.
            en_marche = len(recentes) >= 3 and abs(mediane - self.s) >= seuil
        else:
            # En marche sans vitesse : arrêt si l'on n'a presque pas avancé en 6 s.
            fen = [x for t, x in self.histo if m.instant - t <= 6]
            ancien = sorted(fen[:3])[len(fen[:3]) // 2]
            en_marche = not (len(fen) >= 5 and abs(mediane - ancien) < 3.0)
        if not en_marche:
            self.arret, self.v, self.t = True, 0.0, m.instant
            return  # position figée
        if self.arret:  # on repart : se recaler sur les mesures récentes
            self.arret = False
            nouveau = mediane
            v_cible = vitesse_gps if vitesse_gps is not None else 1.2
        else:
            prevu = self.s + self.v * min(dt, self.prevision_max)
            nouveau = prevu + self.correction * (s_mesure - prevu)
            v_cible = vitesse_gps if vitesse_gps is not None else max(0.0, (nouveau - self.s) / dt)
        self.v = 0.5 * self.v + 0.5 * min(3.0, v_cible)
        self.s = max(0.0, min(self.longueur, nouveau))
        self.t = m.instant

    def hors_trajet(self):
        return self.ecart > self.ecart_max

    def estime(self, instant):
        """(position prévue sur le trajet, avance en m) à cet instant.
        Si la personne s'est écartée du trajet, on rend la position brute pour
        que le guidage le voie et recalcule."""
        if self.hors_trajet():
            return self.brute, 0.0
        s = self.s + self.v * min(max(0.0, instant - self.t), self.prevision_max)
        return self.point(s), self.v * self.reaction
