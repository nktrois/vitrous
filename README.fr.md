<p align="center"><img src="assets/mark.svg" width="88" height="88" alt="Vitrous"></p>

<h1 align="center">Vitrous</h1>

<p align="center">Une interface locale et des outils MCP pour les imprimantes Flashforge.</p>

<p align="center"><a href="README.md">English</a> · Français</p>

<p align="center"><b>v0.3.0</b> · Conçu et développé par <a href="https://github.com/nktrois">nktrois</a> (Hugo Lefer). Version finale prévue : la suite se limitera à des corrections.</p>

<p align="center"><img src="docs/images/ghost-timelapse.webp" alt="Timelapse de la figurine fantôme en quatre matières sur la Creator 5 Pro, zoomé sur la pièce" width="440"> <img src="docs/images/ghost-cad.webp" alt="Le modèle CAO de la figurine fantôme qui tourne : corps blanc, yeux et bouche noirs, langue rouge, socle gris" width="440"></p>
<p align="center"><sub><b>Quatre matières, quatre têtes, pilotées par un modèle local.</b> Corps en PLA, yeux et bouche en ASA, langue en PETG, socle en TPU. Qwen3 Coder, dans LM Studio sur un PC, a lu les bobines chargées, associé chaque partie à sa matière, fait trancher Vitrous et demandé l’impression. Ce premier essai a échoué quand la tour de purge s’est couchée ; la même pièce, avec les mêmes associations, a été retranchée par les mêmes outils MCP avec une tour renforcée, et le propriétaire a confirmé le lancement dans Vitrous. À gauche, le vrai timelapse de cette impression, zoomé sur la pièce ; à droite, le modèle CAO.</sub></p>

### Comment ça marche

<p align="center"><img src="docs/images/how-it-works-fr-dark.png" alt="Schéma : un client IA parle MCP au pont Vitrous et au compagnon de tranchage ; Vitrous contrôle tout, attend ta confirmation dans le navigateur, pilote l’imprimante sur le LAN, envoie les images de la caméra à la vision et les alertes au téléphone." width="900"></p>

Une impression demandée par une IA, comme celle en haut de cette page :

1. Le modèle lit l’état réel et les bobines chargées par MCP.
2. Il demande au compagnon de trancher ; le compagnon contrôle le fichier et le publie dans Vitrous, qui le revérifie.
3. Il demande l’impression. Rien ne démarre : la demande attend dans Vitrous.
4. Tu vérifies plateau, profil, qualité, supports et emplacements dans le navigateur, puis tu lances ou tu refuses.
5. Vitrous envoie le fichier, lance et suit l’impression ; la caméra alimente le timelapse et la vision facultative, par LM Studio ou Ollama. Tout peut tourner sur une seule machine ou être réparti entre un PC et un NAS, comme dans l’essai en haut de page.
6. Les alertes arrivent sur ton téléphone par ntfy ; l’historique garde les relevés, le timelapse et les observations.

Le modèle ne parle jamais à l’imprimante. L’interface web et le pont MCP passent par les mêmes contrôles, et avec un modèle local rien ne quitte ton réseau.

Vitrous est une petite application web locale pour les imprimantes Flashforge qui parlent le protocole LAN. Elle montre la caméra, le travail en cours, les températures et les filaments chargés, garde une bibliothèque de fichiers et l’historique de ce qui a été imprimé, enregistre timelapses et mesures, et met tout cela à disposition des assistants IA par MCP. Claude, Gemini, GPT ou un modèle local dans LM Studio ou Ollama peut lire l’état de l’imprimante, trancher une pièce, préparer la file, demander une impression à vérifier dans Vitrous et suivre un travail explicitement demandé.

Elle tourne sur un PC, un NAS ou un serveur à la maison, ne demande que Python, ne passe par aucun cloud, et traite chaque commande physique comme une chose à confirmer, jamais à retenter au hasard.

<p align="center"><img src="docs/images/assistant-dark-fr.png" alt="Vue d’ensemble pendant une impression : caméra, assistant intégré avec une carte de confirmation, avancement et températures" width="900"></p>

## Du premier échec à la correction

