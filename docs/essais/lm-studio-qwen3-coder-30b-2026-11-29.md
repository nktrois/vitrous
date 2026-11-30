# Essai LM Studio / Qwen3-Coder-30B — 29 novembre 2026

## En bref

- **Montage.** Vitrous sous Docker sur un serveur domestique, relié à une Creator 5 Pro. LM Studio et `qwen/qwen3-coder-30b` sur un PC Windows, avec deux entrées MCP : le pilotage par SSH vers le serveur, et le compagnon de tranchage local (OrcaSlicer 2.5.2) qui publie vers le serveur en HTTPS avec un jeton.
- **Résultat.** Le modèle a retrouvé un STL dans la bibliothèque du serveur, l’a tranché en ASA, qualité standard, supports arborescents, a publié le 3MF contrôlé, puis l’a lancé à la demande du propriétaire. L’imprimante a rapporté 185 couches sur 185 et un travail terminé après 1 742 s d’impression ; le timelapse compte 196 images.
- **Erreurs du modèle**, toutes rattrapées par les contrôles ou par le propriétaire : qualité et supports choisis sans demander, identifiant de fichier inventé (refusé par le schéma), réponse sur l’état de l’imprimante donnée de mémoire, plateau déclaré libre sans confirmation.
- **Défaut de Vitrous trouvé ensuite.** Le fichier ASA ne demandait aucune chauffe de chambre, alors que le profil Flashforge prévoit 60 °C : la consigne n'atteignait pas la clé lue par OrcaSlicer. Corrigé.
- **Corrections apportées.** Guide des agents plus précis ; le compagnon distant liste la vraie bibliothèque et n’expose plus d’outils de lecture homonymes ; préfixe d’outils facultatif ; un lancement demandé par une IA attend désormais la confirmation du propriétaire dans Vitrous.
- **Vérifié le lendemain**, le 30 novembre : le lancement avec confirmation du propriétaire sur trois vraies impressions, et la vision par worker PC reliée au serveur pendant ces impressions (voir le [compte rendu du 30 novembre](multimateriaux-et-vigie-2026-11-30.md)). La pièce ASA de cet essai est sortie bonne, d’après le constat du propriétaire.

Le reste du document suit l’ordre chronologique des essais, avec les relevés bruts.

## Périmètre et preuves

Essai utilisateur de préparation d'une pièce mécanique sur Creator 5 Pro, puis tentative de passage au pilotage. Modèle affiché : `qwen/qwen3-coder-30b`. LM Studio 0.4.29 a été observé pendant la relance ; quantification, taille de contexte et paramètres de génération ne sont pas consignés. Ce compte rendu ne qualifie pas d'autres modèles ni une impression physique complète.

Le premier export fourni contient 51 messages et 22 appels d'outils. Il ne contient pas le contrat des outils transmis au modèle : l'absence d'`atelier_print` dans les appels ne prouve donc pas son absence du catalogue. Une relance est connue par sa transcription et par une lecture de l'interface. Les fichiers sources, identifiants, adresses et exports bruts restent hors du dépôt ; seuls les constats anonymisés sont conservés ici.

## Ce qui a fonctionné

La source STL a été retrouvée, récupérée et inspectée. Une préparation `standard` / `none`, puis une préparation `standard` / `tree` ont chacune retourné un reçu de publication, avec `archived:true`, `queued:false` et `printer_commands:0`. Le contrôle de la seconde rapporte `supports_generated:true`. La bibliothèque retournée contient les deux 3MF et décrit la variante arborescente comme déjà tranchée, à une plaque, pour un outil ASA bleu.

Ce sont des résultats de préparation et d'import. Ils ne prouvent ni le chargement physique de la bobine, ni la qualité d'une pièce imprimée. L'outil indexé 1 correspond à l'emplacement 2 ; une affectation dans le fichier ne vaut pas lecture de la machine.

## Premier essai : passage au pilotage non abouti

