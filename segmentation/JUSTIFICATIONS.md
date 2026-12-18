# Segmentation de la scène : choix et justifications

Document de travail pour le mémoire. Chaque choix est accompagné de sa raison
et de la façon dont il sera vérifié. Les chiffres marqués « à mesurer » ne
sont pas encore connus.

## 1. Le besoin

Le guidage GPS dit **quelle rue** prendre, mais pas **où marcher dans la
rue** : le GPS d'un téléphone se trompe de 5 à 15 m en ville, plus que la
largeur d'une rue. Le casque doit donc voir lui-même la scène pour :

1. dire à l'utilisateur s'il est sur la **chaussée** (danger) ou sur une
   **zone piétonne** (trottoir, bas-côté) ;
2. signaler les **obstacles** dans son couloir de marche, en les nommant.

## 2. Pourquoi la segmentation sémantique (et pas seulement la détection)

| Besoin | Détection (boîtes) | Segmentation (pixel par pixel) |
| --- | --- | --- |
| Nommer un obstacle (moto, poteau) | oui | oui |
| Savoir où finit la chaussée | non : une chaussée n'est pas un objet, une boîte la couvrirait mal | oui : la limite est connue au pixel |
| Un seul modèle pour les deux | non | oui |

Un seul réseau de segmentation répond aux deux besoins. Il évite aussi la
partie la plus complexe d'un détecteur (ancres, suppression des doublons),
ce qui permet de **concevoir et d'expliquer tout le modèle** dans le mémoire.

## 3. Les six classes

Elles sont choisies pour **ce que le casque doit dire**, pas pour décrire
toute la scène : moins de classes, c'est un modèle plus léger et plus
facile à entraîner avec peu de données.

| Classe | Contenu | Ce que le casque en fait |
| --- | --- | --- |
| 0 autre | ciel, ponts… | rien |
| 1 chaussée | route, piste cyclable, voie ferrée | alerte si l'utilisateur y marche |
| 2 zone piétonne | trottoir, passage piéton, bas-côté en terre | zone où marcher |
| 3 personne | piéton, conducteur de deux-roues | obstacle nommé |
| 4 véhicule | voiture, moto, vélo, bus, camion | obstacle nommé |
| 5 obstacle fixe | poteau, mur, clôture, arbre, bordure, panneau | obstacle nommé |

Choix discutables, assumés et à discuter dans le mémoire :
- le **bas-côté en terre** est classé zone piétonne : à Cotonou, c'est
  souvent le seul endroit où marcher ;
- la **bordure de trottoir** est un obstacle fixe : elle fait trébucher ;
- le **passage piéton** est une zone piétonne, mais le casque ne guide pas
  la traversée des rues (hors périmètre du cahier des charges).

Les tables de correspondance sont dans `classes.py`.

## 4. L'architecture : encodeur ResNet-18 + décodeur U-Net

- **Encodeur ResNet-18 pré-entraîné sur ImageNet**, sans sa tête de
  classification. Il a appris à reconnaître bords, textures et formes sur
  plus d'un million d'images : on l'ajuste à nos rues (apprentissage par
  transfert) au lieu de tout apprendre avec peu de photos.
- **Décodeur U-Net** écrit pour ce projet : quatre étages qui agrandissent
  les caractéristiques ×2, avec à chaque étage un raccourci depuis
  l'encodeur pour retrouver des limites nettes (chaussée / bas-côté).
- **Opérations simples uniquement** (convolution, normalisation, ReLU,
  interpolation bilinéaire, concaténation), toutes exportables en ONNX et
  convertibles pour la puce IA de la Radxa (RKNN).
- **Image d'entrée 320 × 240** : assez pour voir la chaussée et les
  obstacles à quelques mètres, quatre fois moins de calcul qu'en 640 × 480.

Pourquoi ResNet-18 et pas un réseau plus gros : c'est le plus petit ResNet,
ses couches sont des convolutions classiques bien gérées par les puces IA.
**Expérience de comparaison prévue** : même décodeur avec un encodeur
MobileNetV3-Large (plus léger, conçu pour les téléphones). On comparera
précision (mIoU) et vitesse sur le téléphone puis sur la Radxa.

