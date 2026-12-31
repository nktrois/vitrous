# Préparer une impression avec une IA

[English](en/PREPARATION.md) · Français

Les réglages de qualité et de supports appartiennent au **tranchage**. Les changer nécessite de repartir du STL ou du 3MF non tranché. Le lancement d’un fichier existant ne modifie pas ses trajets.

Le compagnon Vitrous ajoute cinq outils au même serveur MCP. Il utilise **OrcaSlicer 2.5.2 installé séparément**, ne fournit aucun binaire ni profil constructeur dans le dépôt et ne démarre jamais l’imprimante. Pour le moment, il prépare seulement des modèles pour une **Creator 5 Pro avec quatre buses de 0,4 mm et plateau PEI texturé**. La surveillance d’autres modèles ne rend pas leurs profils de tranchage disponibles.

## Installation sur le PC Windows

Installer la version portable officielle [OrcaSlicer 2.5.2](https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/v2.5.2), puis, depuis Vitrous :

```powershell
py -3 -B tools/configure_slicer.py --executable C:/Applications/OrcaSlicer/orca-slicer.exe --download-profiles
```

L’opérateur remplace le chemin. Le script contrôle les empreintes de l’exécutable et de sa bibliothèque, puis télécharge uniquement 33 fichiers de profils à version et empreinte fixes depuis le dépôt officiel. Les profils hérités sont résolus localement. Pour travailler sans téléchargement, fournir `--profile-root C:/Applications/OrcaSlicer/resources/profiles` à la place de `--download-profiles`.

La configuration, les profils, les modèles entrants et les préparations vont dans le dossier privé `preparation` des données Vitrous, hors du code. Un autre dossier peut être choisi avec `--data`, puis indiqué au client MCP par `VITROUS_PREPARATION_DATA`. Ne pas commiter ce dossier. L’exécutable n’est jamais choisi par le modèle et les appels n’utilisent pas de shell.

Le serveur MCP déjà configuré expose alors les cinq outils. Relancer sa connexion dans le client. Lire `atelier_slicer_catalog` : `configured:true` indique que le compagnon est installé ; les empreintes sont vérifiées à nouveau lors de la préparation.

## Application sur un NAS, trancheur sur le PC

L’application et ses données peuvent rester dans Docker sur le serveur. Le compagnon tourne sur le PC, où OrcaSlicer est installé. Utiliser une deuxième entrée MCP avec les arguments `--stdio --preparation-only` : elle n’expose aucune commande de l’imprimante. Le MCP de pilotage existant reste accessible par SSH.

À la configuration du compagnon, ajouter `--server-url https://printer.example.test` et `--token-file C:/configuration/vitrous-token.txt`, en remplaçant ces exemples. Le fichier contient le jeton Vitrous saisi par l’opérateur ; ne jamais le transmettre au modèle. Sous Windows PowerShell, l’écrire en ASCII (`Out-File -Encoding ascii`) : l’UTF-16 par défaut est refusé. Cette entrée ne garde alors que `atelier_help` et les cinq outils de tranchage : l’état, les bobines et les `file_id` se lisent avec l’entrée de pilotage, sans doublon de noms entre les deux serveurs. Seul un serveur HTTPS ou un tunnel sur loopback est accepté. Les redirections et les proxys d’environnement sont refusés. Aucun accès public du NAS n’est nécessaire.

Exemple de deuxième entrée pour LM Studio, Claude Desktop, Antigravity ou Gemini CLI : [preparation-local.json](../app/agents/examples/preparation-local.json). Sa variable de dossier doit correspondre à `--data`. L’exemple commence en lecture seule ; retirer `--read-only` après vérification du catalogue pour autoriser récupération, préparation et import. Le profil `--preparation-only` ne fournit toujours aucune commande imprimante.

Le conteneur Vitrous n’embarque pas de trancheur. Une installation Linux peut utiliser un OrcaSlicer externe et `--engine-sha256` fourni et vérifié par l’opérateur ; la construction, les dépendances et l’exécution de ce moteur Linux restent à valider. Le déploiement Docker de l’application n’a pas besoin de ce moteur quand le PC assure le tranchage.

## Choix indépendants

| Paramètre | Valeurs | Effet |
| --- | --- | --- |
| `quality` | `standard` | Couche de 0,20 mm, 3 parois, 15 % de remplissage |
| `quality` | `fine` | Couche de 0,12 mm, surfaces extérieures plus lentes |
| `quality` | `strong` | Couche de 0,20 mm, 5 parois, 40 % de remplissage |
| `supports` | `none` | Aucun support généré |
| `supports` | `normal` | Supports automatiques classiques |
| `supports` | `tree` | Supports automatiques arborescents |
| `support_on_build_plate_only` | `true` / `false` | Limiter ou non l’origine des supports au plateau |

Ces choix sont des recettes de départ, pas une garantie de qualité ou de résistance mécanique. Les supports automatiques ne sont ajoutés que si la géométrie le demande ; le résultat distingue `supports` demandé et `supports_generated` observé dans le fichier. Les supports utilisent la matière de la pièce ; aucune recette de supports solubles n’est qualifiée.

## Plusieurs couleurs ou matières