<p align="center"><img src="docs/images/ghost-first-try.webp" alt="Vue au ras du plateau du premier essai : le fantôme qui monte entre les supports arborescents pendant qu’une tête passe devant" width="560"></p>
<p align="center"><sub>Le premier essai, filmé au ras du plateau.</sub></p>

Le fantôme n’a pas réussi du premier coup, et c’est cet essai qui a amélioré Vitrous :

- **La tour de purge s’est décollée et couchée** à la couche 109 sur 193, en laissant des fils de PETG sur le plateau ; le propriétaire a annulé. La tour est maintenant plus large, a une bordure et se trouve hors de la vue de la caméra sur la pièce.
- **La vision locale n’a rien vu.** Un modèle de vision de 4 milliards de paramètres a jugé chaque image « incertaine », et quand LM Studio l’a déchargé, la surveillance s’est tue sans avertir. Vitrous signale désormais un modèle de vision déchargé comme une panne, envoie une salve de quatre images parce que la tête cache souvent la pièce, et utilise une consigne qui liste des signes concrets. Sur la photo de la tour couchée, `qwen3.8-27b`, un modèle qui raisonne avant de répondre, a répondu « check : la tour de purge est tombée et des fils rouges traînent sur le plateau ». Plus le modèle local est gros, mieux ça marche : utilisable, mais attendez-vous à des fausses alertes et à environ deux minutes par analyse.
- **Le modèle a choisi « sans supports » pour une boule** sans demander. La demande a quand même attendu dans Vitrous, qui affiche maintenant qualité et supports dans la fenêtre de lancement et permet de refuser une demande.

Le deuxième essai a été retranché par les mêmes outils MCP avec la tour renforcée. Le [compte rendu](docs/essais/multimateriaux-et-vigie-2026-11-30.md) détaille chaque étape, erreurs comprises.

### En vrai

<table>
<tr>
<td width="50%"><img src="docs/images/ghost-photo.webp" alt="La figurine fantôme finie : corps en PLA blanc, yeux et bouche en ASA noir, langue en PETG rouge, socle en TPU gris"></td>
<td width="50%"><img src="docs/images/ghost-on-plate.webp" alt="La figurine fantôme à la sortie de l’imprimante, sur le plateau avec ses supports arborescents"></td>
</tr>
<tr>
<td><b>Le fantôme, fini.</b> Corps en PLA, yeux et bouche en ASA, langue en PETG, socle en TPU : 193 couches sur quatre têtes, aucune erreur de l’imprimante.</td>
<td><b>À la sortie du plateau</b>, avec les supports arborescents encore sous les bras.</td>
</tr>
<tr>
<td width="50%"><img src="docs/images/proof-two-colour.webp" alt="Jeton imprimé : disque en PLA avec un V en PETG tenu en queue d’aronde"></td>
<td width="50%"><img src="docs/images/proof-tower.webp" alt="Image de la caméra pendant le premier essai du fantôme : la tour de purge couchée et des fils rouges sur le plateau"></td>
</tr>
<tr>
<td><b>PLA et PETG dans une même pièce.</b> Les deux ne se soudent presque pas : le V en PETG tient en queue d’aronde dans le disque en PLA. Tranché et demandé par Qwen3 Coder, lancé après confirmation du propriétaire dans Vitrous.</td>
<td><b>Ce que la vision doit repérer.</b> La tour de purge couchée du premier essai du fantôme. Avec la consigne actuelle, <code>qwen3.8-27b</code> répond <i>check : la tour de purge est tombée et des fils rouges traînent sur le plateau</i>.</td>
</tr>
</table>

<p align="center"><img src="docs/images/proof-alerts.png" alt="Notifications du téléphone : surveillance visuelle indisponible, puis retour à la normale" width="520"></p>
<p align="center"><sub>Alertes reçues sur le téléphone du propriétaire : surveillance tombée parce que le modèle de vision était déchargé, retour à la normale, et fin de l’impression du fantôme.</sub></p>

## Quatre couleurs pilotées par GPT

