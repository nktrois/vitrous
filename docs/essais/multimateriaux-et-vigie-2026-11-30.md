# Essai du 30 novembre 2026 : multimatériaux, confirmation du propriétaire et vigie locale

Machine : Creator 5 Pro (firmware 2.0.0), quatre têtes, plateau PEI texturé. Vitrous sous Docker sur un NAS domestique ; tranchage et vision sur un PC Windows avec LM Studio. Aucun service en ligne dans la chaîne.

Ce compte rendu suit l'ordre de la soirée, échecs compris. Les défauts trouvés ont été corrigés le soir même ; chaque correction est citée avec le comportement observé qui l'a motivée.

## 1. Jeton PLA + PETG tranché et lancé par Qwen

Modèle : `qwen/qwen3-coder-30b` dans LM Studio, avec deux entrées MCP : `vitrous-nas` (état et impression, par SSH) et `vitrous-preparation` (compagnon de tranchage sur le PC).

Pièce : disque de 44 mm en PLA blanc traversé par un V en PETG bleu. Le V est plus large au milieu de l'épaisseur qu'en surface (queue d'aronde) : le PLA et le PETG ne se soudent presque pas, la pièce doit tenir mécaniquement.

Déroulé observé :

- Qwen a d'abord appelé les outils de tranchage du serveur du NAS, qui n'a pas de trancheur, et a tourné en boucle sur ses refus. Correction : un serveur sans trancheur ne propose plus que `atelier_slicer_catalog`, qui indique de trancher avec le compagnon.
- Il a passé au compagnon le nom du fichier dans la bibliothèque (`jeton-pla-petg.3mf`) au lieu du nom renvoyé par `atelier_slicer_stage` (`library-<id>.3mf`). Correction : le refus nomme le bon champ et liste les derniers fichiers reçus.
- Le mélange PLA + PETG était refusé par conception. Une recette d'essai a été ajoutée : plateau commun à 65 °C, pas de chauffe de chambre.
- Une fois guidé, il a tranché (environ 18 min, 5,8 g, plateau 65 °C), publié, puis demandé l'impression. Il a publié avant d'avoir montré les chiffres demandés et a pris le profil PETG « transparent » au lieu de « Pro » (mêmes températures).
- La demande est restée en attente (`awaiting_owner_confirmation`) jusqu'à la confirmation du propriétaire dans Vitrous. C'est le premier lancement réel par ce parcours.

Impression : à la couche 2, pause du firmware (code E0163) sur un bouchage de la tête 1 ; le propriétaire a débouché, l'impression a repris seule. Terminée à 18 h 09, 18 couches. Le V est en place.

## 2. Figurine fantôme en quatre matières : premier essai, échoué

Pièce : boule de 40 mm environ sur un socle. Corps en PLA blanc, yeux et bouche en ASA noir, langue en PETG rouge, socle en TPU 95A gris. Les inserts s'enfoncent de 4 mm et s'élargissent sous la surface pour rester prisonniers. Recette d'essai PLA + PETG + ASA + TPU : plateau commun à 65 °C, chauffe de chambre forcée à 0 (le PLA ne la supporte pas ; l'ASA ne sert qu'à des inserts loin du plateau).

- Sans indication du nom interne, Qwen a trouvé le fichier, lu les emplacements réels et associé chaque partie à la bonne matière (PLA en 1, ASA en 2, TPU en 3, PETG en 4).
- Il a choisi « sans supports » sans demander, alors que la consigne le lui demandait, puis a publié et demandé l'impression. Le propriétaire a refusé de lancer ; Qwen a retranché en supports arborescents et, cette fois, a attendu l'accord avant de publier.
- Le premier fichier sans supports a été lancé par erreur puis annulé sur l'écran de l'imprimante avant le dépôt de la première couche. Corrections : la fenêtre de lancement affiche « Qualité · Supports » (en orange quand il n'y a pas de supports), un bouton « Refuser la demande » retire une demande sans rien envoyer, et un travail annulé s'affiche « Annulée ».
- `atelier_print` exige `plate_clear: true` dans son schéma : ce n'est pas une vérification du modèle, la vérification réelle reste la confirmation du propriétaire.

Impression lancée vers 19 h 20. Les quatre têtes se sont relayées sur plus de cent couches. La tour de purge s'est ensuite décollée et couchée ; des fils de PETG ont traîné sur le plateau. Le propriétaire a annulé à 20 h 35, couche 109 sur 193.

## 3. La vigie n'a rien vu : causes et corrections

Pendant ces impressions, le worker de vision du PC analysait une image toutes les cinq minutes environ avec `huihui-qwen3-vl-4b`.

- 17 analyses, toutes « incertaines », aucune fausse alerte. La caméra de la Creator 5 Pro est basse, en lumière bleue, en 640 × 480, et la tête cache souvent la pièce.
- De 18 h 08 à 19 h 28, LM Studio avait déchargé le modèle de vision en chargeant un autre modèle ; le worker restait connecté, aucune analyse n'était demandée, et aucune alerte n'est partie. Correction : un worker connecté dont le modèle choisi n'est pas chargé est signalé comme une panne de surveillance. Validé le soir même : notification « Surveillance visuelle indisponible : vérifier le modèle de vision » reçue à 21 h 06.
- Sur la photo de la tour couchée, `mistral-small-3.2-24b` a répondu « incertain » avec la consigne d'origine, puis « la tour est debout » avec une consigne plus directive. Il ne voyait pas la scène.
- `qwen/qwen3.8-27b`, qui raisonne avant de répondre, a décrit correctement la tour couchée et sa base. Avec une consigne qui liste des signes concrets (objet renversé, tour décollée, fils qui traînent, nid de filament), il a répondu `check` sur la tour couchée et `ok` sur une image normale. Il lui faut de la place pour raisonner (2 000 jetons au lieu de 180) et environ 2 min 30 par analyse.

Corrections : consigne concrète, préférant une fausse alerte au silence ; salve de quatre images à 2,5 s d'intervalle, parce que la tête masque la pièce sur une image isolée ; correction facultative de la dominante de couleur sur le PC (effet faible sur cette caméra).

## 4. Tour de purge

La tour faisait 30 mm, dans l'angle avant gauche, entre la caméra et la pièce. Elle fait maintenant 40 mm avec une bordure de 10 mm, à l'avant droit, hors de la ligne de vue de la caméra sur la pièce.

## 5. Deuxième essai de la figurine

Après l'échec, le fichier a été retranché avec la tour renforcée par le même compagnon et les mêmes outils MCP, sans repasser par une conversation avec Qwen : mêmes associations que celles qu'il avait choisies. Lancé après confirmation du propriétaire dans Vitrous, vigie active avec `qwen/qwen3.8-27b`.

Impression terminée à 23 h 03 : 193 couches sur 193, aucune erreur machine, tour de purge debout jusqu’à la fin. Vigie : 14 analyses avec la consigne finale, toutes `ok`, aucune alerte ; il n’y avait pas d’incident à repérer, cette série ne mesure donc que l’absence de fausse alerte. État physique, d’après les photos du propriétaire : yeux et bouche en ASA nets et en place, langue en PETG en place, socle en TPU propre, supports arborescents à retirer sous les bras ; quelques fils fins autour de la langue. Fin signalée sur le téléphone par la notification ntfy « Impression terminée ».

## Limites

Un seul essai par recette : les recettes multimatériaux restent marquées `trial`. Aucune mesure de résistance des inserts. La vigie a été évaluée sur quelques images, pas sur une série d'incidents.
