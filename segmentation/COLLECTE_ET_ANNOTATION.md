# Photos de Cotonou : collecte et annotation

Pourquoi : le modèle v1, entraîné sur des trottoirs belges, prend pour de la
« chaussée » des zones où l'on marche à Cotonou. Là-bas, la zone piétonne a
souvent **la même matière que la route** (même goudron, sable qui rejoint la
route) et **pas de bordure**. Seules des photos locales, annotées avec des
règles claires, peuvent le lui apprendre. C'est aussi le **jeu de test final**
du mémoire.

## 1. Collecte (page vision, bouton « Collecte »)

- Téléphone **tenu à hauteur de poitrine**, caméra vers l'avant, légèrement
  incliné vers le sol : la même position que pendant les tests.
- Une photo toutes les 2 s en marchant. Viser **300 photos utiles** pour
  l'entraînement, plus **60 pour le test**.
- **Varier** : rues goudronnées, rues en sable, pavés ; rues larges et ruelles ;
  matin, midi (soleil dur, ombres), fin d'après-midi ; marché, école, carrefour.
- **Test dans d'autres rues** que l'entraînement (au moins 3 rues réservées au
  test, jamais utilisées pour entraîner) : sinon le score serait trop optimiste.
- Garder les photos floues ou inclinées : on les trie ensuite (~1 sur 3 gardée,
  les photos successives se ressemblent beaucoup).
- Respect des personnes : pas de photos d'enfants seuls ni de visages en gros
  plan ; ne pas publier les photos, flouter les visages si une image va dans le
  mémoire.

## 2. Règles d'annotation (à compléter ensemble)

Les 6 classes ne changent pas. Ce qui compte, c'est **où on peut marcher sans
danger**, pas la matière du sol.

| Ce qu'on voit à Cotonou | Classe | Statut |
| --- | --- | --- |
| Voie où roulent voitures et motos (milieu de la rue) | chaussée | sûr |
| Trottoir surélevé, pavé ou cimenté | zone piétonne | sûr |
| Bas-côté en sable ou en terre le long de la route | zone piétonne | sûr |
| Bande de goudron au bord de la route, où les gens marchent | **à décider** | question 1 |
| Passage piéton (bandes blanches) | zone piétonne | à confirmer |
| Ruelle en sable sans circulation de voitures | **à décider** | question 2 |
| Caniveau, rigole | obstacle fixe | à confirmer |
| Étal, marchandises, moto garée sur le bas-côté | obstacle fixe / véhicule | sûr |

**Question 1** : sur une route goudronnée sans trottoir, où s'arrête la zone où
l'on marche ? Une largeur fixe depuis le bord (par exemple 1 m) ? Une ligne
peinte, quand il y en a ?

**Question 2** : une ruelle en sable où passent seulement des motos, est-ce de
la chaussée ou une zone piétonne ?

Les réponses seront écrites ici avant d'annoter, et appliquées à **toutes** les
photos : un même cas doit toujours recevoir la même classe.

## 3. Outil d'annotation

**CVAT** (https://app.cvat.ai, gratuit) : polygones, ou pinceau assisté par
SAM pour aller vite. Créer une tâche avec les 6 classes, dans cet ordre et avec
ces couleurs (celles du code) : autre (70,70,70), chaussée (200,40,40), zone
piétonne (40,200,80), personne (255,210,0), véhicule (40,120,255), obstacle
fixe (190,90,255). Export : « Segmentation mask 1.1 ». Un script convertira
l'export au format `photos_cotonou/{entrainement,validation,test}/{images,masques}`
lu par `donnees.Dossier`.

Durée à prévoir : 3 à 5 minutes par photo avec l'aide de SAM, soit une quinzaine
d'heures pour 300 photos. On peut commencer par 100 photos pour un premier
réentraînement, mesurer, puis compléter.

## 4. Entraînement et mesure

- Repartir du modèle v1 (`--reprendre`), entraîner sur les photos de Cotonou
  (avec ou sans mélange de sidewalk-semantic : les deux seront comparés).
- Mesurer sur les photos de test de Cotonou : **v1 sans photos locales** contre
  **v2 avec**. L'écart est le résultat central du chapitre vision.
