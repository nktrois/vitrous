# Modèle local dans LM Studio

[English](en/LM_STUDIO.md) · Français

Le modèle se choisit **dans LM Studio**. Vitrous expose les outils par MCP ; il ne force ni une famille, ni une quantification, ni un fournisseur cloud. Le modèle choisi doit savoir appeler des outils de manière exploitable. La présence d’un modèle dans LM Studio ne prouve pas que cette fonction marche correctement.

## Raccordement initial en lecture seule

LM Studio peut héberger des serveurs MCP locaux ou distants. Dans l’app, ouvrir **Program → Install → Edit mcp.json**, puis fusionner l’entrée `vitrous` dans `mcpServers`. Ne pas remplacer les autres entrées.

- Si Vitrous tourne sur le même ordinateur : adapter [lmstudio-local.json](../app/agents/examples/lmstudio-local.json). Remplacer le chemin d’exemple par le chemin absolu réel de `app/agents/server.py`. L’exemple appelle `py -3`, le lanceur installé par python.org sous Windows : la commande `python3` y renvoie souvent vers l’alias du Microsoft Store et le serveur MCP ne démarre pas. Sur Linux/macOS, remplacer `py` et `-3` par `python3` et utiliser le chemin du même fichier dans son installation.
- Si Vitrous tourne sur un serveur : adapter [lmstudio-ssh.json](../app/agents/examples/lmstudio-ssh.json). `printer-host` représente un alias SSH privé déjà configuré et autorisé. Le chemin distant doit correspondre à la copie portable effectivement installée. Cet exemple ne correspond pas automatiquement à une installation personnelle préexistante.
- Si Vitrous tourne dans Docker sur un serveur, LM Studio restant sur le PC : adapter [lmstudio-ssh-docker.json](../app/agents/examples/lmstudio-ssh-docker.json). Le pont MCP s’exécute dans le conteneur, qui partage le réseau de l’hôte et joint donc l’API loopback. Le compte SSH doit pouvoir lancer `docker compose exec` ; ce droit équivaut à un accès administrateur au serveur, à réserver à une clé dédiée.
- Pour Docker sur le même ordinateur, reprendre [mcp-docker.json](../app/agents/examples/mcp-docker.json), avec le chemin réel du Compose. Les droits Docker sont ceux de l’opérateur ; ne pas donner un accès général à un agent pour les obtenir.

Le serveur Python doit pouvoir joindre l’API loopback de Vitrous. Un port personnalisé implique la même configuration pour le serveur MCP ; voir [configuration](CONFIGURATION.md). Conserver `--read-only` pour les premiers essais. Aucun code LAN, QR code ou jeton de l’imprimante dans `mcp.json`.

La présence dans `mcp.json` ne signifie pas que l'intégration est activée dans le chat. Vérifier les interrupteurs du panneau **Integrations** de la conversation et les outils disponibles. Avec deux serveurs, nommer clairement le contrôle et la préparation. Pour un contrôle avant lancement, sélectionner le serveur de contrôle en lecture seule ; le compagnon de préparation ne peut pas remplacer `atelier_status` de cette installation.

Choisir ensuite son modèle local dans LM Studio et lui demander :

> Utilise uniquement les outils Vitrous en lecture seule. Commence par atelier_help, puis atelier_context et atelier_files. Présente l’état réel et l’âge des relevés. Ne commande pas l’imprimante.

Vérifier les appels réellement exécutés et leurs résultats, pas seulement ce que le modèle raconte. Ce raccordement stdio ne nécessite pas d’ouvrir l’API HTTP de LM Studio sur le réseau. Aucun téléchargement ou chargement de modèle n’est effectué par Vitrous.

## Préparer sans commander l’imprimante

Remplacer `--read-only` par `--preparation-only` dans les arguments du MCP, puis reconnecter le serveur. Ce profil autorise les cinq outils de tranchage, sans lancement, chauffe, pause, annulation ni modification de file. Pour une préparation vers la même installation, il conserve les outils de lecture locaux. Si le compagnon publie vers un autre serveur, il expose le guide, la bibliothèque distante et le tranchage ; l'état et les bobines doivent être lus sur le serveur de contrôle distinct. `atelier_help.remote_companion` permet d'identifier ce cas.

Pour un 3MF déjà tranché et publié, utiliser son identifiant dans la bibliothèque du serveur de contrôle. `atelier_slicer_stage` attend une source non tranchée ; son refus d'un fichier déjà prêt ne prouve pas un échec de l'import. Ne reprendre la source et le tranchage que si les réglages doivent être changés à la demande de l'utilisateur.

Le tranchage peut se faire hors ligne, à partir d’une matière cible et d’un emplacement prévu approuvés par l’utilisateur. Le modèle ne doit pas présenter cet emplacement comme détecté. Une fois l’imprimante reliée, lire `atelier_context.status.state.slots` et demander seulement les informations manquantes.

