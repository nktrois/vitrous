# Impressions programmées et éclairage — essais du 5 décembre 2026

Vérification de la branche `dev` issue de `167fbd9`, sur une instance isolée et une vraie Creator 5 Pro. Le propriétaire réalise les confirmations dans Vitrous. Les tests automatiques emploient une imprimante simulée ; ils ne commandent pas la machine réelle.

## État des vérifications

| Contrôle | Résultat |
| --- | --- |
| Suite Python sous Windows et Linux | 318 scénarios passent, sans échec attendu |
| JavaScript, UI, bibliothèque, widget et découverte MCP | Contrôles réussis |
| Traductions | 1 100 textes présents |
| Programmation d’une fin souhaitée | Départ unique confirmé ; temps de préparation initialement absent du calcul |
| Annulation d’une programmation | Annulation propriétaire enregistrée ; écran d’origine non observé |
| Extinction après fin | Commande automatique environ 61 secondes après la fin, confirmée par le propriétaire |
| Nouveau parcours d’allumage avant transfert | Allumage relu avant le deuxième fichier, confirmé par le propriétaire |
| Départ à heure fixe | Deuxième départ unique confirmé environ six secondes après l’heure prévue |
| Fin de la deuxième pièce | Fin déclarée et retrait confirmé ; extinction automatique environ 61 secondes après |
| Qualité de la deuxième pièce | Retour propriétaire favorable ; aucune mesure dimensionnelle ou mécanique |
| Redémarrage avant départ, occupation à l’heure, retard de plus de quinze minutes | Simulations réussies ; essais physiques à faire |
| Nouveau départ avant extinction, délai zéro, options d’éclairage désactivées | Simulations réussies ; essais physiques à faire |
| Interface finale | Formulaire rendu sur ordinateur et à 390 px ; relecture visuelle anglaise de l’instance à faire |

## Premier lot : temps réel et extinction

Une programmation de fin souhaitée a été enregistrée puis annulée par le propriétaire. Il a ensuite visé 18 h 01 ; l’estimation du trancheur de 41 min 09 donnait un départ à 17 h 19 min 51. La machine a confirmé le fichier à 17 h 19 min 55, avec un seul envoi.

Le chauffage et les préparations ont occupé environ vingt minutes avant les premières couches. La machine a déclaré la fin vers 18 h 09 min 51, soit environ cinquante minutes après l’acceptation, et rapporte 29 min 41 de temps d’impression. Le trajet du trancheur et le temps total n’étaient donc pas interchangeables.

L’extinction automatique est enregistrée vers 18 h 10 min 52, environ 61 secondes après la fin. Le propriétaire confirme l’extinction, le retrait et le plateau propre. La qualité dimensionnelle et le clipsage de ce lot ne sont pas mesurés.

## Allumage manqué puis nouveau parcours

Sur le premier lot, l’allumage automatique pendant la préparation n’a pas abouti. Une tentative manuelle par l’outil a eu une réponse générique non confirmée et n’a pas été répétée. Le propriétaire a ensuite allumé la lumière avec le bouton de la machine ; le retour LAN a bien indiqué `open`.

Deux défauts ont été reproduits séparément dans les tests : une lecture fraîche échouant avant toute commande d’allumage, et un état de lumière temporairement inconnu. Ils peuvent perdre l’intention d’allumer, sans prouver la cause exacte de l’incident réel. La récupération de lecture reste bornée et ne répète pas une commande dont l’envoi est incertain.

Pour un départ approuvé dans Vitrous, l’allumage est maintenant tenté au repos avant le transfert. Le résultat est relu. Machine et matières sont ensuite revérifiées, avant de réserver l’envoi ; un changement empêche tout fichier de partir. Un éclairage non confirmé est journalisé et signalé sans nouvelle tentative automatique. Une reprise du serveur pendant un travail ne le rallume pas.

## Deuxième pièce : départ et lumière

Le propriétaire a programmé la pièce d’essai fournie à 18 h 30 Europe/Paris, en désactivant nivellement et calibration du débit dans l’interface. Les préparations imposées par le firmware restent possibles.

La lumière est relue allumée vers 18 h 30 min 00,95, avant le transfert. Un seul nouveau lancement est associé au fichier et à la file ; l’état machine le confirme vers 18 h 30 min 05,73. Le propriétaire confirme lumière et programmation. Le premier relevé est encore une préparation, couche zéro ; il ne suffit pas à affirmer une extrusion. Le travail est déclaré terminé à 21 h 41 min 40, puis la commande d’extinction automatique est enregistrée à 21 h 42 min 42, environ 61 secondes après. Une lecture fraîche retrouve la machine prête et la lumière éteinte. Le propriétaire confirme physiquement l’allumage initial, la programmation, la fin et l’extinction, puis retire la pièce. Le trajet complet a pris environ 3 h 11 min 35 depuis la confirmation machine ; le firmware rapporte 3 h 03 min 38 de temps écoulé et le trancheur prévoyait 3 h 15 min 23. Ces durées proviennent de compteurs différents et ne suffisent pas à isoler le chauffage.

## Estimation de préparation

Le nouveau calcul sépare trajet du trancheur et délai observé jusqu’aux premières couches. Il compare profil de chauffe, grade, buses et matériel déclaré, options de calibration et températures initiales. Le propriétaire indique avoir prévu environ vingt minutes pour chauffage et préparations. Ce choix est une marge manuelle, pas une durée de calibration mesurée, et le départ de cette seconde pièce était fixé à 18 h 30. Cet essai ne valide donc pas à lui seul la précision d’une fin visée. Une condition plus froide sans référence reste inconnue. Un départ plus chaud peut reprendre une marge haute prudente ; un seul départ ne caractérise pas la machine.

Sans observation comparable, viser une fin demande une marge explicite. Le serveur soustrait impression et marge ; une heure déjà approuvée ne se déplace pas silencieusement. Pendant la préparation non mesurée, l’accueil évite une fausse heure de fin. `atelier_estimate` expose les mêmes valeurs en lecture seule. Voir [le fonctionnement des estimations](../PREPARATION_TIMING.md).

## Interface, données et limites

Les styles de champs de texte incluaient les boutons radio, qui repoussaient leur libellé. Ils sont désormais exclus ; contrôles natifs de taille fixe et texte aligné. L’heure est masquée pour Maintenant. Deux rendus hors connexion utilisent les vrais styles, avec une colonne de boutons et dix pixels avant le texte, sans intervention sur le navigateur du propriétaire.

Cette finition visuelle est encore dans les sources à la clôture de l’essai ; l’instance n’a pas été redémarrée pendant la seconde pièce. La mise à jour fonctionnelle précédente a conservé bibliothèque, travaux, paramètres, CAO et mesures, avec sauvegarde cohérente, limites inchangées et ancienne image gardée. L’installation en service et le dépôt public sont restés inchangés.

Les scénarios de fin sur erreur ne nécessitent aucune panne provoquée sur le matériel. Les cas simulés, les confirmations humaines et les observations réelles restent distincts. Aucune publication ou version finale n’est déduite du seul succès des tests.