<p align="center"><img src="docs/images/saturn-four-colours.webp" alt="Timelapse d’un vide-poche Saturne en quatre couleurs sur la Creator 5 Pro, à côté de sa tour de purge" width="440"> <img src="docs/images/saturn-cad.webp" alt="Le modèle CAO du vide-poche Saturne qui tourne : planète bleu océan, anneaux violets, lune rose, étoiles rouges" width="440"></p>
<p align="center"><sub><b>Quatre couleurs, quatre têtes, pilotées par une IA.</b> GPT a tranché ce vide-poche Saturne en quatre couleurs et l’a lancé par les outils MCP de Vitrous, chaque couleur associée à un emplacement de PLA chargé. L’imprimante l’a terminé en 1 h 19. À gauche, le vrai timelapse de la caméra de l’imprimante, zoomé sur la pièce ; à droite, le modèle CAO rendu à partir des quatre mêmes STL.</sub></p>

<p align="center"><img src="docs/images/proof-saturn.webp" alt="Le vide-poche Saturne fini en quatre couleurs, avec des inserts en laiton" width="520"></p>
<p align="center"><sub>Le vide-poche fini, en service.</sub></p>

## Un modèle local a imprimé cette pièce

<p align="center"><img src="docs/images/local-model-print.webp" alt="Timelapse d’une pièce en ASA avec supports arborescents imprimée sur la Creator 5 Pro" width="400"> <img src="docs/images/local-model-cad.webp" alt="Le modèle CAO de cette pièce qui tourne : une pièce cylindrique bleue au sommet fendu" width="400"></p>
<p align="center"><sub>À gauche, le vrai timelapse ; à droite, le STL que le modèle a tranché. Rien dans cette chaîne n’a quitté le réseau local.</sub></p>

Le 29 novembre 2026, un modèle tournant sur un PC Windows ordinaire a mené toute la chaîne sur une vraie Creator 5 Pro :

1. Un STL a été ajouté à la bibliothèque de Vitrous, sur un serveur domestique sous Docker.
2. `qwen/qwen3-coder-30b` dans LM Studio l’a retrouvé, l’a tranché sur le PC avec OrcaSlicer en ASA, qualité standard et supports arborescents, puis a publié le 3MF contrôlé sur le serveur.
3. À la demande du propriétaire, le modèle a lancé l’impression et l’a suivie par les outils MCP.
4. L’imprimante a rapporté 185 couches sur 185 et un travail terminé après 29 minutes d’impression ; le timelapse compte 196 images.

Cet essai a aussi montré une faiblesse : le modèle a déclaré le plateau libre sans le demander. Un lancement demandé par une IA attend désormais que le propriétaire confirme le plateau et le profil dans Vitrous. Le compte rendu complet, erreurs comprises, est dans [l’essai](docs/essais/lm-studio-qwen3-coder-30b-2026-11-29.md).

## En images

<table>
<tr>
<td width="58%"><img src="docs/images/replay.webp" alt="Page Relecture : le trajet prévu d’un jeton deux couleurs tourne en 3D à côté de la température de buse enregistrée"></td>
<td><b>Relecture.</b> Chaque impression garde ses relevés. Vitrous les aligne sur les trajets du fichier tranché : parcourir les couches, tourner la pièce, voir ce que faisaient chaque tête et le plateau à cet instant. Ici, un jeton deux couleurs tranché par le compagnon MCP.</td>
</tr>
<tr>
<td><img src="docs/images/model-preview.webp" alt="Aperçu 3D d’un engrenage de 24 dents dans la bibliothèque"></td>
<td><b>Bibliothèque avec aperçu 3D.</b> Fichiers STL, STEP et 3MF, avec dimensions, versions et parties. Les STL et les 3MF, tranchés ou non, s’ouvrent dans une vue 3D qu’on tourne à la souris ou au doigt.</td>
</tr>
</table>

## Ce qu’elle fait

