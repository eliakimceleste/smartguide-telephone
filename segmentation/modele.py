"""Réseau de segmentation SmartGuide : encodeur pré-entraîné + décodeur U-Net.

- Encodeur : ResNet-18 (ou MobileNetV3-Large, pour la comparaison du mémoire),
  pré-entraîné sur ImageNet, sans sa tête de classification (avgpool + fc).
  On récupère ses caractéristiques à 5 étages : 1/2, 1/4, 1/8, 1/16, 1/32 de
  la taille de l'image.
- Décodeur U-Net : à chaque étage, on double la taille (interpolation
  bilinéaire), on concatène les caractéristiques de l'encodeur au même étage
  (raccourci) et on mélange par deux convolutions 3×3.
- Sortie : un score par classe et par pixel, à la taille de l'image.

Seules des opérations simples (convolution, normalisation, ReLU,
interpolation, concaténation) : elles s'exportent en ONNX et se convertissent
pour la puce IA de la Radxa (RKNN).
"""
import torch
from torch import nn
from torch.nn import functional as F
import torchvision


class BlocConv(nn.Sequential):
    def __init__(self, entree, sortie):
        super().__init__(
            nn.Conv2d(entree, sortie, 3, padding=1, bias=False), nn.BatchNorm2d(sortie), nn.ReLU(inplace=True),
            nn.Conv2d(sortie, sortie, 3, padding=1, bias=False), nn.BatchNorm2d(sortie), nn.ReLU(inplace=True))


class Remontee(nn.Module):
    """Un étage du décodeur : agrandir ×2, ajouter le raccourci, convolutions."""

    def __init__(self, entree, raccourci, sortie):
        super().__init__()
        self.conv = BlocConv(entree + raccourci, sortie)

    def forward(self, x, r):
        x = F.interpolate(x, size=r.shape[-2:], mode="bilinear", align_corners=False)
        return self.conv(torch.cat([x, r], dim=1))


class EncodeurResNet18(nn.Module):
    canaux = (64, 64, 128, 256, 512)

    def __init__(self, pre_entraine=True):
        super().__init__()
        poids = torchvision.models.ResNet18_Weights.IMAGENET1K_V1 if pre_entraine else None
        r = torchvision.models.resnet18(weights=poids)
        # La tête de classification (r.avgpool, r.fc) n'est pas reprise.
        self.souche = nn.Sequential(r.conv1, r.bn1, r.relu)   # 1/2
        self.pool = r.maxpool                                  # 1/4
        self.etages = nn.ModuleList([r.layer1, r.layer2, r.layer3, r.layer4])

    def forward(self, x):
        x = self.souche(x)
        sorties = [x]
        x = self.pool(x)
        for etage in self.etages:
            x = etage(x)
            sorties.append(x)
        return sorties   # 1/2, 1/4, 1/8, 1/16, 1/32


class EncodeurMobileNetV3(nn.Module):
    canaux = (16, 24, 40, 112, 960)
    sorties_a = (1, 3, 6, 12, 16)   # indices des blocs de fin d'étage (1/2 … 1/32)

    def __init__(self, pre_entraine=True):
        super().__init__()
        poids = torchvision.models.MobileNet_V3_Large_Weights.IMAGENET1K_V1 if pre_entraine else None
        self.blocs = torchvision.models.mobilenet_v3_large(weights=poids).features

    def forward(self, x):
        sorties = []
        for i, bloc in enumerate(self.blocs):
            x = bloc(x)
            if i in self.sorties_a:
                sorties.append(x)
        return sorties


ENCODEURS = {"resnet18": EncodeurResNet18, "mobilenetv3": EncodeurMobileNetV3}


class SegmentationUNet(nn.Module):
    def __init__(self, nb_classes, encodeur="resnet18", pre_entraine=True, largeur=(256, 128, 64, 32)):
        super().__init__()
        self.encodeur = ENCODEURS[encodeur](pre_entraine)
        c = self.encodeur.canaux
        l1, l2, l3, l4 = largeur
        self.haut1 = Remontee(c[4], c[3], l1)   # 1/32 → 1/16
        self.haut2 = Remontee(l1, c[2], l2)     # → 1/8
        self.haut3 = Remontee(l2, c[1], l3)     # → 1/4
        self.haut4 = Remontee(l3, c[0], l4)     # → 1/2
        self.tete = nn.Conv2d(l4, nb_classes, 1)

    def forward(self, x):
        e1, e2, e3, e4, e5 = self.encodeur(x)
        y = self.haut1(e5, e4)
        y = self.haut2(y, e3)
        y = self.haut3(y, e2)
        y = self.haut4(y, e1)
        y = self.tete(y)
        return F.interpolate(y, size=x.shape[-2:], mode="bilinear", align_corners=False)


# Largeur (nombre de canaux) des 4 étages du décodeur. « léger » divise le calcul
# du décodeur par 3 environ (mesuré : 3,0 → 1,1 G opérations en 320 × 240 avec ResNet-18).
DECODEURS = {"standard": (256, 128, 64, 32), "leger": (128, 64, 32, 16)}


def cree(nb_classes, encodeur="resnet18", decodeur="standard", pre_entraine=True):
    return SegmentationUNet(nb_classes, encodeur, pre_entraine, DECODEURS[decodeur])


def nb_parametres(modele):
    return sum(p.numel() for p in modele.parameters())
