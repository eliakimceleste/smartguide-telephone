"""Entraînement du réseau de segmentation SmartGuide.

Exemples :
    python entrainer.py --donnees sidewalk --encodeur resnet18 --epoques 40
    python entrainer.py --donnees camvid --camvid ~/CamVid --epoques 40
    python entrainer.py --donnees dossier --dossier photos_cotonou --reprendre sortie/meilleur.pt

Enregistre dans --sortie : meilleur.pt (meilleur mIoU en validation),
historique.json (perte et mIoU à chaque époque) et resultats_test.json.
"""
import argparse
import json
import os
import random
import time

import numpy as np
import torch
from torch import nn

import donnees as D
from classes import IGNORE, NB_CLASSES
from mesures import evalue, tableau, vitesse
from modele import DECODEURS, cree, nb_parametres


def jeux(args):
    ent, ev = D.Transformation(args.taille, True), D.Transformation(args.taille, False)
    if args.donnees == "sidewalk":
        return [D.SidewalkSemantic(p, t) for p, t in (("entrainement", ent), ("validation", ev), ("test", ev))]
    if args.donnees == "camvid":
        return [D.CamVid(os.path.expanduser(args.camvid), p, t)
                for p, t in (("entrainement", ent), ("validation", ev), ("test", ev))]
    # Nos photos : dossier/entrainement, dossier/validation, dossier/test
    return [D.Dossier(os.path.join(args.dossier, p), t)
            for p, t in (("entrainement", ent), ("validation", ev), ("test", ev))]


def main(liste=None):
    p = argparse.ArgumentParser()
    p.add_argument("--donnees", choices=["sidewalk", "camvid", "dossier"], default="sidewalk")
    p.add_argument("--camvid", default="~/CamVid")
    p.add_argument("--dossier", default="photos_cotonou")
    p.add_argument("--encodeur", choices=["resnet18", "mobilenetv3"], default="resnet18")
    p.add_argument("--decodeur", choices=list(DECODEURS), default="standard",
                   help="leger : deux fois moins de canaux, pour le téléphone et la carte")
    p.add_argument("--sans-pre-entrainement", action="store_true", help="pour l'expérience de comparaison")
    p.add_argument("--taille", type=int, nargs=2, default=[240, 320], metavar=("H", "L"))
    p.add_argument("--epoques", type=int, default=40)
    p.add_argument("--lot", type=int, default=16)
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--limite", type=int, default=0, help="n'utiliser que N images (essai rapide)")
    p.add_argument("--reprendre", help="poids de départ (ex. modèle entraîné sur sidewalk)")
    p.add_argument("--sortie", default="sortie")
    p.add_argument("--graine", type=int, default=0)
    args = p.parse_args(liste)

    random.seed(args.graine); np.random.seed(args.graine); torch.manual_seed(args.graine)
    appareil = "cuda" if torch.cuda.is_available() else "cpu"
    os.makedirs(args.sortie, exist_ok=True)

    entrainement, validation, test = jeux(args)
    if args.limite:
        entrainement = torch.utils.data.Subset(entrainement, range(min(args.limite, len(entrainement))))
        validation = torch.utils.data.Subset(validation, range(min(max(4, args.limite // 4), len(validation))))
        test = torch.utils.data.Subset(test, range(min(max(4, args.limite // 4), len(test))))
    charge = lambda j, m: torch.utils.data.DataLoader(j, batch_size=args.lot, shuffle=m, num_workers=2,
                                                      drop_last=m and len(j) > args.lot)
    c_ent, c_val, c_test = charge(entrainement, True), charge(validation, False), charge(test, False)

    modele = cree(NB_CLASSES, args.encodeur, args.decodeur, pre_entraine=not args.sans_pre_entrainement).to(appareil)
    if args.reprendre:
        modele.load_state_dict(torch.load(args.reprendre, map_location=appareil))
    print(f"{args.encodeur} + décodeur {args.decodeur} : {nb_parametres(modele) / 1e6:.1f} M paramètres, {len(entrainement)} images "
          f"d'entraînement, appareil {appareil}")

    poids = D.poids_des_classes(entrainement, NB_CLASSES).to(appareil)
    print("poids des classes :", [round(x, 2) for x in poids.tolist()])
    perte_fn = nn.CrossEntropyLoss(weight=poids, ignore_index=IGNORE)
    # L'encodeur sait déjà « voir » : on l'ajuste 10 fois plus doucement que le décodeur, neuf.
    optim = torch.optim.AdamW([
        {"params": modele.encodeur.parameters(), "lr": args.lr / 10},
        {"params": [q for n, q in modele.named_parameters() if not n.startswith("encodeur.")], "lr": args.lr},
    ], weight_decay=1e-4)
    pas = torch.optim.lr_scheduler.OneCycleLR(optim, max_lr=[args.lr / 10, args.lr],
                                              total_steps=max(1, args.epoques * len(c_ent)))
    historique, meilleur = [], -1.0
    for epoque in range(1, args.epoques + 1):
        modele.train()
        debut, total, n = time.time(), 0.0, 0
        for images, masques in c_ent:
            images, masques = images.to(appareil), masques.to(appareil)
            perte = perte_fn(modele(images), masques)
            optim.zero_grad(); perte.backward(); optim.step(); pas.step()
            total += perte.item() * len(images); n += len(images)
        res = evalue(modele, c_val, appareil)
        historique.append({"epoque": epoque, "perte": total / max(1, n), "mIoU_validation": res["mIoU"]})
        print(f"époque {epoque:3d}  perte {total / max(1, n):.3f}  mIoU validation {res['mIoU']:.3f}  "
              f"({time.time() - debut:.0f} s)", flush=True)
        if res["mIoU"] > meilleur:
            meilleur = res["mIoU"]
            torch.save(modele.state_dict(), os.path.join(args.sortie, "meilleur.pt"))
        json.dump(historique, open(os.path.join(args.sortie, "historique.json"), "w"), indent=1)

    modele.load_state_dict(torch.load(os.path.join(args.sortie, "meilleur.pt"), map_location=appareil))
    res = evalue(modele, c_test, appareil)
    res["vitesse_cpu"] = vitesse(modele.cpu(), tuple(args.taille))
    res["parametres"] = nb_parametres(modele)
    res["config"] = vars(args)
    json.dump(res, open(os.path.join(args.sortie, "resultats_test.json"), "w"), indent=1, ensure_ascii=False)
    print("\nTEST (meilleur modèle)\n" + tableau(res))
    print(f"vitesse sur ce processeur : {res['vitesse_cpu']['ms_par_image']:.0f} ms par image")
    return res


if __name__ == "__main__":
    main()