- **Suivi en direct.** Caméra, avancement, temps restant, couches, températures par tête, plateau et chambre, porte, éclairage, matières chargées avec leurs couleurs.
- **Bibliothèque et file.** Fichiers STL, STEP, 3MF et G-code avec les estimations du trancheur, pièces et versions, favoris, corbeille, et une file qui ne démarre jamais seule : une impression ne part plus tard que si tu la programmes toi-même. La bibliothèque affichée s’actualise automatiquement après les imports MCP.
- **Impression contrôlée.** Un 3MF tranché n’est envoyé qu’après confirmation du plateau libre, du profil de tranchage et de l’association de chaque filament à un emplacement chargé de la même matière.
- **Impressions programmées.** Choisir une heure de départ ou une fin souhaitée lors de la confirmation. La fin souhaitée tient compte d’une marge de préparation en plus de l’estimation du trancheur. L’imprimante, la file et les matières sont revérifiées avant l’envoi. Une seule programmation, conservée après redémarrage et annulable depuis l’accueil ; un départ dépassé de plus de quinze minutes est abandonné.
- **Éclairage automatique.** La lumière s’allume au début de chaque nouvelle impression vue par Vitrous (activé par défaut, réglable dans Automatisations). Pour un départ confirmé dans Vitrous, elle est allumée et relue avant l’envoi du fichier. Une commande d’éclairage non confirmée est signalée, sans répétition automatique. L’extinction après la fin, l’arrêt ou une erreur est indépendante ; son délai par défaut est d’une minute.
- **Durée de préparation.** Chauffage et calibrations sont séparés du temps du trancheur. Des départs comparables observés donnent une fourchette indicative ; à défaut, tu choisis une marge pour viser une heure de fin. `atelier_estimate` fournit les mêmes estimations aux clients MCP sans commander l’imprimante. [Fonctionnement des estimations](docs/PREPARATION_TIMING.md).
- **Historique et traces.** Travaux observés, consommation par bobine, carnet de calibrations, timelapses, relecture qui met en regard trajets et températures enregistrées, export ZIP d’une impression terminée.
- **Assistant intégré.** Une discussion à côté de la caméra, avec ton propre modèle dans LM Studio ou Ollama sur le réseau privé. Il lit l’imprimante, les fichiers et la file ; chaque action attend ton clic sur une carte. [Réglage](docs/ASSISTANT.md).
- **IA par MCP.** Un seul serveur stdio pour tous les clients MCP, avec des profils lecture seule et préparation seule, des outils vérifiés par schéma, sans shell ni G-code libre.
- **En option.** Notifications sur ton propre serveur ntfy, examen d’image par un modèle de vision local (Ollama sur le serveur, ou LM Studio sur un PC grâce à un worker ; simple avis, jamais d’arrêt d’impression), et un petit widget à intégrer.

L’interface est en français et en anglais (elle suit le navigateur ; le bouton FR/EN bascule), avec thèmes clair, sombre et système.

<p align="center"><img src="docs/images/files-dark-fr.png" alt="Bibliothèque avec des 3MF tranchés prêts à imprimer et un STL à trancher" width="900"></p>

## Imprimantes prises en charge

| Imprimante | État |
| --- | --- |
| Creator 5 Pro | Essayée sur une vraie machine. Suivi et pilotage. |
| Adventurer 5M, 5M Pro, AD5X | Même protocole réseau, écrit d’après la documentation communautaire et testé sur données simulées. **Surveillance seule** par défaut ; pilotage avec `ATELIER_UNVERIFIED_CONTROL=1`, à tes risques. |

Les autres marques (Bambu Lab, Prusa, Klipper, OctoPrint) utilisent d’autres protocoles et ne sont pas prises en charge. Vitrous est un projet indépendant, sans lien avec Flashforge.

## Préparer avec qualité et supports

Le compagnon de préparation peut trancher un STL/3MF pour la Creator 5 Pro avec des choix indépendants : **standard, fin ou renforcé**, et **sans supports, classiques ou arborescents**. Il garde les affectations par partie et emplacement, contrôle le fichier réellement produit, puis archive source, recette et validation sur le serveur. Aucun lancement n’est inclus dans la préparation.

Pour l’activer, sur le PC Windows où tourne Vitrous :