Le 29 novembre 2026, `qwen/qwen3-coder-30b` a mené toute la chaîne : lecture de la bibliothèque d’un serveur, tranchage sur le PC en ASA avec supports arborescents, publication du 3MF contrôlé, lancement à la demande du propriétaire et suivi jusqu’à la fin (185 couches). Le modèle avait supposé le plateau libre sans le demander : depuis, un lancement demandé par une IA attend la confirmation du propriétaire dans Vitrous. Le 30 novembre, le même modèle a tranché et demandé des impressions multimatériaux, lancées seulement après cette confirmation ([compte rendu](essais/multimateriaux-et-vigie-2026-11-30.md)). Cet essai ne qualifie pas les autres modèles ou quantifications. Voir [le compte rendu](essais/lm-studio-qwen3-coder-30b-2026-11-29.md).

Le [compte rendu détaillé du 29 novembre](essais/lm-studio-qwen3-coder-30b-2026-11-29.md) consigne aussi les échecs : appels répétés après publication, choix de supports non demandé, puis serveur de contrôle désactivé dans une relance. Le modèle n'a pas respecté la consigne d'arrêt lorsque l'outil attendu manquait. Le parcours complet, jusqu'à l'impression terminée, a ensuite réussi.

## Deux connexions Vitrous dans le même chat

Le serveur de contrôle et le compagnon publient des noms d'outils communs. Avec LM Studio 0.4.29 et le moteur du modèle essayé, leur activation simultanée a produit une erreur HTTP 500 : `trigger rules tool-calls-0 and tool-calls-21 must not share a start`. Les doublons de catalogue ont été identifiés ; le [compte rendu](essais/lm-studio-qwen3-coder-30b-2026-11-29.md) distingue ce problème du serveur désactivé et des répétitions du modèle.

Pour les utiliser ensemble, garder les noms habituels sur le contrôle et ajouter **`--tool-prefix prep_`** aux arguments du compagnon. L'[exemple de préparation](../app/agents/examples/preparation-local.json) le fait déjà. Reconnecter le compagnon pour relire son catalogue, puis vérifier que les deux intégrations sont sélectionnées dans le chat. Le contrôle conserve `atelier_status` et `atelier_files` ; le PC expose `prep_atelier_slicer_stage`, `prep_atelier_slicer_prepare`, `prep_atelier_slicer_publish`, etc. Le guide et les indications du compagnon reflètent ces noms.

Le préfixe change seulement les noms exposés au client. Il ne donne aucun droit supplémentaire et ne remplace pas `--read-only` ou `--preparation-only`. Le NAS n'a pas besoin d'être redéployé pour préfixer le compagnon PC. Sans préfixe, les anciens clients à un seul serveur conservent leurs noms.

## Pilotage

Le profil complet s’obtient en retirant `--read-only`, une fois la lecture satisfaisante ; voir [la sécurité](../SECURITY.md). LM Studio permet de confirmer les appels d’outils ; conserver une confirmation par action physique. Une préparation, une réponse du modèle ou un choix de fichier ne confirme pas le plateau.

Le modèle doit demander une seule commande puis relire l’état. Il ne doit pas répéter un lancement incertain. Le verrou serveur empêche une nouvelle tentative tant que le lancement reste incertain. Sa résolution nécessite une vérification du propriétaire, un identifiant actuel et une machine au repos ; ce n’est pas une autorisation de relance automatique.

Un appel `atelier_print` prépare une demande à confirmer dans Vitrous ; il ne lance plus la machine. Le modèle doit fournir son lien privé `approval_url`, puis attendre la vérification et le clic du propriétaire. Ne pas donner au modèle un navigateur pour cocher ces confirmations à sa place. Après une mise à jour de ce parcours, reconnecter les deux serveurs pour relire leurs descriptions.

## Images et limites

Le pont MCP ne renvoie aucune image caméra au modèle. Un modèle textuel capable d’appeler les outils peut donc consulter et piloter sans vision. L’analyse d’images de Vitrous est une brique distincte : Ollama sur le serveur, ou un worker sur le PC qui interroge un modèle de vision chargé dans LM Studio (voir [la configuration](CONFIGURATION.md)). Elle ne commande jamais l’imprimante.

Les exemples et le protocole stdio sont testés sur données synthétiques ; lecture, préparation, lancement et suivi ont aussi été essayés dans LM Studio avec un modèle chargé, sur une vraie imprimante. Le nouveau lancement avec confirmation dans Vitrous reste à essayer sur une impression réelle. Vitrous ne choisit ni ne charge automatiquement le modèle.

Sources officielles consultées le 28 novembre 2026 : [MCP dans LM Studio](https://lmstudio.ai/docs/app/mcp), [stdio et confirmations d’outils](https://lmstudio.ai/blog/lmstudio-v0.3.17). L’utilisation de MCP via l’API HTTP de LM Studio est un autre parcours, décrit dans [sa documentation](https://lmstudio.ai/docs/developer/core/mcp) ; elle n’est pas nécessaire au raccordement décrit ici.
