"""Découpe un modèle ONNX en morceaux de 2 Mo pour la page web (téléchargement
avec reprise sur une connexion mobile instable).

    python decoupe_modele.py smartguide_seg.onnx dossier_page/modele.onnx
crée dossier_page/modele.onnx.json et modele.onnx.000, .001, …
"""
import json
import os
import sys

TAILLE = 2 * 1024 * 1024


def decoupe(source, cible):
    octets = open(source, "rb").read()
    parties = (len(octets) + TAILLE - 1) // TAILLE
    for i in range(parties):
        open(f"{cible}.{i:03d}", "wb").write(octets[i * TAILLE:(i + 1) * TAILLE])
    json.dump({"taille": len(octets), "parties": parties}, open(cible + ".json", "w"))
    return parties


if __name__ == "__main__":
    print(decoupe(sys.argv[1], sys.argv[2]), "morceaux")
