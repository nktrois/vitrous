# Architecture

```mermaid
flowchart LR
  B[Navigateur privé] --> S[Serveur HTTP local]
  C[Client IA compatible] --> M[MCP stdio]
  M --> S
  S --> P[Imprimante Flashforge en LAN]
  S --> D[Volume privé : SQLite et fichiers]
  S --> N[ntfy local facultatif]
  S --> O[Ollama local facultatif]
  S --> A[Modèle de l’assistant, facultatif, réseau privé]
```

`server.py` sert l’interface, contrôle les requêtes et coordonne la machine. `printer.py` contient le protocole LAN, avec découverte ciblée et caméra. `storage.py` et `library.py` gèrent bibliothèque, file et historique. `media.py` partage la caméra et enregistre les images ; `replay.py` conserve les mesures. `calibration.py`, `diagnostics.py` et `dossiers.py` ajoutent le carnet, le suivi de santé et les exports.

`agent.py` appelle uniquement une liste fixe d’API locales. `agents/server.py` expose le contrat MCP, les ressources et les prompts, avec profil de lecture seule et liaison vérifiée. Ni shell libre ni chemin de fichier arbitraire dans les outils de pilotage.

`chat.py` relie l’assistant intégré à un modèle du réseau privé. Il lit par la même passerelle que le MCP ; ses actions deviennent des cartes que seul un clic dans l’interface exécute. Voir [ASSISTANT.md](ASSISTANT.md).

Les contrôles de lancement restent côté serveur : fichier approprié, état récent, associations, challenge temporaire et confirmation de plateau. L’interface humaine et l’agent n’ont pas deux logiques de commande différentes.

Le moteur de tranchage n’est pas embarqué. Le compagnon MCP (`preparation.py`, `preparation_base.py`, `preparation_core`) utilise un OrcaSlicer externe à empreinte vérifiée. Il produit source, recette, fichier tranché et contrôle. `preparation_import.py` recalcule la validation côté serveur et archive les fichiers, puis enregistre le vrai identifiant de bibliothèque sans lancer la machine. Un compagnon sur PC peut alimenter l’application Docker sur NAS par son adresse privée HTTPS. Voir [PREPARATION.md](PREPARATION.md).

Une seule imprimante est gérée dans cette version. Les états inconnus restent inconnus. Les mesures sont celles des sondes machine ; aucun modèle thermique validé de la pièce n’est fourni.
