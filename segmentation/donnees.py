"""Jeux de données pour l'entraînement, tous ramenés aux 6 classes SmartGuide.

- SidewalkSemantic : segments/sidewalk-semantic (Hugging Face, vue de piéton).
- CamVid : version SegNet (dossiers train/, trainannot/, val/, valannot/…).
- Dossier : nos propres photos (images/*.jpg + masques/*.png déjà en classes
  SmartGuide), pour Cotonou.

Chaque élément rend (image normalisée 3×H×W, masque H×W en entiers).
"""
import json
import os
import random

import numpy as np
import torch
from PIL import Image, ImageEnhance

from classes import CAMVID, CAMVID_NOMS, IGNORE, SIDEWALK, table

MOYENNE = np.array([0.485, 0.456, 0.406], dtype=np.float32)   # ImageNet : l'encodeur a appris avec
ECART = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def normalise(image):
    x = (np.asarray(image, dtype=np.float32) / 255.0 - MOYENNE) / ECART
    return torch.from_numpy(x.transpose(2, 0, 1).copy())


class Transformation:
    """Mêmes déformations pour l'image et le masque. Entraînement : échelle et
    recadrage aléatoires, miroir, lumière (soleil, ombre) ; évaluation :
    simple redimensionnement."""

    def __init__(self, taille=(240, 320), entrainement=True):
        self.h, self.w = taille
        self.entrainement = entrainement

    def __call__(self, image, masque):
        if self.entrainement:
            echelle = random.uniform(1.0, 1.6)
            h, w = int(self.h * echelle), int(self.w * echelle)
            image = image.resize((w, h), Image.BILINEAR)
            masque = masque.resize((w, h), Image.NEAREST)
            x, y = random.randint(0, w - self.w), random.randint(0, h - self.h)
            image = image.crop((x, y, x + self.w, y + self.h))
            masque = masque.crop((x, y, x + self.w, y + self.h))
            if random.random() < 0.5:
                image = image.transpose(Image.FLIP_LEFT_RIGHT)
                masque = masque.transpose(Image.FLIP_LEFT_RIGHT)
            image = ImageEnhance.Brightness(image).enhance(random.uniform(0.6, 1.4))
            image = ImageEnhance.Contrast(image).enhance(random.uniform(0.7, 1.3))
            image = ImageEnhance.Color(image).enhance(random.uniform(0.7, 1.3))
        else:
            image = image.resize((self.w, self.h), Image.BILINEAR)
            masque = masque.resize((self.w, self.h), Image.NEAREST)
        return normalise(image), torch.from_numpy(np.asarray(masque, dtype=np.int64).copy())


class _Base(torch.utils.data.Dataset):
    def __init__(self, transformation):
        self.transformation = transformation

    def _rend(self, image, masque_origine):
        masque = Image.fromarray(self.lut[np.asarray(masque_origine, dtype=np.uint8)])
        return self.transformation(image.convert("RGB"), masque)


class SidewalkSemantic(_Base):
    """segments/sidewalk-semantic : une seule partie publiée, découpée ici en
    entraînement / validation / test (80 / 10 / 10, toujours la même graine)."""

    DEPOT = "segments/sidewalk-semantic"

    def __init__(self, partie, transformation, graine=0):
        super().__init__(transformation)
        from datasets import load_dataset
        from huggingface_hub import hf_hub_download
        id2label = json.load(open(hf_hub_download(self.DEPOT, "id2label.json", repo_type="dataset")))
        self.lut = np.array(table(id2label, SIDEWALK), dtype=np.uint8)
        self.donnees = load_dataset(self.DEPOT, split="train")
        ordre = list(range(len(self.donnees)))
        random.Random(graine).shuffle(ordre)
        n = len(ordre)
        coupes = {"entrainement": ordre[: int(0.8 * n)], "validation": ordre[int(0.8 * n): int(0.9 * n)],
                  "test": ordre[int(0.9 * n):]}
        self.indices = coupes[partie]

    def __len__(self):
        return len(self.indices)

    def __getitem__(self, k):
        e = self.donnees[self.indices[k]]
        return self._rend(e["pixel_values"], e["label"])


class CamVid(_Base):
    PARTIES = {"entrainement": "train", "validation": "val", "test": "test"}

    def __init__(self, dossier, partie, transformation):
        super().__init__(transformation)
        self.lut = np.array(table({str(i): n for i, n in enumerate(CAMVID_NOMS)}, CAMVID), dtype=np.uint8)
        d = self.PARTIES[partie]
        self.images = sorted(os.path.join(dossier, d, f) for f in os.listdir(os.path.join(dossier, d)))
        self.masques = [os.path.join(dossier, d + "annot", os.path.basename(f)) for f in self.images]

    def __len__(self):
        return len(self.images)

    def __getitem__(self, k):
        return self._rend(Image.open(self.images[k]), Image.open(self.masques[k]))


class Dossier(_Base):
    """Nos photos : <dossier>/images/x.jpg et <dossier>/masques/x.png (valeurs 0 à 5, 255 = ignoré)."""

    def __init__(self, dossier, transformation):
        super().__init__(transformation)
        self.lut = np.arange(256, dtype=np.uint8)
        self.images = sorted(os.path.join(dossier, "images", f) for f in os.listdir(os.path.join(dossier, "images")))
        self.masques = [os.path.join(dossier, "masques", os.path.splitext(os.path.basename(f))[0] + ".png")
                        for f in self.images]

    def __len__(self):
        return len(self.images)

    def __getitem__(self, k):
        return self._rend(Image.open(self.images[k]), Image.open(self.masques[k]))


def poids_des_classes(jeu, nb_classes, echantillons=200):
    """Poids inverses de la fréquence (log), pour que les petites classes
    (poteaux, personnes) comptent autant que la chaussée qui couvre l'image."""
    compte = np.zeros(nb_classes)
    for k in range(min(len(jeu), echantillons)):
        m = jeu[k][1].numpy()
        compte += np.bincount(m[m != IGNORE].ravel(), minlength=nb_classes)[:nb_classes]
    frequence = compte / max(1, compte.sum())
    return torch.tensor(1.0 / np.log(1.02 + frequence), dtype=torch.float32)