1. Télécharger la version portable d’[OrcaSlicer 2.5.2](https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/v2.5.2) et la décompresser, par exemple dans `C:\Applications\OrcaSlicer`.
2. Dans le dossier de Vitrous, lancer une fois :
   ```powershell
   py -3 -B tools/configure_slicer.py --executable C:/Applications/OrcaSlicer/orca-slicer.exe --download-profiles
   ```
   Le script vérifie l’empreinte du trancheur et télécharge 33 profils officiels à empreinte fixe.
3. Reconnecter le MCP avec `--preparation-only` à la place de `--read-only` pour activer les cinq outils `atelier_slicer_*`, sans commande de l’imprimante.

Ensuite, demander par exemple : *« Prépare le Benchy en PLA, qualité fine, supports arborescents, emplacement 1. »* Pour laisser l’application sur un serveur pendant que le PC tranche, donner au compagnon l’adresse HTTPS du serveur et un fichier de jeton, comme décrit dans [le guide du compagnon](docs/PREPARATION.md) ; c’est le montage de l’impression ci-dessus. Les autres modèles Flashforge n’ont pas encore de recette de préparation.

Le tranchage fonctionne aussi avant la connexion d’une imprimante. Matière et emplacement sont alors des paramètres cibles, pas des bobines détectées. Une fois connecté, le modèle lit les emplacements remontés et demande seulement les précisions manquantes, comme le grade exact.

## Installation

### Windows

