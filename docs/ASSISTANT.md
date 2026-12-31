# Assistant intégré

[English](en/ASSISTANT.md) · Français

Un panneau de discussion s’affiche à côté de la caméra quand un serveur de modèle est choisi. Le modèle peut tourner sur un autre ordinateur que Vitrous : un petit serveur garde l’application, l’historique et les confirmations, un PC plus puissant fait tourner le modèle.

<p align="center"><img src="images/assistant-dark-fr.png" alt="Panneau de l’assistant à côté de la caméra, avec une carte de confirmation" width="900"></p>

## Installer

1. Sur le PC, charger dans LM Studio ou Ollama un modèle qui sait appeler des outils, avec un contexte d’au moins 32 000 jetons.
2. Démarrer son serveur local et l’autoriser sur le réseau privé (Tailscale de préférence). Sans jeton, tout appareil de ce réseau peut utiliser le modèle.
3. Dans Vitrous, ouvrir **Automatisations**, carte **Assistant** : choisir le logiciel, vérifier l’adresse, puis **Enregistrer et tester**. Aucune adresse n’est fournie d’avance : chaque installation choisit son propre serveur.

`ATELIER_CHAT_URL` donne la même adresse au démarrage, par exemple `http://10.42.7.21:1234` ; le choix fait dans l’interface la remplace.

`ATELIER_CHAT_MODEL` fixe le modèle proposé par défaut ; sinon Vitrous prend celui déjà chargé dans LM Studio. `ATELIER_CHAT_KEY` contient le jeton du serveur de modèle, s’il en demande un.

Une adresse avec un préfixe est acceptée, par exemple `http://10.42.7.21:10100/inference/v1` pour Magnitude ; un `/v1` final est facultatif.

L’adresse doit être locale, privée ou Tailscale : les messages et les données lues ne partent pas vers un service hébergé.

## Utiliser

L’assistant lit l’état, la bibliothèque, la file, l’historique, les calibrations et le diagnostic sans demander. Toute action devient une carte **Confirmer / Refuser** qui affiche la commande exacte. La carte sert une seule fois et expire au bout de cinq minutes. Pause, reprise, arrêt et températures tombent si l’impression en cours a changé. Pour imprimer un STL, l’assistant propose d’abord de le trancher, puis de préparer la demande d’impression. Une demande d’impression passe ensuite par la vérification habituelle du plateau et du profil.

Choisir un modèle non chargé demande à LM Studio de le charger, ce qui peut prendre du temps. La conversation est conservée dans les données de Vitrous jusqu’au bouton **Effacer**.

## Limites

L’assistant ne voit pas la caméra. Il tranche si OrcaSlicer est [configuré](PREPARATION.md) sur l’ordinateur où tourne Vitrous, ou sur un autre ordinateur qui exécute `python3 -B tools/slicer_worker.py --data DOSSIER_DE_PRÉPARATION`, et dans une seule matière par pièce. Ce programme appelle le serveur, n’ouvre aucun port et ne peut rien lancer. Sinon, ou pour plusieurs matières, utiliser le compagnon de préparation depuis un client MCP. Si le PC est éteint, le panneau l’indique et le reste de Vitrous fonctionne normalement. Un modèle peut se tromper dans ses phrases : seules la carte et l’état affiché font foi.

## Modèle sur la même machine que Vitrous

Avec Ollama sur le NAS et le `compose.yaml` fourni (réseau `host`), l’adresse est `http://127.0.0.1:11434`. Si le conteneur a son propre réseau, `127.0.0.1` y désigne le conteneur : utiliser le nom du conteneur Ollama sur un réseau commun, par exemple `http://ollama:11434`, ou `http://host.docker.internal:11434` avec `extra_hosts: ["host.docker.internal:host-gateway"]`.

Vitrous n’affiche que les modèles Ollama qui savent appeler des outils, demande un contexte de 16 384 jetons et garde le modèle 10 minutes en mémoire. Sans carte graphique, une réponse peut prendre plusieurs minutes, surtout la première, quand le modèle se charge ; le panneau affiche le temps écoulé. Pour attendre moins, donner le nom complet du fichier, avec son extension : Vitrous ne fait alors lire que celui-là. Un petit modèle se trompe plus souvent : lire chaque carte avant de confirmer.

Essai du 22 décembre 2026, imprimante et trancheur simulés, `qwen2.5:3b` sur un petit serveur sans carte graphique : état, lumière, demande d’impression, tranchage et fichier absent aboutissent. Compter 2 à 5 minutes pour la première réponse, puis 20 secondes à 2 minutes et demie par demande. Ce modèle répond parfois en anglais.

Le même jour, le même modèle a été relié au vrai trancheur du PC, imprimante toujours simulée. Il a fait trancher une pièce et préparé la demande d’impression en une seule carte, mais il a ensuite seulement ajouté un fichier à la file au lieu de demander son impression, et n’a pas éteint la lumière. **`qwen2.5:3b` ne suffit donc pas pour un usage courant** : il montre que le chat fonctionne sans carte graphique, pas qu’on peut compter sur lui. Quand il se trompe, rien ne part sans confirmation.

Avec Qwen 4 35B (`qwen4-35b-a3b`, quantification Q4_K_M) dans LM Studio sur un PC avec carte graphique, le chat fonctionne bien d’après le propriétaire : une pièce en PETG a été tranchée, demandée depuis le chat puis lancée sur une vraie Creator 5 Pro. Le 31 décembre, une seule phrase a suffi pour faire trancher un STL en PLA et préparer sa demande d’impression, lancée ensuite par le propriétaire. C’est la taille de modèle conseillée si le matériel le permet.