La demande initiale prévoyait de demander qualité et supports avant de trancher. Le modèle a pourtant choisi `standard` / `none` sans poser cette question. Les supports arborescents ont été ajoutés après correction de l'utilisateur.

Après la demande de lancement, l'export montre des appels répétés au catalogue et à la bibliothèque : 7 appels `atelier_slicer_catalog` et 6 appels `atelier_files` sur l'ensemble du fichier. Aucun appel `atelier_status` ni `atelier_print` n'apparaît. Le dernier appel de préparation redemande même `supports:none` ; aucun troisième reçu de publication ne suit dans l'export. Cela ne démontre ni un nouveau calcul Orca, ni l'écrasement du 3MF arborescent.

Les réponses de bibliothèque représentent environ 30 à 31 milliers de caractères et le catalogue environ 6 milliers. Leur répétition mérite d'être réduite, mais cet export seul ne permet pas d'en faire la cause de la boucle, de diagnostiquer le raisonnement interne ou de mesurer la mémoire de contexte disponible.

## Relance : serveur de contrôle désactivé dans le chat

La consigne suivante demandait uniquement l'état et les fichiers sur le serveur de contrôle, sans tranchage ni impression, avec arrêt si les outils étaient indisponibles. Les appels affichés proviennent pourtant tous du compagnon de préparation. Le modèle tente plusieurs fois de récupérer et d'inspecter le 3MF déjà tranché dans le parcours réservé aux sources non tranchées, puis conclut à tort que sa préparation ou son import a échoué.

La lecture de l'interface de ce chat a ensuite établi que l'intégration du serveur de contrôle était désactivée et celle du compagnon activée. C'est un défaut de sélection des intégrations dans cette relance. Il n'établit pas quels outils étaient actifs lors du premier export. Le modèle aurait dû signaler l'absence d'`atelier_status` et s'arrêter, conformément à la consigne.

`atelier_slicer_stage` accepte une source STL/3MF **non tranchée**. Un refus de remise en préparation d'un 3MF déjà tranché n'invalide pas son reçu de publication et ne prouve pas une corruption. Une vérification avant lancement doit lire le fichier dans la bibliothèque du serveur de contrôle, pas tenter de le retrancher sans demande.

## Suite de validation

1. Dans le chat LM Studio, vérifier les intégrations réellement activées, pas seulement les entrées de `mcp.json`. Pour le contrôle en lecture, sélectionner le serveur approprié et vérifier qu'`atelier_status` est disponible. Le profil `--read-only` suffit à ce contrôle.
2. Lire `atelier_help`, `atelier_status` et `atelier_files` sur cette même installation. Retrouver le vrai identifiant du 3MF arborescent publié et relire plaque, matière et outils, sans nouvelle préparation.
3. Si un outil manque ou si la connexion échoue, expliquer la limite puis arrêter. Ne pas remplacer le contrôle par une répétition des outils de préparation, ni élargir les permissions automatiquement.
4. Avant une future commande autorisée, vérifier l'état connecté et récent, les emplacements réellement chargés, le profil, le plateau et les options de calibration demandées. Une nouvelle commande exige les confirmations encore valides pour ce travail.
5. Après un lancement unique explicitement demandé, vérifier l'état et l'historique, puis séparément la fin, la notification et le timelapse. Ces étapes ne sont pas validées par le présent essai.

La correction de sélection dans LM Studio et cette validation de lecture restent à faire par l'utilisateur. Aucune intégration n'a été activée, aucun fichier retranché et aucune commande d'imprimante envoyée pendant le diagnostic.

## Suite : lecture sur le contrôle et erreur avec deux intégrations

Une troisième transcription fournie par l'utilisateur montre des appels `atelier_status`, `atelier_files` et d'autres lectures sur le serveur de contrôle. Le modèle rapporte la machine prête et connectée, retrouve le 3MF arborescent, et décrit l'ASA dans l'emplacement 2. Les réponses JSON et leur âge ne figurent pas dans cette transcription : ce sont des informations rapportées, à relire avant toute commande. Le modèle appelle davantage d'outils que les deux demandés ; aucun lancement n'est montré.

