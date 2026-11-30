# Installation

## Essai local

Depuis la racine du projet, lancer `python3 -B tools/start.py` (ou `py -3 -B tools/start.py` sous Windows), qui ouvre `http://localhost:8771`. Python 3.11 minimum. Aucun paquet Python à installer. Les données vont dans `%LOCALAPPDATA%\Vitrous\data` sous Windows, `~/.local/share/vitrous` ailleurs (option `--data` pour un autre dossier).

Dans **Connexion**, renseigner l’IP privée de l’imprimante. L’application effectue une découverte ciblée, jamais un balayage du réseau. Saisir le code LAN directement dans le formulaire. Le mode LAN Only du firmware peut désactiver l’accès cloud constructeur. Modèles reconnus : Creator 5 Pro (vérifiée), Adventurer 5M, 5M Pro et AD5X (surveillance par défaut) ; voir [la configuration](CONFIGURATION.md#modèles-pris-en-charge).

## Lanceur Windows

Avec Python 3.11 ou supérieur installé, double-cliquer sur `Start-Vitrous.cmd`. Le lanceur essaie `py -3`, puis `python`, puis `python3`, et garde le premier qui fournit Python 3.11 ou plus. Les données vont dans `%LOCALAPPDATA%/Vitrous/data`. Le dossier peut être copié ou recloné sans emporter ces données. Fermer proprement avec Ctrl+C. Le port 8771 doit être libre. L’équivalent en ligne de commande est `python3 -B tools/start.py`. Les options `--data`, `--port` et `--no-browser` servent à une installation ou à un essai isolé ; le serveur reste sur loopback.

## Docker Linux

Docker Engine et Compose doivent déjà être installés. Depuis le projet :

```sh
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

La base est une version explicite de l’image officielle Python. Le conteneur utilise un UID non privilégié, un système de fichiers en lecture seule, un volume de données, aucune capacité Linux et des limites CPU/mémoire/processus. Aucun socket Docker n’est monté.

Le Compose utilise `network_mode: host` pour joindre l’imprimante et les services locaux facultatifs. Cible initiale : Linux Docker Engine. Ce mode ne constitue pas une installation Windows/macOS validée. Sur ces systèmes, l’essai Python natif est disponible.

Le serveur écoute uniquement sur `127.0.0.1`, port 8771 par défaut. Pour un autre port, régler à la fois `ATELIER_PORT` et `ATELIER_PUBLIC_URL`. Contrôler auparavant que le port est libre. Conserver un accès privé : Vitrous dispose d’un jeton d’accès, mais ne fournit ni gestion multi-utilisateur ni proxy Internet.

## Configuration et accès distant

Copier `config.example` vers `config.local`, renseigner les paramètres, puis lancer :

```sh
docker compose --env-file config.local up -d --build
```

Le fichier ne reçoit aucun code d’imprimante ou jeton. Pour un accès distant, utiliser un proxy privé déjà administré et configurer son URL dans `ATELIER_PUBLIC_URL`. Le proxy doit conserver un `Host` correspondant au nom configuré et autoriser la caméra. Le téléphone doit accéder à la page, aux images et aux commandes par cette même origine. Le paquet n’installe ni proxy ni VPN et ne change pas le pare-feu.

## Données et mises à jour

Le volume contient configurations privées, SQLite, bibliothèque, enregistrements et sources archivées. Ne pas l’inclure dans une image, un dépôt ou une archive de sources. Le quota applicatif ne remplace pas une sauvegarde ; les données natives conservées sur l’imprimante sont indépendantes.

Avant une mise à jour : vérifier l’état frais de la machine, attendre la fin de tout travail et de toute préparation, sauvegarder les fichiers et les SQLite de manière cohérente, puis mettre à jour ce seul service. Ne pas lancer `docker compose down -v` : cela détruirait le volume. Un redémarrage n’interrompt pas nécessairement la machine, mais crée une lacune de suivi ; il doit rester planifié.

Le retour arrière d’une nouvelle installation consiste à arrêter ce Compose en conservant son volume. Ne pas restaurer une ancienne base par-dessus les nouveaux enregistrements sans procédure de migration. Voir [MIGRATION.md](MIGRATION.md) pour une installation existante, les sauvegardes et les intégrations.
