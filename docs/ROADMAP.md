# État et suite

## Présent

Application web, pilote LAN Flashforge (Creator 5 Pro vérifiée ; Adventurer 5M, 5M Pro et AD5X en surveillance), bibliothèque, file et historique, relais caméra, timelapses, relecture des trajets avec relevés machine, carnet de calibrations, diagnostic, dossiers ZIP, widget, ntfy et vision locale facultatifs (Ollama sur le serveur ou worker LM Studio sur un PC), jeton d’accès, serveur MCP stdio avec exemples pour Claude Desktop, Claude Code, Codex, Antigravity, Gemini CLI, LM Studio et ollmcp. Lanceur Windows natif et installation Docker Linux, en service sur un serveur domestique. Chaîne complète vérifiée avec un modèle local : tranchage sur PC, publication vers le serveur, lancement et suivi jusqu’à une impression terminée.

## Fait le 30 novembre 2026

- Lancement avec confirmation du propriétaire dans Vitrous, utilisé sur trois vraies impressions, dont une figurine en quatre matières.
- Worker de vision PC relié au serveur pendant ces impressions, avec alertes sur le téléphone ; détails et limites dans le [compte rendu](essais/multimateriaux-et-vigie-2026-11-30.md).
- Dépôt public créé à partir d’un export propre, sans l’historique de travail.

## Pistes, sans calendrier

La v0.3.0 est la version finale prévue : la suite se limitera à des corrections. Ces points restent ouverts pour qui voudrait les reprendre.

- Évaluer la vision sur une série d’incidents réels, et capturer les images quand la tête ne cache pas la pièce.
- Rejouer le parcours Docker standard sur une machine vierge (`docker compose up`, santé, jeton, redémarrage). Tester ollmcp.
- Relever sur l’écran de la Creator 5 Pro le chemin exact des menus réseau (adresse IP, mode LAN only, code) pour la page Connexion.

## Ensuite

- Faire vérifier les Adventurer 5M, 5M Pro et AD5X sur de vraies machines, puis les passer en « vérifié » dans `app/machines.py`.
- Étendre les essais des traductions anglais/français sur les parcours réels.
- Étendre et qualifier les recettes du compagnon de préparation sur d’autres modèles ; vérifier l’installation du moteur externe sur Linux. Le parcours Creator 5 Pro et ses contrôles sont décrits dans [PREPARATION.md](PREPARATION.md).
- Intégration de métriques documentée (l’API numérique existe déjà).
- D’autres familles d’imprimantes demanderaient chacune un pilote et des essais ; l’interface et le MCP n’auraient pas à changer.
