"""Classes du modèle de segmentation SmartGuide, et passage des classes des
jeux de données publics vers les nôtres.

Six classes, choisies pour ce que le casque doit dire, pas pour décrire
toute la scène (voir JUSTIFICATIONS.md, section 3) :

    0 autre           ciel, ponts, ce qui ne compte pas pour marcher
    1 chaussée        là où roulent les véhicules : à éviter
    2 zone piétonne   trottoir, bas-côté en terre, passage piéton
    3 personne        piéton (aussi le conducteur d'un deux-roues)
    4 véhicule        voiture, moto, vélo, camion, bus…
    5 obstacle fixe   poteau, mur, clôture, arbre, bordure, panneau…

IGNORE (255) : pixels non annotés ou incertains, exclus de l'apprentissage
et des mesures.
"""

NOMS = ["autre", "chaussée", "zone piétonne", "personne", "véhicule", "obstacle fixe"]
NB_CLASSES = len(NOMS)
IGNORE = 255
# Couleurs pour les images de résultat (RVB).
COULEURS = [(70, 70, 70), (200, 40, 40), (40, 200, 80), (255, 210, 0), (40, 120, 255), (190, 90, 255)]

AUTRE, CHAUSSEE, PIETON, PERSONNE, VEHICULE, OBSTACLE = range(NB_CLASSES)

# segments/sidewalk-semantic (Segments.ai, Belgique, vue de piéton, CC BY-NC 4.0).
# Correspondance par NOM de classe : elle ne dépend pas de l'ordre des identifiants,
# qui sont lus dans le fichier id2label.json du jeu de données.
SIDEWALK = {
    "flat-road": CHAUSSEE, "flat-cyclinglane": CHAUSSEE, "flat-parkingdriveway": CHAUSSEE,
    "flat-railtrack": CHAUSSEE,
    "flat-sidewalk": PIETON, "flat-crosswalk": PIETON, "nature-terrain": PIETON,
    "human-person": PERSONNE, "human-rider": PERSONNE,
    "vehicle-car": VEHICULE, "vehicle-truck": VEHICULE, "vehicle-bus": VEHICULE,
    "vehicle-tramtrain": VEHICULE, "vehicle-motorcycle": VEHICULE, "vehicle-bicycle": VEHICULE,
    "vehicle-caravan": VEHICULE, "vehicle-cartrailer": VEHICULE,
    "flat-curb": OBSTACLE, "construction-building": OBSTACLE, "construction-door": OBSTACLE,
    "construction-wall": OBSTACLE, "construction-fenceguardrail": OBSTACLE,
    "construction-stairs": OBSTACLE, "object-pole": OBSTACLE, "object-trafficsign": OBSTACLE,
    "object-trafficlight": OBSTACLE, "nature-vegetation": OBSTACLE,
    "sky": AUTRE, "construction-bridge": AUTRE, "construction-tunnel": AUTRE,
    "void-dynamic": AUTRE, "void-static": AUTRE,
    "unlabeled": IGNORE, "void-unclear": IGNORE, "void-ground": IGNORE,
}

# CamVid, version SegNet (Cambridge, vue de voiture, 11 classes + non annoté).
CAMVID_NOMS = ["Sky", "Building", "Pole", "Road", "Pavement", "Tree", "SignSymbol",
               "Fence", "Car", "Pedestrian", "Bicyclist", "Unlabelled"]
CAMVID = {
    "Sky": AUTRE, "Building": OBSTACLE, "Pole": OBSTACLE, "Road": CHAUSSEE,
    "Pavement": PIETON, "Tree": OBSTACLE, "SignSymbol": OBSTACLE, "Fence": OBSTACLE,
    "Car": VEHICULE, "Pedestrian": PERSONNE, "Bicyclist": VEHICULE, "Unlabelled": IGNORE,
}


def table(id2label, correspondance):
    """Table de 256 valeurs : identifiant d'origine → notre classe (IGNORE si inconnu)."""
    t = [IGNORE] * 256
    inconnues = []
    for ident, nom in id2label.items():
        if nom in correspondance:
            t[int(ident)] = correspondance[nom]
        else:
            inconnues.append(nom)
    if inconnues:
        raise ValueError(f"Classes sans correspondance : {inconnues}")
    return t
