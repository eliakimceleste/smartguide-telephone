import os
import sys

import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from classes import CAMVID, CAMVID_NOMS, IGNORE, NB_CLASSES, SIDEWALK, table  # noqa: E402
from mesures import Confusion  # noqa: E402
from modele import SegmentationUNet, nb_parametres  # noqa: E402

SIDEWALK_ID2LABEL = {str(i): n for i, n in enumerate([
    "unlabeled", "flat-road", "flat-sidewalk", "flat-crosswalk", "flat-cyclinglane", "flat-parkingdriveway",
    "flat-railtrack", "flat-curb", "human-person", "human-rider", "vehicle-car", "vehicle-truck", "vehicle-bus",
    "vehicle-tramtrain", "vehicle-motorcycle", "vehicle-bicycle", "vehicle-caravan", "vehicle-cartrailer",
    "construction-building", "construction-door", "construction-wall", "construction-fenceguardrail",
    "construction-bridge", "construction-tunnel", "construction-stairs", "object-pole", "object-trafficsign",
    "object-trafficlight", "nature-vegetation", "nature-terrain", "sky", "void-ground", "void-dynamic",
    "void-static", "void-unclear"])}


def test_correspondances_completes():
    t = table(SIDEWALK_ID2LABEL, SIDEWALK)
    assert t[1] == 1 and t[2] == 2 and t[14] == 4 and t[25] == 5 and t[0] == IGNORE
    t = table({str(i): n for i, n in enumerate(CAMVID_NOMS)}, CAMVID)
    assert t[3] == 1 and t[4] == 2 and t[9] == 3 and t[11] == IGNORE


def test_formes_et_taille():
    for enc in ("resnet18", "mobilenetv3"):
        m = SegmentationUNet(NB_CLASSES, enc, pre_entraine=False).eval()
        with torch.no_grad():
            y = m(torch.randn(1, 3, 240, 320))
        assert y.shape == (1, NB_CLASSES, 240, 320)
    assert 13e6 < nb_parametres(SegmentationUNet(NB_CLASSES, pre_entraine=False)) < 16e6


def test_iou():
    c = Confusion(3)
    c.ajoute(np.array([0, 1, 1, 2]), np.array([0, 1, 2, IGNORE]))
    iou = c.iou()
    assert iou[0] == 1.0 and iou[1] == 0.5 and iou[2] == 0.0
