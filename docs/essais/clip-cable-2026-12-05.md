# Clip de câble — essai du 5 décembre 2026

Parcours CAO, préparation, demande propriétaire et départ programmé d’un lot de clips de câble. La machine a déclaré le lot terminé ; l’allumage et les durées ont aussi révélé des points à corriger. Aucune confirmation d’interface n’a été effectuée par l’agent.

## Géométrie et préparation

Un fichier OpenSCAD paramétrique produit deux variantes, `pied` et `double`, chacune avec deux logements. Les diamètres nominaux sont 5 mm pour le câble et 30 mm pour le tube, avec 0,3 mm de serrage diamétral sur le câble. Ces cotes ne proviennent pas de mesures des objets.

| Contrôle | Résultat |
| --- | --- |
| Deux STL | Exportés et fermés : aucune arête ouverte, non-manifold ou erreur d’orientation |
| Solides connexes | Un par variante |
| Plateau | 4 `pied` + 2 `double`, six composants au sol |
| Encombrement | 80,40 × 93,66 × 8 mm |
| Profil | Creator 5 Pro, quatre buses 0,4 mm ; ASA noir ; standard 0,20 mm ; tree |
| Affectation | Outil indexé 1 vers emplacement 2, repris du chargement réel |
| Estimation trancheur | 41 min 09, 6,97 g ; masse non pesée |
| Trajectoires | 22 703 extrusions XY, toutes dans le plateau |
| Supports effectifs | Aucune extrusion de support ; option tree activée |
| Conservation | Sources, STL, assemblage, recette, contrôles et fabrication archivés sur l’instance de test |
| Lancement | Après confirmation propriétaire dans Vitrous, un seul envoi |
| Fin | Déclarée par la machine ; propriétaire ayant retiré le lot et préparé le plateau |

Les dimensions imprimées, l’effort de clipsage et la tenue restent à mesurer. La fin machine ne prouve pas l’ajustement des cotes nominales.

## Défauts trouvés dans Vitrous

- Le rapport `supports_generated` copiait le drapeau du trancheur. Il compte maintenant les extrusions positives étiquetées support ou interface, conserve le drapeau à part et refuse un support réellement extrudé s’il n’était pas demandé. Un commentaire ou une rétraction ne suffit pas.
- La bibliothèque ne retrouvait pas masse et profil dans le JSON de plaque. Elle lit aussi les métadonnées XML et les paramètres du projet, en conservant les indices des outils. Le cache partiel est enrichi sans changer fichiers ou annotations.
- Un moteur portable présent ne garantit pas la présence des profils sources. L’installation du compagnon a réussi avec les 33 sources officielles épinglées et 12 profils résolus, dans un espace séparé.
- Le temps du trancheur ne couvrait pas les préparations. Le lot a pris environ vingt minutes jusqu’aux premières couches, puis la machine rapporte 29 min 41 d’impression. Une fin souhaitée calculée avec le seul trajet n’était donc pas une échéance fiable.
- L’allumage automatique du premier lot n’a pas abouti. La lumière a été allumée physiquement ; l’extinction environ une minute après la fin est, elle, réellement observée et confirmée par le propriétaire.

Le parcours corrigé allume et relit la lumière avant le transfert d’un départ approuvé ; il a été essayé sur une seconde pièce fournie. Le propriétaire confirme l’allumage, le départ programmé, la fin de cette seconde pièce et l’extinction automatique. Voir le [rapport détaillé](scheduled-prints-2026-12-05.md).

## Vérification et périmètre

318 scénarios Windows/Linux passent, sans échec attendu, avec contrôles JS, UI, bibliothèque, widget et MCP, et 1 100 textes traduits. Les sources CAO et les reçus opérationnels restent hors du dépôt applicatif. Ce compte rendu ne dépend ni d’un nom de projet d’origine ni de l’usage de la pièce.

La finition visuelle des choix d’horaire est vérifiée sur ordinateur et à 390 px, mais n’a pas été déployée pendant la seconde impression. Les autres cas physiques de programmation et d’éclairage indiqués comme restants dans le rapport ne sont pas annoncés réussis par les seuls tests simulés.
