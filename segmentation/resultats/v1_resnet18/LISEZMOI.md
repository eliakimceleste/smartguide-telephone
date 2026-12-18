# Modèle v1 : ResNet-18 pré-entraîné + U-Net, sidewalk-semantic

| Jeu | Images | mIoU | Précision pixels | chaussée | zone piétonne | personne | véhicule | obstacle fixe | autre |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| sidewalk-semantic, test (même terrain) | 100 | 0,749 | 0,909 | 0,788 | 0,875 | 0,507 | 0,797 | 0,842 | 0,682 |
| CamVid, test (jamais vu, vue de voiture) | 233 | 0,614 | 0,873 | 0,806 | 0,432 | 0,164 | 0,611 | 0,842 | 0,829 |

- Entraînement : Colab (GPU T4), 50 époques, meilleure validation 0,768 à l'époque 44
  (`historique.json`, `resultats_test.json`). Un premier entraînement de 40 époques
  avait donné 0,735 en test.
- Attention : le fichier de poids reçu (`meilleur.pt`, daté du 17/12 à 17 h 22) semble
  venir de l'entraînement de 40 époques, et les résultats JSON de celui de 50 époques.
  La mesure CamVid ci-dessus est faite avec ce fichier de poids. À vérifier.
- Le changement de terrain fait chuter la zone piétonne et les personnes :
  c'est ce que les photos de Cotonou doivent corriger.
- `exemple_*.png` : photo CamVid | vérité | prédiction du modèle v1.