Taille et vitesse : voir `resultats_test.json` après entraînement (à mesurer).

## 5. L'entraînement

- **Perte** : entropie croisée **pondérée** par l'inverse (logarithmique)
  de la fréquence de chaque classe, sinon le modèle apprendrait surtout la
  chaussée, qui couvre une grande partie des images, et négligerait les
  poteaux ou les personnes.
- **Optimiseur** AdamW, taux d'apprentissage en « un cycle » ; l'encodeur
  est ajusté 10 fois plus doucement que le décodeur, pour ne pas effacer ce
  qu'il a appris sur ImageNet.
- **Augmentations** : échelle, recadrage, miroir, luminosité, contraste et
  couleurs (soleil, ombre, heures différentes).
- **Sélection du modèle** : celui qui a le meilleur mIoU en **validation** ;
  le **test** n'est utilisé qu'une fois, à la fin.

## 6. Les données, en trois étapes

| Étape | Jeu | Pourquoi | Limite |
| --- | --- | --- | --- |
| A | **sidewalk-semantic** (Segments.ai, ~1 000 images, Belgique, CC BY-NC 4.0) | prises **à hauteur de piéton**, comme le casque ; trottoir, chaussée, bordure, poteaux annotés séparément ; téléchargeable tout de suite (compte Hugging Face) | rues européennes, bien délimitées |
| A' | **CamVid** (Cambridge, 701 images) | disponible sans compte ; sert à vérifier toute la chaîne et de second point de comparaison | vue depuis une voiture |
| B | **IDD** (India Driving Dataset) | rues sans trottoir ni marquage, plus proches de Cotonou | inscription obligatoire, vue de voiture |
| C | **Nos photos de Cotonou** | le vrai terrain : le **jeu de test final** du mémoire | à prendre et à annoter |

La licence CC BY-NC 4.0 de sidewalk-semantic autorise un usage non
commercial avec citation, ce qui couvre un mémoire.

Le point à souligner dans le mémoire : un modèle entraîné seulement sur des
rues européennes sera **mesuré** sur les photos de Cotonou (étape C). L'écart
de performance justifie l'ajout des données locales.

## 7. Comment on juge le modèle

- **IoU par classe** (pixels bien classés / union des pixels prédits et
  réels) et **mIoU** (moyenne des IoU), la mesure standard en segmentation ;
- **vitesse** : temps par image sur le PC, le téléphone, puis la Radxa ;
- **sur le terrain** : l'alerte « vous êtes sur la chaussée » est-elle juste
  sur des trajets réels (vrais positifs, fausses alertes).

## 8. Références

- He K. et al., *Deep Residual Learning for Image Recognition*, CVPR 2016 (ResNet).
- Ronneberger O. et al., *U-Net: Convolutional Networks for Biomedical Image Segmentation*, MICCAI 2015.
- Howard A. et al., *Searching for MobileNetV3*, ICCV 2019.
- Brostow G. et al., *Semantic object classes in video: A high-definition ground truth database*, Pattern Recognition Letters, 2009 (CamVid).
- Varma G. et al., *IDD: A Dataset for Exploring Problems of Autonomous Navigation in Unconstrained Environments*, WACV 2019.
- Segments.ai, *sidewalk-semantic*, Hugging Face, CC BY-NC 4.0.

## 9. Premiers résultats (modèle v1, 18/12/2026)

| Jeu de test | mIoU | Précision pixels | Chaussée | Zone piétonne | Personne |
| --- | --- | --- | --- | --- | --- |
| sidewalk-semantic (même terrain, 100 images) | 0,749 | 0,909 | 0,788 | 0,875 | 0,507 |
| CamVid (jamais vu, vue de voiture, 233 images) | 0,614 | 0,873 | 0,806 | 0,432 | 0,164 |

Lecture : le modèle sépare bien la chaussée du reste, mais un changement de
terrain fait chuter la zone piétonne et les personnes. C'est l'argument
chiffré pour ajouter des photos de Cotonou. Détail : `resultats/v1_resnet18/`.
