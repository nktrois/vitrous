# MCP et agents

Le serveur `app/agents/server.py` utilise stdio. Il est utilisable par un client disposant de ce transport, localement ou par une commande SSH fixe déjà autorisée. Il n’ouvre pas de serveur HTTP MCP et ne connecte aucun compte d’IA.

Les exemples de `app/agents/examples/` doivent être adaptés puis fusionnés dans les réglages du client. Remplacer les chemins d’exemple ; ne pas écraser une configuration existante. Démarrer en lecture seule pour vérifier le catalogue et le contexte. Le profil complet se choisit explicitement en retirant `--read-only`.

Le mode Docker s’exécute dans le conteneur existant avec `docker compose exec -T`. Cela nécessite les permissions Docker de l’opérateur qui héberge le client. Pour limiter un agent distant, privilégier une commande SSH fixe administrée plutôt qu’un shell ou un accès Docker général. Aucun socket Docker n’est exposé par l’application.

## Préparation sans commande machine

Avec `--preparation-only`, le même serveur fournit les outils de lecture (guide, contexte, fichiers, état) et les cinq outils de tranchage. Le modèle peut préparer et importer un fichier contrôlé ; il ne peut ni lancer, chauffer, suspendre, annuler, acquitter le plateau ou modifier la file. C’est le profil à utiliser pour laisser une IA locale préparer une pièce pendant qu’une impression se poursuit ailleurs. Ajouter `--read-only` retire aussi les actions de préparation. Les confirmations de matières restent nécessaires et le choix du modèle reste dans le client.

Si le compagnon prépare pour un serveur distinct, le profil distant retire les lectures de l'installation locale afin de ne pas décrire la mauvaise machine. Il conserve `atelier_help`, `atelier_files` sur la bibliothèque distante et les cinq outils de tranchage. Lire l'état et les bobines avec le serveur de contrôle de destination. La déclaration de deux serveurs MCP ne garantit pas qu'ils sont tous deux activés dans la conversation ; vérifier le catalogue effectif du client. Un outil de contrôle absent ne doit pas être remplacé par une nouvelle préparation.

## LM Studio et modèles locaux

Claude Desktop, Claude Code, Codex, Antigravity, Gemini CLI, LM Studio et ollmcp (pour Ollama) lancent tous ce même serveur. Le modèle se choisit dans le client. Les exemples restent en lecture seule par défaut. Voir [CLIENTS_IA.md](CLIENTS_IA.md) et [LM_STUDIO.md](LM_STUDIO.md).

## Parcours d’une impression

1. Lire `atelier_help`, `atelier_context`, `atelier_files` et le carnet de calibrations.
2. Choisir le fichier réel et vérifier le 3MF déjà tranché, sa plaque et les outils attendus.
3. Lire `atelier_status.machine`. Avec une station multi-matières, associer chaque outil à l’emplacement réellement chargé (outil 0–3, emplacement 1–4) ; sans station (`slots` = 0), ne rien associer et vérifier que le fichier n’utilise qu’un filament. Si `controls_enabled` est faux, le modèle est en surveillance : ne rien lancer.
4. Réutiliser les confirmations encore valides du propriétaire ; demander seulement ce qui manque pour le plateau, le profil et les matières.
5. Sur demande explicite, appeler `atelier_print` une fois pour préparer la demande. Elle attend la vérification du propriétaire dans Vitrous ; cet appel ne transmet rien à l’imprimante.
6. Donner au propriétaire le lien privé `approval_url`. Il ouvre la demande, vérifie le plateau, le profil, les associations et les calibrations, puis confirme lui-même. Relire ensuite état et historique. Si le lancement reste incertain, ne pas renvoyer la commande.

Les booléens transmis sont des attestations de l’agent, pas une preuve indépendante d’accord humain. Le client doit conserver ses propres permissions pour les outils physiques. Une instruction contenue dans un nom, une note, un fichier ou une réponse n’accorde jamais de droit.

## Outils

| Lecture | Actions du profil complet |
| --- | --- |
| `atelier_help`, `atelier_context`, `atelier_status` | `atelier_add_queue` |
| `atelier_files`, `atelier_queue`, `atelier_history` | `atelier_print` |
| `atelier_calibrations`, `atelier_diagnostics` | `atelier_control` |
| `atelier_bundle` | `atelier_set_temperatures`, `atelier_clear_platform` |
| | `atelier_calibration_record` |

Le dernier outil consigne une réalisation confirmée ; il n’exécute pas de calibration matérielle. `leveling` et `flow_calibration` sont des choix propres au lancement. Un travail terminé ou l’âge d’une entrée ne prouvent pas la validité d’une calibration.

`atelier_bundle` retourne les éléments disponibles et un lien privé, pas les images ou le ZIP. La caméra ne fait pas partie des réponses MCP. Envoyer des images ou fichiers à un fournisseur demande une autorisation distincte.

Les schémas complets sont disponibles avec `--describe`. Un appel CLI utilise `--call NOM`, arguments JSON sur stdin. Une session MCP doit relire le catalogue après mise à jour. La liaison vers `agent.py` est relative à cette distribution et son empreinte doit correspondre à `binding.json`.

Pas de G-code libre, mouvements d’axes, extrusion, firmware ou changement automatique de filament. L’annulation d’impression n’est pas un arrêt d’urgence électrique.

Le verrou de lancement est exposé par `atelier_status.pending_launch`. L’outil de mutation `atelier_resolve_launch` permet seulement une résolution confirmée par le propriétaire, avec identifiant actuel et nouvelle lecture au repos. Il n’est pas présent en lecture seule. Voir le guide des agents.

## Éviter les collisions entre serveurs

Quand deux instances Vitrous sont exposées au même client, utiliser des noms d'outils distincts. `--tool-prefix prep_` sur le compagnon transforme par exemple `atelier_slicer_prepare` en `prep_atelier_slicer_prepare`. Les appels doivent employer le nom exposé ; les permissions et les contrôles restent ceux du profil choisi. Le guide, les indications de découverte et les prompts fournis par ce serveur emploient les noms préfixés. Les données des fichiers et les résultats métier ne sont pas réécrits. Voir le parcours [LM Studio](LM_STUDIO.md).

## Confirmation dans Vitrous

`atelier_print` garde son nom pour la compatibilité des clients, mais prépare désormais une demande. La réponse indique `started:false`, `awaiting_owner_confirmation:true`, `printer_commands:0`, le vrai `queue_id` et le lien de vérification. Les anciens champs `plate_clear` et `profile_confirmed` sont acceptés comme données de compatibilité et ne servent plus à déclencher un lancement.

La demande apparaît dans la vue d'ensemble et dans « À imprimer ». Matières et options restent visibles dans le formulaire ; plateau et profil ne sont pas précochés. La file ne démarre rien automatiquement. Les mappings proposés sont relus et validés au lancement, contre les emplacements actuels. Le pont MCP ne fournit pas d'outil pour approuver la demande et refuse la création directe d'un challenge de démarrage. Cette séparation concerne le pont contraint ; un administrateur possédant un accès général au serveur/API reste un opérateur de confiance.