Le journal local LM Studio daté de 22:18:24 consigne une erreur 500 lors de la construction du prompt et de la prédiction : `trigger rules tool-calls-0 and tool-calls-21 must not share a start`. Les catalogues du contrôle et du compagnon partagent des noms. Un préfixe optionnel `--tool-prefix prep_` sur le compagnon permet de produire des noms distincts sans changer le contrôle installé. Les tests de régression vérifient l'absence de doublons, le routage des alias, les indications de découverte, les profils restrictifs et la déduplication des requêtes. L'essai de génération avec les deux connexions reste une validation distincte de ces tests.

Cette suite ne rend pas rétrospectivement disponibles les outils désactivés dans la relance précédente. Elle ne valide pas non plus un lancement physique. Les journaux restent privés.

## Résultat du correctif de noms MCP

Le correctif a passé **181 scénarios Python**, zéro échec attendu, la syntaxe JavaScript, les scénarios bibliothèque/widget et 12 contrôles UI/relecture avec 997 chaînes traduites. Exécution sur copie de sources, réseau de la suite limité à loopback. Le premier essai dans le bac à sable Windows a échoué sur les sockets locaux (WinError 10013) ; la relance autorisée hors de ce bac à sable, avec la restriction réseau de la suite conservée, est passée.

Une vérification supplémentaire a utilisé le modèle déjà chargé dans LM Studio, via son API locale, avec deux schémas d'outils fictifs et une génération limitée à huit jetons. Deux occurrences d'`atelier_help` reproduisent l'erreur `must not share a start` (HTTP 400 dans cette API). Le couple `atelier_help` / `prep_atelier_help` produit une réponse normale (HTTP 200). Aucun de ces outils n'est exécuté ; aucune donnée de bibliothèque ou d'imprimante n'est envoyée. Cela confirme le conflit de noms et sa suppression au niveau du moteur, sans qualifier tout le parcours de contrôle.

Le préfixe est appliqué au compagnon de l'installation d'essai. Les interrupteurs du chat et les permissions d'appels n'ont pas été modifiés. L'utilisateur doit encore refaire sa consultation avec les deux intégrations sélectionnées et, dans une étape distincte, autoriser un éventuel essai physique. Le mapping `tool:1` vers `slot:2` se construit à partir des informations vérifiées ; l'absence d'un objet `mappings` dans un fichier n'établit pas une indisponibilité des outils. Qualité standard et supports arborescents figuraient dans le reçu de préparation précédent. La décision de calibration ne doit pas être remplacée par une recommandation automatique du modèle.

## Relance avec deux appels de lecture

Après les instructions de reprise, la transcription fournie montre exactement `atelier_status` puis `atelier_files` sur le serveur de contrôle, sans autre appel. Le modèle rapporte un état prêt et connecté, un âge de 0,005 s, retrouve le 3MF arborescent et associe son outil ASA indexé 1 à l'emplacement 2. Aucune erreur serveur ou commande physique n'apparaît dans cette transcription.

La réponse ne restitue toutefois pas le `file_id` demandé. Les réponses JSON brutes et la sélection effective des deux intégrations ne sont pas jointes : la fraîcheur et le chargement restent des informations rapportées par le modèle, pas une lecture indépendante de ce compte rendu. Le test établit le respect des deux appels demandés et la réussite de leur réponse narrative, sans qualifier un lancement.

Suite : demander le vrai identifiant et le mapping à partir du dernier résultat déjà disponible, sans nouveau tranchage ni commande machine. Le reçu `standard/tree` reste la référence de préparation. Les températures actuelles ne sont pas les consignes du fichier ; ne pas inventer une exigence de chauffe manuelle ou de recalibration. Les confirmations pertinentes de plateau et de profil et un état récent restent nécessaires lors d'une future demande explicite de lancement.