1. Installer [Python](https://www.python.org/downloads/) 3.11 ou plus récent.
2. Télécharger ou cloner ce dépôt.
3. Double-cliquer sur **Start-Vitrous.cmd**.

Le navigateur s’ouvre sur `http://localhost:8771`. Les données vont dans `%LOCALAPPDATA%\Vitrous\data`, hors du dossier du code. Garder la fenêtre ouverte pendant l’utilisation ; Ctrl+C arrête l’application.

### Linux avec Docker

<img src="docs/images/phone-dark-fr.png" alt="Vitrous sur un téléphone" width="220" align="right">

```sh
docker compose up -d --build
```

Le conteneur tourne avec un utilisateur sans privilège, sur un système de fichiers en lecture seule, en réseau hôte pour joindre l’imprimante. L’application n’écoute que sur `127.0.0.1:8771`. Pour y accéder depuis le téléphone, passer par ton VPN ou un proxy inverse authentifié et régler `ATELIER_PUBLIC_URL` : un jeton d’accès est alors créé automatiquement.

```sh
docker compose exec app python3 -B access.py --show
```

### Autre système, à la main

```sh
python3 -B tools/start.py
```

Aucun paquet à installer : Vitrous n’utilise que la bibliothèque standard de Python.

<br clear="right">

## Connecter l’imprimante

1. Mettre l’imprimante et l’ordinateur qui fait tourner Vitrous sur le même réseau.
2. Sur l’écran de l’imprimante, ouvrir les réglages réseau et noter son adresse IP. Activer le mode **LAN only** quand tu es prêt : l’imprimante affiche alors son code d’accès, et l’application cloud Flashforge ne fonctionne plus avec elle. Le nom des menus dépend du modèle et du firmware.
3. Dans Vitrous, ouvrir **Connexion**, saisir l’IP et le code. Le numéro de série est lu automatiquement.

Pour n’avoir que la caméra et garder l’application cloud, choisir **Utiliser la caméra seule** (**Use the camera only** en anglais).

## Brancher une IA

Chaque client lance le même serveur MCP, `app/agents/server.py`, en stdio. Commencer en lecture seule ; retirer `--read-only` quand tout se passe bien.

| Client | Modèle | Exemple de configuration |
| --- | --- | --- |
| Claude Desktop | Claude | [claude-desktop-local.json](app/agents/examples/claude-desktop-local.json) |
| Claude Code | Claude | `claude mcp add --scope user vitrous -- py -3 -B C:/chemin/vitrous/app/agents/server.py --stdio --read-only` |
| Codex | GPT | `codex mcp add vitrous -- py -3 -B C:/chemin/vitrous/app/agents/server.py --stdio --read-only` |
| Antigravity | Gemini | [antigravity-local.json](app/agents/examples/antigravity-local.json) |
| Gemini CLI | Gemini | [gemini-cli-local.json](app/agents/examples/gemini-cli-local.json) |
| LM Studio | tout modèle local qui sait appeler des outils | [lmstudio-local.json](app/agents/examples/lmstudio-local.json) |
| ollmcp | tout modèle Ollama qui sait appeler des outils | [ollmcp-local.json](app/agents/examples/ollmcp-local.json) |
| Vitrous sur un serveur | n’importe lequel, par SSH | [lmstudio-ssh-docker.json](app/agents/examples/lmstudio-ssh-docker.json) |

Claude, Gemini (dans Antigravity) et GPT ont tous été essayés avec ces outils. Premier message conseillé :

> Utilise uniquement les outils Vitrous. Commence par atelier_help, puis atelier_context et atelier_files. Dis-moi l’état réel de l’imprimante et l’âge des relevés. N’envoie aucune commande.

Avec un modèle hébergé (Claude, Gemini, GPT), ce que renvoient les outils (état, noms de fichiers, notes) part chez le fournisseur ; les images de la caméra, jamais. Avec LM Studio ou Ollama, rien ne quitte ton réseau. Tout le détail dans [docs/CLIENTS_IA.md](docs/CLIENTS_IA.md) et [docs/LM_STUDIO.md](docs/LM_STUDIO.md).

**Un lancement demandé par une IA attend ta vérification dans Vitrous.** Le MCP crée une demande avec ses associations de filaments et ses options de calibration. Tu confirmes le plateau et le profil dans l’interface avant l’envoi ; une attestation inventée par le modèle ne suffit plus à démarrer.

## Sécurité

Une imprimante chauffe à 300 °C et bouge toute seule : Vitrous préfère s’arrêter que deviner.

- Les commandes exigent des champs de confirmation et un relevé frais. Le client IA doit faire respecter l’accord réel du propriétaire ; un booléen seul ne le prouve pas.
- Un lancement sans réponse claire bloque les suivants jusqu’à ce que le travail soit observé ou que tu aies vérifié le plateau toi-même. Rien n’est relancé automatiquement.
- Une impression programmée est confirmée par toi au moment de la programmer, puis revérifiée sur l’imprimante à l’heure choisie. Si quelque chose a changé, ou si l’heure est dépassée de plus de 15 minutes (serveur arrêté), rien n’est envoyé et une alerte dit pourquoi. Le plateau doit rester libre jusque-là : Vitrous ne voit pas ce qu’on y a posé.
- Le code de l’imprimante reste sur le serveur. L’API n’écoute qu’en local, contrôle `Host`, CSRF et `Origin`, et peut être fermée par un jeton d’accès.
- Les outils IA n’ont ni shell, ni chemin de fichier, ni G-code libre, ni accès au firmware, et le profil lecture seule n’a aucun outil de commande.
- Les modèles pas encore vérifiés sur une vraie machine restent en surveillance.

Le modèle de menace complet, y compris ce que Vitrous ne protège pas, est dans [SECURITY.md](SECURITY.md).

## Configuration

Les réglages passent par des variables d’environnement ; les plus utiles :

| Variable | Défaut | Rôle |
| --- | --- | --- |
| `ATELIER_DATA` | `%LOCALAPPDATA%\Vitrous\data` avec le lanceur Windows, `/data` dans Docker | Où tout est conservé |
| `ATELIER_PORT` | `8771` | Port local |
| `ATELIER_PUBLIC_URL` | `http://localhost:8771` | Adresse du navigateur ; un autre hôte active le jeton d’accès |
| `ATELIER_ALLOWED_HOSTS` | vide | Noms d’hôte supplémentaires acceptés |
| `ATELIER_CHAT_URL` | vide | Serveur de modèle (LM Studio, Ollama) de l’assistant intégré, sur le réseau privé ; vide, l’assistant est masqué |
| `ATELIER_UNVERIFIED_CONTROL` | vide | `1` autorise les commandes sur un modèle d’imprimante non vérifié |
| `ATELIER_LANGUAGE` | `fr` | Langue des notifications ntfy envoyées par le serveur : `fr` ou `en` |

La liste complète, le jeton d’accès et les services facultatifs sont décrits dans [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Fonctionnement

Voir le schéma en haut de cette page.

L’interface web et le pont MCP passent par la même API : un seul jeu de contrôles, pour les personnes comme pour les modèles. Voir [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Documentation

- [Installation](docs/INSTALLATION.md), [configuration](docs/CONFIGURATION.md) et [migration](docs/MIGRATION.md)
- [Clients IA](docs/CLIENTS_IA.md), [LM Studio](docs/LM_STUDIO.md), [assistant intégré](docs/ASSISTANT.md), [outils MCP](docs/MCP.md) et [guide des agents](app/agents/GUIDE_AGENTS.fr.md)
- [Sécurité](SECURITY.md), [architecture](docs/ARCHITECTURE.md), [provenance](docs/PROVENANCE.md), [feuille de route](docs/ROADMAP.md)

## Développement

```sh
python3 -B tools/check.py
```

Lance toute la suite de tests sur données synthétiques (aucun réseau hors boucle locale), vérifie la syntaxe JavaScript et le catalogue MCP. Node.js est nécessaire pour les contrôles JavaScript.

## État

**v0.3.0, 31 décembre 2026.** Assistant intégré à côté de la caméra, avec ton propre modèle, et grands plateaux importés sans saturer la mémoire. La v0.2.0 avait ajouté les départs programmés, les estimations de préparation et l’éclairage automatique, essayés sur une vraie Creator 5 Pro. Les [notes de version](docs/releases/v0.3.0.fr.md) détaillent les vérifications et ce qui reste à essayer.

- **De bout en bout avec un modèle local :** LM Studio et `qwen/qwen3-coder-30b` ont tranché une pièce sur un PC, l’ont publiée dans Vitrous sous Docker sur un serveur domestique, l’ont lancée et suivie jusqu’à une impression terminée sur une vraie Creator 5 Pro (voir plus haut).
- **En service sous Docker sur un serveur domestique**, à la place d’un ancien outil privé, sans perte de fichiers, timelapses, historique ni widget de tableau de bord.
- **362 scénarios Python passent sur Windows et Linux**, avec les contrôles JavaScript, traductions (1 195 chaînes), bibliothèque, widget et découverte MCP. Les tests automatiques utilisent des données synthétiques et refusent les connexions hors boucle locale.
- **Impression en quatre couleurs pilotée par un modèle hébergé :** GPT a tranché un modèle en quatre couleurs et l’a lancé sur les quatre têtes par MCP ; le travail s’est terminé sur la vraie machine (le vide-poche Saturne en haut de page).
- Outils MCP utilisés aussi avec Claude et Gemini.
- **Multimatériaux et confirmation du propriétaire sur de vraies impressions :** un jeton PLA + PETG et une figurine en quatre matières, tranchés et demandés par un modèle local, lancés seulement après confirmation dans Vitrous ; le worker de vision du PC tournait contre le NAS pendant les deux (voir le [compte rendu](docs/essais/multimateriaux-et-vigie-2026-11-30.md)).
- Restent à vérifier : la vision sur une série d’incidents réels, ollmcp, le moteur de tranchage Linux, et les Adventurer 5M, 5M Pro et AD5X sur matériel.

[L’essai](docs/essais/lm-studio-qwen3-coder-30b-2026-11-29.md) donne les relevés bruts et les erreurs du modèle. Ces résultats couvrent les parcours essayés, pas tous les modèles, filaments ou installations.

## Licence

Copyright © 2026 nktrois (Hugo Lefer).

Vitrous est un logiciel libre sous [licence publique générale GNU Affero v3.0 ou ultérieure](LICENSE). Vous pouvez l’utiliser, l’étudier, le modifier et le partager. Si vous distribuez une version modifiée, ou si vous la faites utiliser à travers un réseau, vous devez en proposer le code source sous la même licence. Il est fourni sans aucune garantie : vous restez responsable de ce que fait votre imprimante.

Le nom et le logo Vitrous ne sont pas couverts par la licence ; voir [TRADEMARK.md](TRADEMARK.md). OrcaSlicer et ses profils restent sous leur propre licence ; voir [PROVENANCE.md](docs/PROVENANCE.md).
