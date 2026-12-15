"""Sources de position : le téléphone (via gpsd), le GPS d'Android (Termux)
ou un simulateur de marche.

Chaque source est un itérateur de Mesure (position, cap de la tête, instant).
"""
import atexit
import json
import os
import random
import socket
import subprocess
import threading
import time
from dataclasses import dataclass

import geo


@dataclass
class Mesure:
    position: tuple        # (lat, lon)
    cap: float             # cap de la tête en degrés, ou None si inconnu
    instant: float         # secondes
    vitesse: float = None  # vitesse de marche en m/s, si la source la donne
    precision: float = None  # rayon d'erreur annoncé par le GPS, en m


def gpsd(hote="127.0.0.1", port=2947):
    """Positions envoyées par le téléphone (GPSd Forwarder) et reçues par gpsd.

    Sans boussole, le cap est celui de la marche (champ « track » de gpsd),
    calculé seulement quand la personne avance.
    """
    with socket.create_connection((hote, port), timeout=10) as s:
        s.sendall(b'?WATCH={"enable":true,"json":true}\n')
        tampon = b""
        while True:
            morceau = s.recv(4096)
            if not morceau:
                return
            tampon += morceau
            while b"\n" in tampon:
                ligne, tampon = tampon.split(b"\n", 1)
                try:
                    msg = json.loads(ligne)
                except ValueError:
                    continue
                if msg.get("class") == "TPV" and "lat" in msg and "lon" in msg:
                    vitesse = msg.get("speed", 0) or 0
                    cap = msg.get("track") if vitesse > 0.4 else None
                    yield Mesure((msg["lat"], msg["lon"]), cap, time.monotonic())


