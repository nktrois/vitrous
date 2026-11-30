# Brancher une IA sur Vitrous

[English](en/AI_CLIENTS.md) · Français

Vitrous expose ses outils par **MCP** (Model Context Protocol), un protocole standard. N’importe quel client MCP peut donc s’y raccorder, qu’il fasse tourner un grand modèle hébergé ou un modèle local. Le serveur MCP est le même dans tous les cas : `app/agents/server.py`, lancé par le client en `stdio`. Il n’ouvre aucun port.

## Avant de commencer

- **Commencer en lecture seule.** Tous les exemples passent `--read-only` : le modèle voit l’état, les fichiers, la file, l’historique et les calibrations, mais aucun outil de commande n’existe pour lui. Retirer `--read-only` seulement quand la lecture se passe bien.
- **Garder une confirmation par action physique.** Claude Desktop, Claude Code, Codex, Antigravity, Gemini CLI et LM Studio savent demander l’accord avant d’exécuter un outil ; garder ce réglage actif pour les outils de pilotage. En plus, une impression demandée par une IA attend que tu confirmes le plateau et le profil dans l’interface de Vitrous, et le serveur bloque toute relance après une réponse incertaine.
- **Aucun secret dans la configuration du client.** Le code LAN de l’imprimante reste dans Vitrous. Si un [jeton d’accès](CONFIGURATION.md#jeton-daccès) est actif, le pont MCP le lit dans le dossier de données ; rien à recopier.
- **Ce qui part chez un fournisseur.** Avec un modèle hébergé (Claude, Gemini, GPT), les réponses des outils sont envoyées à ce fournisseur : état de la machine, noms de fichiers, notes, historique. Les images de la caméra ne passent jamais par MCP. Avec un modèle local (LM Studio, Ollama), rien ne quitte ton réseau.

## Où tourne Vitrous ?

| Situation | Exemple à reprendre |
| --- | --- |
| Sur le même PC Windows que le client IA | `*-local.json` (commande `py -3`) |
| Sur le même PC Linux/macOS | `mcp-local.json` ou `ollmcp-local.json` (commande `python3`) |
| Dans Docker sur un serveur, client IA sur le PC | `*-ssh-docker.json` |
| En natif sur un serveur, client IA sur le PC | `lmstudio-ssh.json` / `mcp-ssh.json` |
| Dans Docker sur le même ordinateur | `mcp-docker.json` |

Dans chaque exemple, remplacer le chemin d’exemple par le vrai chemin, et `printer-host` par l’alias SSH de ton serveur (défini dans `~/.ssh/config`, avec une clé dédiée). L’accès SSH qui permet `docker compose exec` équivaut à un accès administrateur au serveur : réserver une clé à cet usage.

## Claude Desktop

Ouvrir **Paramètres → Développeur → Modifier la configuration**, ce qui ouvre `claude_desktop_config.json`, puis fusionner l’entrée `vitrous` de [claude-desktop-local.json](../app/agents/examples/claude-desktop-local.json) ou de [claude-desktop-ssh-docker.json](../app/agents/examples/claude-desktop-ssh-docker.json) dans `mcpServers`, sans écraser les autres serveurs. Redémarrer Claude Desktop. Les outils `atelier_*` apparaissent dans la conversation ; Claude demande l’autorisation avant chaque appel.

## Claude Code

Une commande suffit. Sous Windows, Vitrous sur le même PC :

```sh
claude mcp add --scope user vitrous -- py -3 -B C:/chemin/vitrous/app/agents/server.py --stdio --read-only
```

Vitrous dans Docker sur un serveur :

```sh
claude mcp add --scope user vitrous -- ssh -T -o BatchMode=yes printer-host docker compose -f /opt/vitrous/compose.yaml exec -T app python3 -B agents/server.py --stdio --read-only
```

`claude mcp list` vérifie la connexion.

## Codex (GPT)

Une commande suffit, qui écrit la table `[mcp_servers.vitrous]` dans `~/.codex/config.toml` :

```sh
codex mcp add vitrous -- py -3 -B C:/chemin/vitrous/app/agents/server.py --stdio --read-only
```

Pour un serveur, reprendre la commande SSH de Claude Code ci-dessus après `codex mcp add vitrous --`.

## Antigravity (Gemini)

Dans le panneau de l’agent, ouvrir **MCP Servers → Manage MCP Servers → View raw config**, ce qui ouvre `mcp_config.json`, puis fusionner l’entrée `vitrous` de [antigravity-local.json](../app/agents/examples/antigravity-local.json) dans `mcpServers`. Le même fichier peut se placer dans `.agents/mcp_config.json` d’un projet. Pour un serveur, reprendre la commande SSH de [claude-desktop-ssh-docker.json](../app/agents/examples/claude-desktop-ssh-docker.json) : le format `mcpServers` est le même.

## Gemini CLI

Fusionner l’entrée `vitrous` de [gemini-cli-local.json](../app/agents/examples/gemini-cli-local.json) dans `mcpServers` de `~/.gemini/settings.json` (ou `.gemini/settings.json` dans un projet). `gemini mcp list` vérifie la connexion.

## LM Studio

Voir [LM_STUDIO.md](LM_STUDIO.md). Le modèle se choisit dans LM Studio ; il doit savoir appeler des outils.

## Ollama

Ollama sert les modèles mais n’est pas lui-même un client MCP. Il faut un client entre les deux. Le plus direct est [ollmcp](https://pypi.org/project/mcp-client-for-ollama/) (`mcp-client-for-ollama`), une application en terminal qui relie les modèles Ollama à des serveurs MCP en stdio :

```sh
pip install --upgrade ollmcp
ollmcp --servers-json app/agents/examples/ollmcp-local.json --model <modèle-ollama>
```

Adapter le chemin dans [ollmcp-local.json](../app/agents/examples/ollmcp-local.json) (même format `mcpServers` que les autres exemples). ollmcp demande une confirmation avant chaque appel d’outil (« Human-in-the-Loop ») ; la commande `/hil` la coupe ou la rétablit : la laisser active pour le pilotage. Open WebUI peut aussi utiliser des serveurs MCP ; pour un serveur stdio comme celui-ci, il passe en général par le proxy `mcpo`. Ces deux clients sont des projets tiers : vérifier leur documentation à jour.

L’intégration Ollama déjà présente dans Vitrous (réglage **Automatisations**) est autre chose : une analyse d’image facultative, qui ne commande jamais l’imprimante.

## Deux serveurs Vitrous dans un même client

Montage courant : Vitrous sur un serveur et tranchage sur le PC. Une entrée MCP pilote l’imprimante par SSH, une deuxième fait tourner le compagnon avec `--preparation-only` (voir [PREPARATION.md](PREPARATION.md)). Quand le compagnon publie vers un serveur distant, il n’expose que `atelier_help`, `atelier_files` (la vraie bibliothèque du serveur) et les cinq outils `atelier_slicer_*` : les noms ne se chevauchent pas. Si un client voit encore des doublons, ajouter `--tool-prefix prep_` à l’une des entrées.

Le serveur de contrôle, lui, ne propose les outils de tranchage que s’il a un trancheur installé ; sinon il ne garde que `atelier_slicer_catalog`, qui indique de trancher avec le compagnon. Lors d’un essai du 30 novembre 2026, avant ce correctif, `qwen/qwen3-coder-30b` a appelé les outils de tranchage du serveur de contrôle, sans trancheur, et a tourné en boucle sur ses refus. Après une mise à jour, relancer les deux entrées MCP dans le client.

## Choisir un modèle

Un modèle doit savoir appeler des outils de façon fiable. Les grands modèles hébergés le font bien. En local, préférer un modèle annoncé pour l’appel d’outils et d’une taille raisonnable ; un petit modèle peut se tromper d’outil ou d’arguments. Vitrous refuse les appels incomplets ou incohérents en indiquant l’argument fautif, mais la lecture seule reste le bon point de départ pour évaluer un modèle.

Premier message conseillé :

> Utilise uniquement les outils Vitrous. Commence par atelier_help, puis atelier_context et atelier_files. Présente l’état réel de l’imprimante et l’âge des relevés. Ne commande rien.

Contrôler les appels réellement exécutés et leurs résultats, pas seulement ce que le modèle raconte.

## Pilotage

Quand la lecture est satisfaisante, retirer `--read-only` de la configuration du client et le redémarrer. Le modèle reçoit alors les outils de demande d’impression, de pause, de reprise, d’annulation, d’éclairage, de températures et d’acquittement du plateau. `atelier_print` ne fait qu’une demande : tu vérifies le plateau, le profil, les associations de filaments et les options de calibration dans Vitrous, et tu confirmes avant tout envoi. Sur un modèle d’imprimante pas encore vérifié (Adventurer 5M, 5M Pro, AD5X), ces outils restent refusés par le serveur tant que `ATELIER_UNVERIFIED_CONTROL` n’est pas activé.

Sources consultées le 29 novembre 2026 : [mcp-client-for-ollama sur PyPI](https://pypi.org/project/mcp-client-for-ollama/), [MCP dans LM Studio](https://lmstudio.ai/docs/app/mcp).
