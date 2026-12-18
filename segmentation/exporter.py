"""Export du modèle entraîné en ONNX (pour le téléphone et pour la conversion
RKNN vers la puce IA de la Radxa), avec vérification : le modèle ONNX doit
donner les mêmes masques que le modèle PyTorch.

    python exporter.py --poids sortie/meilleur.pt --sortie smartguide_seg.onnx
"""
import argparse

import numpy as np
import torch

from classes import NB_CLASSES
from modele import DECODEURS, cree


def exporte(modele, fichier, taille=(240, 320)):
    modele.eval()
    x = torch.randn(1, 3, *taille)
    torch.onnx.export(modele, x, fichier, input_names=["image"], output_names=["scores"],
                      opset_version=13, do_constant_folding=True, dynamo=False)
    import onnxruntime as ort
    attendu = modele(x).detach().numpy()
    obtenu = ort.InferenceSession(fichier, providers=["CPUExecutionProvider"]).run(None, {"image": x.numpy()})[0]
    accord = float((attendu.argmax(1) == obtenu.argmax(1)).mean())
    return {"ecart_max": float(np.abs(attendu - obtenu).max()), "accord_masques": accord}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--poids", required=True)
    p.add_argument("--encodeur", default="resnet18")
    p.add_argument("--decodeur", choices=list(DECODEURS), default="standard")
    p.add_argument("--taille", type=int, nargs=2, default=[240, 320])
    p.add_argument("--sortie", default="smartguide_seg.onnx")
    a = p.parse_args()
    m = cree(NB_CLASSES, a.encodeur, a.decodeur, pre_entraine=False)
    m.load_state_dict(torch.load(a.poids, map_location="cpu"))
    print(exporte(m, a.sortie, tuple(a.taille)))