class _FluxTermux:
    """Positions du GPS d'Android lues en continu, en arrière-plan.

    Un fil lit `termux-location -p gps -r updates` et garde toujours la
    dernière position reçue : le guidage n'attend plus le GPS. Termux:API
    donne au plus une position toutes les 5 secondes et arrête ce mode au
    bout de 30 secondes : la commande est alors relancée aussitôt.

    Le flux ne tourne que tant qu'une source de positions est utilisée
    (pendant le guidage) : il s'arrête ensuite, pour ne pas occuper
    Termux:API pendant le dialogue (micro, voix).
    """

    def __init__(self):
        self._condition = threading.Condition()
        self._derniere = None      # dernière Mesure reçue
        self._numero = 0           # nombre de positions reçues
        self._clients = 0          # sources de positions en cours d'utilisation
        self._generation = 0       # change à chaque démarrage ou arrêt du flux
        self._processus = None
        atexit.register(self._arrete_tout)

    # ---------- démarrage et arrêt (appelés avec self._condition) ----------
    def _demarre(self):
        self._generation += 1
        threading.Thread(target=self._lit, args=(self._generation,), daemon=True).start()

    def _arrete(self):
        self._generation += 1
        processus, self._processus = self._processus, None
        if processus and processus.poll() is None:
            processus.terminate()

    def _arrete_tout(self):
        with self._condition:
            self._arrete()

    # ---------- lecture, dans le fil ----------
    def _lit(self, generation):
        while True:
            with self._condition:
                if generation != self._generation:
                    return  # flux arrêté
                try:
                    processus = subprocess.Popen(
                        ["termux-location", "-p", "gps", "-r", "updates"],
                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
                except OSError:  # termux-location absent
                    processus = None
                self._processus = processus
            if processus is None:
                time.sleep(2)
                continue
            tampon = ""
            while True:
                morceau = os.read(processus.stdout.fileno(), 4096)
                if not morceau:
                    break  # fin des 30 secondes, ou flux arrêté
                tampon = self._decoupe(tampon + morceau.decode("utf-8", "replace"), generation)
            processus.wait()
            time.sleep(0.2)

    def _decoupe(self, tampon, generation):
        """Extrait les positions complètes du texte reçu ; renvoie le reste.

        La sortie est un tableau JSON qui arrive par morceaux :
        « [ {...}, {...} ] ». On ne garde que les objets « {...} ».
        """
        decodeur = json.JSONDecoder()
        while True:
            debut = tampon.find("{")
            if debut < 0:
                return ""
            try:
                msg, fin = decodeur.raw_decode(tampon, debut)
            except ValueError:
                return tampon[debut:]  # objet incomplet : attendre la suite
            tampon = tampon[fin:]
            self._recoit(msg, generation)

    def _recoit(self, msg, generation):
        if isinstance(msg, dict) and "latitude" in msg and "longitude" in msg:
            cap = msg.get("bearing") if (msg.get("speed") or 0) > 0.4 else None
            mesure = Mesure((msg["latitude"], msg["longitude"]), cap, time.monotonic())
            with self._condition:
                if generation != self._generation:
                    return
                self._derniere = mesure
                self._numero += 1
                self._condition.notify_all()

    # ---------- utilisation ----------
    def mesures(self, fraicheur=6.0):
        """Chaque nouvelle position, dès qu'elle arrive. Si le guidage a pris
        du retard, les positions intermédiaires sont sautées : on donne
        toujours la plus récente. Une position déjà reçue depuis moins de
        `fraicheur` secondes est donnée tout de suite. Le flux s'arrête
        quand plus aucune source n'est utilisée."""
        with self._condition:
            self._clients += 1
            if self._clients == 1:
                self._demarre()
            recente = (self._derniere is not None
                       and time.monotonic() - self._derniere.instant < fraicheur)
            vu = self._numero - 1 if recente else self._numero
        try:
            while True:
                with self._condition:
                    while self._numero == vu:
                        self._condition.wait()
                    vu = self._numero
                    mesure = self._derniere
                yield mesure
        finally:
            with self._condition:
                self._clients -= 1
                if self._clients == 0:
                    self._arrete()


_flux_termux = _FluxTermux()


def termux():
    """GPS du téléphone Android, quand le programme tourne dans Termux.

    Utilise la commande `termux-location` (paquet termux-api et application
    Termux:API), lue en continu en arrière-plan. Sans boussole, le cap est
    celui de la marche.
    """
    return _flux_termux.mesures()


# ---------------------------------------------------------------- NMEA (gpsdRelay)

def _degres(valeur, hemisphere):
    """« 0622.19430 », « N » → 6.3699… (format NMEA : degrés puis minutes)."""
    point = valeur.index(".")
    d = float(valeur[:point - 2]) + float(valeur[point - 2:]) / 60
    return -d if hemisphere in ("S", "W") else d


def lit_rmc(ligne):
    """Phrase NMEA « RMC » → (heure, lat, lon, vitesse m/s, cap) ; None sinon.

    RMC est la phrase de base de tous les GPS : position, vitesse et sens de
    marche. Exemple : $GPRMC,101530.00,A,0622.19430,N,00221.43836,E,1.2,87.5,141126,,,A*5C
    """
    ligne = ligne.strip()
    if not ligne.startswith("$"):
        return None
    champs = ligne[1:].split("*")[0].split(",")
    if len(champs) < 9 or not champs[0].endswith("RMC") or champs[2] != "A":
        return None  # « A » = position valide
    try:
        lat = _degres(champs[3], champs[4])
        lon = _degres(champs[5], champs[6])
        vitesse = float(champs[7]) * 0.514444 if champs[7] else None  # nœuds → m/s
        cap = float(champs[8]) if champs[8] else None
    except ValueError:
        return None
    return champs[1], lat, lon, vitesse, cap


class RecepteurNmea:
    """Reçoit en continu les positions envoyées en UDP par l'application
    Android gpsdRelay (une par seconde, ou plus) et garde la plus récente.

    Sur le téléphone, gpsdRelay envoie à 127.0.0.1 ; sur le casque, le
    téléphone en poche enverra à l'adresse de la carte par Wi-Fi : le même
    code sert dans les deux cas. Écouter en UDP ne coûte presque rien : le
    récepteur reste actif pendant tout le programme.
    """

    def __init__(self, port=29998):
        self.port = port
        self._condition = threading.Condition()
        self._derniere = None
        self._numero = 0
        self._heure = None
        self._prise = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._prise.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._prise.bind(("0.0.0.0", port))
        threading.Thread(target=self._lit, daemon=True).start()

    def _lit(self):
        while True:
            try:
                donnees, _ = self._prise.recvfrom(65535)
            except OSError:
                return
            for ligne in donnees.decode("ascii", "replace").splitlines():
                rmc = lit_rmc(ligne)
                if rmc is None:
                    continue
                heure, lat, lon, vitesse, cap = rmc
                with self._condition:
                    if heure and heure == self._heure:
                        continue  # même position déjà reçue (phrase en double)
                    self._heure = heure
                    cap = cap if (vitesse or 0) > 0.4 else None
                    self._derniere = Mesure((lat, lon), cap, time.monotonic(), vitesse)
                    self._numero += 1
                    self._condition.notify_all()

    def derniere(self):
        """(numéro, Mesure) de la dernière position reçue ; (0, None) au début."""
        with self._condition:
            return self._numero, self._derniere

    def attend(self, numero_vu=0, delai=None):
        """Attend une position plus récente que `numero_vu` ; (numéro, Mesure) ou None."""
        with self._condition:
            ok = self._condition.wait_for(lambda: self._numero > numero_vu, delai)
            return (self._numero, self._derniere) if ok else None


_recepteurs_nmea = {}


def recepteur_nmea(port=29998):
    if port not in _recepteurs_nmea:
        _recepteurs_nmea[port] = RecepteurNmea(port)
    return _recepteurs_nmea[port]


def nmea(port=29998, fraicheur=3.0):
    """Chaque nouvelle position NMEA ; une position reçue depuis moins de
    `fraicheur` secondes est donnée tout de suite."""
    r = recepteur_nmea(port)
    vu, m = r.derniere()
    if m is not None and time.monotonic() - m.instant < fraicheur:
        vu -= 1
    while True:
        vu, m = r.attend(vu)
        yield m


class Simulateur:
    """Une personne qui marche le long des points donnés, avec un GPS imprécis.

    `ecarts` permet de simuler une erreur de parcours : {indice_du_pas: cap_force}.
    """

    def __init__(self, points, vitesse=1.2, pas=1.0, bruit_gps=2.0, bruit_cap=8.0,
                 acceleration=1.0, graine=1, ecarts=None):
        self.points = list(points)
        self.vitesse, self.pas = vitesse, pas
        self.bruit_gps, self.bruit_cap = bruit_gps, bruit_cap
        self.acceleration = acceleration
        self.hasard = random.Random(graine)
        self.ecarts = ecarts or {}
        self.position = self.points[0]
        self.cap = geo.cap(self.points[0], self.points[1]) if len(self.points) > 1 else 0.0
        self.cible = 1
        self.instant = 0.0

    def nouveau_trajet(self, points):
        """Après un recalcul : suivre le nouvel itinéraire depuis la position actuelle."""
        self.points = list(points)
        self.cible = 1

    def __iter__(self):
        n = 0
        while True:
            if n in self.ecarts:
                self.cap = self.ecarts[n]
                self.position = geo.deplace(self.position, self.cap, self.vitesse * self.pas)
            elif self.cible < len(self.points):
                cible = self.points[self.cible]
                reste = geo.distance(self.position, cible)
                avance = self.vitesse * self.pas
                self.cap = geo.cap(self.position, cible)
                if reste <= avance:
                    self.position = cible
                    self.cible += 1
                else:
                    self.position = geo.deplace(self.position, self.cap, avance)
            self.instant += self.pas
            n += 1
            mesure = geo.deplace(self.position, self.hasard.uniform(0, 360),
                                 abs(self.hasard.gauss(0, self.bruit_gps)))
            cap = (self.cap + self.hasard.gauss(0, self.bruit_cap)) % 360
            if self.acceleration > 0:
                time.sleep(self.pas / self.acceleration)
            yield Mesure(mesure, cap, self.instant)
