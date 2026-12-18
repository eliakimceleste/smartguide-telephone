"""Images pour le mémoire : photo | vérité | prédiction, côte à côte.

    python visualiser.py --poids sortie/meilleur.pt --donnees sidewalk --nombre 8
    python visualiser.py --poids sortie/meilleur.pt --photos mes_photos/   (photos sans annotation)
"""
import argparse
import os

import numpy as np
import torch
from PIL import Image

import donnees as D
from classes import COULEURS, IGNORE, NB_CLASSES, NOMS
from modele import DECODEURS, cree

PALETTE = np.array(COULEURS + [(0, 0, 0)] * (256 - len(COULEURS)), dtype=np.uint8)
PALETTE[IGNORE] = (0, 0, 0)


def couleur(masque):
    return Image.fromarray(PALETTE[masque.astype(np.uint8)])


def denormalise(x):
    x = x.numpy().transpose(1, 2, 0) * D.ECART + D.MOYENNE
    return Image.fromarray((np.clip(x, 0, 1) * 255).astype(np.uint8))


def legende(largeur):
    import unicodedata
    from PIL import ImageDraw, ImageFont
    try:
        police = ImageFont.truetype("DejaVuSans.ttf", 11)
    except OSError:  # police de base : pas d'accents
        police = None
    im = Image.new("RGB", (largeur, 24), (255, 255, 255))
    d, x = ImageDraw.Draw(im), 6
    for nom, c in zip(NOMS, COULEURS):
        if police is None:
            nom = "".join(ch for ch in unicodedata.normalize("NFD", nom) if unicodedata.category(ch) != "Mn")
        d.rectangle([x, 6, x + 12, 18], fill=c)
        d.text((x + 16, 6), nom, fill=(0, 0, 0), font=police)
        x += 16 + 7 * len(nom) + 14
    return im


@torch.no_grad()
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--poids", required=True)
    p.add_argument("--encodeur", default="resnet18")
    p.add_argument("--decodeur", choices=list(DECODEURS), default="standard")
    p.add_argument("--donnees", choices=["sidewalk", "camvid", "dossier"], default="sidewalk")
    p.add_argument("--camvid", default="~/CamVid")
    p.add_argument("--dossier", default="photos_cotonou/test")
    p.add_argument("--photos", help="dossier de photos sans annotation")
    p.add_argument("--nombre", type=int, default=8)
    p.add_argument("--taille", type=int, nargs=2, default=[240, 320])
    p.add_argument("--sortie", default="visuels")
    a = p.parse_args()
    os.makedirs(a.sortie, exist_ok=True)
    m = cree(NB_CLASSES, a.encodeur, a.decodeur, pre_entraine=False)
    m.load_state_dict(torch.load(a.poids, map_location="cpu"))
    m.eval()
    t = D.Transformation(tuple(a.taille), entrainement=False)
    if a.photos:
        fichiers = sorted(os.path.join(a.photos, f) for f in os.listdir(a.photos))[: a.nombre]
        elements = [(t(Image.open(f).convert("RGB"), Image.new("L", (8, 8), IGNORE))[0], None) for f in fichiers]
    else:
        jeu = {"sidewalk": lambda: D.SidewalkSemantic("test", t),
               "camvid": lambda: D.CamVid(os.path.expanduser(a.camvid), "test", t),
               "dossier": lambda: D.Dossier(a.dossier, t)}[a.donnees]()
        elements = [jeu[k] for k in range(min(a.nombre, len(jeu)))]
    for k, (image, verite) in enumerate(elements):
        prediction = m(image[None]).argmax(1)[0].numpy()
        vues = [denormalise(image)] + ([couleur(verite.numpy())] if verite is not None else []) + [couleur(prediction)]
        w, h = vues[0].size
        planche = Image.new("RGB", (w * len(vues), h + 24), (255, 255, 255))
        for i, v in enumerate(vues):
            planche.paste(v, (i * w, 0))
        planche.paste(legende(w * len(vues)), (0, h))
        planche.save(os.path.join(a.sortie, f"exemple_{k:02d}.png"))
    print(f"{len(elements)} images dans {a.sortie}/")


if __name__ == "__main__":
    main()