- **Un fichier, plusieurs parties.** Un STL est une seule partie. Pour plusieurs couleurs, utiliser un 3MF dont la construction contient **un seul objet fait de composants**, un composant par partie. `atelier_slicer_inspect` les liste en `part-001`, `part-002`… et chaque partie reçoit son emplacement, son profil et sa couleur.
- **Les parties qui commencent au-dessus du plateau** (logo ou incrustation sur le dessus) sont acceptées : leur outil reçoit seulement la température normale, jamais celle de première couche.
- **Mélanger des matières demande une recette.** Deux couleurs d’une même matière fonctionnent toujours. Mélanger des familles n’est accepté que si le catalogue contient une recette pour ce couple, qui fixe une température de plateau commune. Trois recettes existent, toutes avec un plateau commun à 65 °C, sans chauffe de chambre et couvercle ouvert pour le PLA : **PLA + PETG**, **PLA + PETG + TPU 95A**, et **PLA + PETG + ASA + TPU 95A**, où l’ASA ne sert qu’à de petits inserts pris dans le PLA, loin du plateau, imprimés sans la chambre chaude que réclame son profil. Le PLA et le PETG ne se soudent presque pas : chaque pièce doit tenir mécaniquement (incrustation en queue d’aronde, pièce prisonnière). L’ASA dégage du styrène : aérer la pièce. Les recettes restent marquées `trial` tant qu’une impression réelle ne les a pas validées. Les autres mélanges restent refusés.
- **Les emplacements choisis au tranchage sont prévus, pas détectés.** Au lancement, chaque outil est de nouveau associé à un emplacement réellement chargé avec la bonne matière.

## Température de chambre

Les profils qui demandent une chauffe de chambre (60 °C pour l’ASA et l’ABS Flashforge) l’obtiennent dans le G-code : Vitrous recopie la consigne de la matière dans la clé lue par OrcaSlicer 2.5.2, et le contrôle refuse un fichier dont le G-code n’applique pas la chauffe demandée. Sur une vraie Creator 5 Pro, la chambre est passée de 28 à 60 °C en 14 minutes environ, plateau à 110 °C, et le dépôt a commencé à 58–59 °C.

## Parcours des outils

1. `atelier_slicer_catalog` : grades disponibles, couches et supports.
2. `atelier_slicer_stage` avec un vrai `file_id` : récupérer un modèle non tranché de la bibliothèque. Ou déposer soi-même un modèle sous `incoming`, puis utiliser `atelier_slicer_inspect` avec son nom relatif.
3. Lire les identifiants des parties. Associer chaque partie une fois à un emplacement, un grade et une couleur confirmés. Une couleur inconnue ne s’invente pas.
4. `atelier_slicer_prepare` : choisir explicitement qualité et supports, attribuer les parties et confirmer les matières. Le résultat annonce durée et masse estimées, choix effectifs et contrôles.
5. `atelier_slicer_publish` : archiver source, recette et validation côté serveur, puis obtenir le vrai `file_id` prêt à imprimer. Ne démarre ni la machine ni la file.
6. Le lancement reste séparé : `atelier_print` crée une demande, et le propriétaire confirme plateau, profil et associations de filaments dans Vitrous. Lire ensuite l’état réel.

Exemple de préparation, après inspection et confirmation des matières :

```json
{
  "request_id": "piece-fine-supports-01",
  "model": "modele.stl",
  "quality": "fine",
  "supports": "tree",
  "support_on_build_plate_only": false,
  "materials_confirmed": true,
  "assignments": [
    {"part_id": "part-001", "slot": 1, "profile": "pla", "color": "#3366CC"}
  ]
}
```

`request_id` et `run_id` n’acceptent que minuscules, chiffres, `-` et `_`. Les refus nomment le contrôle ou l’argument en cause, pour que le modèle puisse se corriger.

Les sources sont limitées à 32 Mio, 250 000 triangles par partie et un million au total, 64 parties et 250 mm par axe. Un plateau tranché peut peser jusqu’à 256 Mio, avec 512 Mio de G-code une fois décompressé ; il est vérifié en lecture continue. Sur un petit serveur, l’import d’un grand plateau peut prendre plusieurs minutes. La relecture 3D reste limitée à 128 Mio de G-code. Seuls les STL fermés et les 3MF assemblés en millimètres sont acceptés. Les réglages et G-code du projet source ne sont pas exécutés. Une même demande terminée est réutilisée seulement si modèle, arguments, profils et empreintes de moteur correspondent ; une demande interrompue doit être examinée avant d’utiliser un nouvel identifiant.

## Traces et test de démonstration

Le compagnon conserve `source`, `recipe.json`, `ready.3mf`, `result.json`, le journal local et le reçu d’import sous `runs`. Le serveur conserve source, fichier tranché, recette et validation recalculée dans `print-preparations`, hors du dépôt. Les dossiers ZIP d’une impression retrouvent cette préparation par l’empreinte du fichier tranché. L’import est rejouable sans doublonner et n’envoie aucune commande machine. Limite des archives : 10 Gio et 1 000 préparations ; un dépassement refuse l’import sans effacer les anciennes données.

Pour la démonstration proposée avec un Benchy PLA : garder la version et la provenance du modèle, le grade et les réglages, puis rapprocher durée/masse **estimées** et résultat réellement observé. Consigner le client et le modèle IA testés, l’âge des relevés, les étapes réussies et les refus. Aucun résultat d’impression, de qualité de surface ou de température de pièce n’est déduit d’un tranchage réussi.

Les paramètres de supports viennent des [réglages officiels OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer/wiki/support). Les fichiers de profils restent sous la licence du projet amont ; voir [PROVENANCE.md](PROVENANCE.md).
