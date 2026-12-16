"""Mesures du mémoire : IoU par classe, mIoU, précision par pixel, vitesse."""
import time

import numpy as np
import torch

from classes import IGNORE, NOMS


class Confusion:
    """Matrice de confusion cumulée sur tout un jeu d'évaluation."""

    def __init__(self, nb_classes):
        self.n = nb_classes
        self.m = np.zeros((nb_classes, nb_classes), dtype=np.int64)

    def ajoute(self, prediction, verite):
        p, v = prediction.ravel(), verite.ravel()
        garde = v != IGNORE
        self.m += np.bincount(self.n * v[garde] + p[garde], minlength=self.n * self.n).reshape(self.n, self.n)

    def iou(self):
        """IoU = pixels bien classés / (prédits ∪ réels) pour chaque classe."""
        inter = np.diag(self.m)
        union = self.m.sum(0) + self.m.sum(1) - inter
        return np.where(union > 0, inter / np.maximum(union, 1), np.nan)

    def resume(self):
        iou = self.iou()
        return {"mIoU": float(np.nanmean(iou)),
                "precision_pixels": float(np.diag(self.m).sum() / max(1, self.m.sum())),
                "iou": {n: (None if np.isnan(x) else float(x)) for n, x in zip(NOMS, iou)}}


@torch.no_grad()
def evalue(modele, chargeur, appareil, nb_classes=len(NOMS)):
    modele.eval()
    c = Confusion(nb_classes)
    for images, masques in chargeur:
        prediction = modele(images.to(appareil)).argmax(1).cpu().numpy()
        c.ajoute(prediction, masques.numpy())
    return c.resume()


@torch.no_grad()
def vitesse(modele, taille=(240, 320), repetitions=30, appareil="cpu"):
    """Temps moyen d'une image (ms) et images par seconde, sur le processeur."""
    modele.eval().to(appareil)
    x = torch.randn(1, 3, *taille, device=appareil)
    for _ in range(3):
        modele(x)
    debut = time.perf_counter()
    for _ in range(repetitions):
        modele(x)
    ms = (time.perf_counter() - debut) / repetitions * 1000
    return {"ms_par_image": ms, "images_par_seconde": 1000 / ms}


def tableau(resultats):
    lignes = [f"mIoU : {resultats['mIoU']:.3f}   précision pixels : {resultats['precision_pixels']:.3f}"]
    for nom, x in resultats["iou"].items():
        lignes.append(f"  {nom:15} {'—' if x is None else f'{x:.3f}'}")
    return "\n".join(lignes)