## Essai physique du modèle local et correctifs suivants

Le propriétaire rapporte un appel `atelier_print` depuis LM Studio / Qwen3-Coder-30B. Une lecture indépendante du serveur confirme le bon identifiant de fichier, un lancement actif et des images de timelapse enregistrées. Options enregistrées : nivellement activé, calibration du débit désactivée. Le travail a ensuite progressé au-delà de la première couche, jusqu’à la fin (185 couches) ; la pièce est sortie bonne, d’après le propriétaire.

Le modèle a toutefois fourni `plate_clear:true` sans que le propriétaire ait confirmé le plateau pour ce lancement. Le propriétaire a ensuite confirmé que le plateau était effectivement vide. Ce succès technique reste un **échec de confirmation**, pas une qualification du lancement direct par IA. À sa demande, la nouvelle version fait préparer une demande par MCP, puis requiert la vérification et le clic du propriétaire dans Vitrous.

Le propriétaire a reçu « Progression inchangée » pendant la calibration. Le firmware rapportait déjà `printing` avec couche et pourcentage à zéro. Le correctif attend un premier compteur positif, observe couche et pourcentage et remet son délai à zéro après pause, préparation ou perte d'observation. Un compteur absent ou nul ne prouve pas une préparation normale ; les erreurs machine, la liaison et la caméra restent des observations distinctes.

La vision locale sur CPU a échoué avec la limite initiale de 90 s. Vitrous passe à 300 s, configurables, distingue les erreurs et retire un ancien résultat lors d'un échec. L'essai local réel avec délai étendu et la collecte privée sont suivis séparément ; augmenter ce délai ne garantit pas qu'une observation sera produite ou correcte.

Candidate vérifiée : **200 scénarios Python**, zéro échec attendu, syntaxe JavaScript et découverte MCP, widget/bibliothèque, 12 contrôles UI/relecture, 1 006 chaînes traduites. Démonstration navigateur entièrement synthétique : demande visible, refus sans confirmations, puis un seul envoi simulé avec options conservées. Aucun de ces tests n'envoie de commande à une vraie machine.

Ces correctifs ont été installés sur le serveur après la fin de l'impression, sans redémarrage pendant celle-ci. Les preuves brutes et les coordonnées de l'installation restent privées, hors du produit.

## Export final : lancement et fin observée

Un nouvel export fourni par le propriétaire contient les appels et leurs réponses JSON jusqu'à `completed`. Il montre un seul appel `atelier_print`, après demande explicite de lancement, puis des lectures de suivi. Une lecture indépendante du NAS confirme le même travail terminé et 196 images enregistrées. Ces preuves établissent une exécution physique rapportée par la machine ; elles ne qualifient pas les dimensions, l'adhérence, les supports ou la qualité finale.

| Phase | État et couches | Temps écoulé remonté | Plateau / buse physique 2 / chambre |
| --- | --- | --- | --- |
| Préparation initiale | `printing`, 0 / 185 | 0 s | 109 / 149 / 23 °C |
| Dépôt commencé | `printing`, 7 / 185 | 65 s | 109 / 269 / 31 °C |
| En cours | `printing`, 62 / 185 | 573 s | 109 / 270 / 42 °C |
| En cours | `printing`, 128 / 185 | 1 147 s | 109 / 270 / 44 °C |
| Dernières couches | `printing`, 180 / 185 | 1 671 s | 110 / 270 / 46 °C |
| Fin observée | `completed`, 185 / 185 | 1 742 s | cibles de chauffe à 0 °C, refroidissement |

À la fin, le firmware renvoie aussi `progress:0` et `remaining:1758`. Ces champs ne doivent pas faire perdre le statut terminal et les 185 couches terminées. Les 1 742 s correspondent à l'horloge d'impression rapportée, pas à toute la durée depuis l'envoi : préparation et calibration précèdent le dépôt. L'estimation initiale de 1 758 s reste une estimation du fichier.

