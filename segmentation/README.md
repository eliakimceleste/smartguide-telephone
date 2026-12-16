# Segmentation SmartGuide

Réseau ResNet-18 (pré-entraîné ImageNet) + décodeur U-Net, 6 classes :
autre, chaussée, zone piétonne, personne, véhicule, obstacle fixe.
Les choix et leurs raisons sont dans [JUSTIFICATIONS.md](JUSTIFICATIONS.md).

| Fichier | Rôle |
| --- | --- |
| `classes.py` | les 6 classes et les correspondances depuis sidewalk-semantic et CamVid |
| `modele.py` | le réseau (encodeur ResNet-18 ou MobileNetV3 + décodeur U-Net) |
| `donnees.py` | chargement des jeux, augmentations, poids des classes |
| `entrainer.py` | entraînement, choix du meilleur modèle en validation, mesures en test |
| `mesures.py` | IoU par classe, mIoU, vitesse |
| `visualiser.py` | images photo / vérité / prédiction |
| `exporter.py` | export ONNX vérifié (téléphone, puis Radxa) |
| `entrainement_colab.ipynb` | tout lancer sur Google Colab (GPU gratuit) |

Entraînement : ouvrir le notebook dans Colab
(https://colab.research.google.com/github/eliakimceleste/smartguide-telephone/blob/segmentation/segmentation/entrainement_colab.ipynb).