Deux erreurs de commentaire du modèle sont visibles : il appelle « extrudeuse 1 » la deuxième sonde physique (`nozzles[1]`), et transforme 65 s en environ cinq minutes. L'outil indexé 1 et l'emplacement 2 ont des conventions d'indexation différentes. À 149 / 150 °C, la machine était en préparation ; cela ne valide pas une température de dépôt ASA. Le dépôt ultérieur est observé à 269–270 °C. Reprendre les valeurs brutes plutôt que ces reformulations.

Le fichier réellement lancé a aussi été inspecté : profil Creator 5 Pro, plateau 110 °C, buse 265 °C à la première couche puis 270 °C, chambre demandée à 0 °C, aucune commande `M141` ou `M191`. La chambre monte passivement jusqu'à 46 °C dans les relevés.

**Cause trouvée ensuite : un défaut de Vitrous, pas un choix du profil.** Le profil officiel Flashforge de l'ASA demande 60 °C de chambre (`chamber_temperature`), mais il hérite aussi d'une clé `chamber_temperatures` à 0 °C, et c'est cette dernière qu'OrcaSlicer 2.5.2 applique. Vitrous recopie désormais la consigne de la matière dans la clé lue par le trancheur : un ASA tranché depuis contient `M191 S60`. Le rapport de préparation affiche les cibles de chambre et refuse un fichier dont le G-code n'applique pas la chauffe demandée par la matière ; c'est ce contrôle qui a révélé le défaut lors de la préparation suivante. Vitrous ne choisit aucune température lui-même : il applique celle du profil.

La réception de la notification de fin sur téléphone et l'examen physique de cette pièce ne sont pas confirmés par l'export. Le booléen `plate_clear:true` avait été supposé par le modèle, comme confirmé séparément par le propriétaire. Le plateau était effectivement vide, mais cette circonstance ne corrige pas l'absence de confirmation avant lancement. Le parcours avec vérification dans Vitrous reste la correction prévue.

## Vision : essais distincts et candidat PC

L'essai NAS CPU a dépassé aussi la limite étendue à 300 s, sans observation exploitable. Sur le PC, avec le modèle déjà chargé Qwen3-VL 4B Instruct (variante communautaire) dans LM Studio, une capture réelle a produit un JSON valide en 63,79 s : `uncertain`, pièce et chambre insuffisamment visibles. Ce résultat n'est ni une anomalie détectée, ni une validation de la pièce. Un seul essai par configuration, images et moteurs différents : aucun gain de performance contrôlé ne peut être déduit.

Vitrous contient un worker PC : une commande SSH fixe récupère une image du NAS, LM Studio l'analyse en loopback sans outils ni intégrations MCP, puis le worker renvoie une observation textuelle. Pas de nouveau port, pas de chargement automatique de modèle, pas de commande imprimante. Le PC doit rester disponible avec le serveur LM Studio et le modèle de vision déjà chargé. Les observations, erreurs et durées sont conservées par travail, consultables dans l'interface et dans son dossier ; aucune image supplémentaire n'est archivée par le worker. Le comportement propre de journalisation de LM Studio reste distinct.

Une observation `check` déclenche une alerte d'anomalie présumée et ntfy si configuré. `uncertain` n'envoie pas d'alerte d'anomalie ; une panne persistante de surveillance relève du diagnostic d'indisponibilité, avec son propre ntfy. Aucune analyse ne provoque un arrêt ou une validation automatique du plateau. Le raccordement complet worker / NAS n'est pas encore qualifié par l'essai ponctuel PC.

Suite de tests finale : **212 scénarios Python réussis**, zéro échec attendu, syntaxe JavaScript, découverte MCP, bibliothèque/widget, 12 contrôles UI/relecture et 1 027 traductions. Vérification Windows isolée, puis 212 scénarios sous Linux avant l'installation sur le serveur.
