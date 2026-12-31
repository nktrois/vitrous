# Configuration

Les préfixes `ATELIER_` et `atelier_*` sont conservés dans cette première extraction pour garder le contrat des outils existants. Le nom de l’application est Vitrous.

| Variable | Valeur par défaut | Rôle |
| --- | --- | --- |
| `ATELIER_DATA` | `data` en natif, `/data` dans l’image | Espace privé de l’application |
| `ATELIER_PORT` | `8771` | Port d’écoute sur loopback |
| `ATELIER_PUBLIC_URL` | `http://localhost:8771` | Adresse du navigateur, hôte accepté et lien des notifications |
| `ATELIER_ALLOWED_HOSTS` | vide | Noms supplémentaires séparés par des virgules, sans port |
| `ATELIER_EMBED_ORIGIN` | vide | Origine exacte du tableau de bord qui intègre le widget |
| `ATELIER_API_URL` | loopback, port de l’app | Point d’accès MCP local ; en natif seulement |
| `ATELIER_NTFY_URL` | `http://127.0.0.1:2586` | Racine de ntfy local facultatif |
| `ATELIER_OLLAMA_URL` | `http://127.0.0.1:11434` | Racine d’Ollama local facultatif |
| `ATELIER_OLLAMA_EXCLUDE` | vide | Noms de modèles locaux à exclure, séparés par des virgules |
| `ATELIER_CHAT_URL` | vide | Racine du serveur de modèle pour l’assistant intégré, par exemple `http://10.42.7.21:1234`. Réseau privé uniquement ; le choix fait dans Automatisations le remplace |
| `ATELIER_CHAT_MODEL` | vide | Modèle proposé par défaut ; sinon, celui déjà chargé dans LM Studio |
| `ATELIER_CHAT_KEY` | vide | Jeton du serveur de modèle, s’il en demande un |
| `ATELIER_UNVERIFIED_CONTROL` | vide | `1` autorise les commandes sur un modèle pas encore vérifié (Adventurer 5M, 5M Pro, AD5X) |
| `ATELIER_LANGUAGE` | `fr` | Langue des notifications ntfy envoyées par le serveur : `fr` ou `en`. L’interface, elle, suit le navigateur ou le bouton FR/EN |

Les URL d’API, ntfy et Ollama n’acceptent que loopback, sans chemin, identifiant, requête ou fragment. Elles ne servent pas à raccorder un fournisseur cloud. Les requêtes locales ignorent les proxies de l’environnement et les redirections sont refusées pour les commandes MCP et les services facultatifs.

`ATELIER_PUBLIC_URL` n’ouvre aucun port et ne crée aucune autorisation. L’accès privé et l’authentification éventuelle du proxy restent à la charge de l’installation. Une origine d’intégration autorise l’affichage du widget, pas une action imprimante.

## Modèles pris en charge

Vitrous reconnaît l’imprimante par son identifiant de modèle (PID), lu dans la réponse de découverte puis dans `/detail` :

| Modèle | PID | Buses | Emplacements | Chambre | État |
| --- | --- | --- | --- | --- | --- |
| Creator 5 Pro | 0x29 | 4 | 4 | oui | vérifié sur machine |
| Adventurer 5M | 0x23 | 1 | — | non | surveillance |
| Adventurer 5M Pro | 0x24 | 1 | — | non (pas de sonde remontée) | surveillance |
| AD5X | 0x26 | 1 | 4 (IFS) | non | surveillance |

Les profils sont dans `app/machines.py`. Pour les modèles en surveillance, l’état, la caméra, l’historique, la bibliothèque et l’éclairage fonctionnent ; lancement, pause, reprise, annulation, températures et acquittement du plateau sont refusés avec une explication. Les limites de température de ces modèles (buse 265 °C, plateau 100 °C) reprennent les plages documentées de l’API, pas une fiche constructeur : prudence.

`ATELIER_UNVERIFIED_CONTROL=1` lève ce blocage. Avant de l’activer sur une machine : vérifier que l’état, les températures et les emplacements affichés correspondent à l’écran de l’imprimante, puis essayer une commande à la fois en restant devant elle. Les retours d’essai permettront de passer le modèle en « vérifié » dans `machines.py`.

## Jeton d’accès

Sans jeton, toute personne ou tout programme qui atteint le port de Vitrous peut lire l’état et envoyer des commandes. C’est acceptable sur un poste personnel en loopback, beaucoup moins sur un NAS partagé ou derrière un proxy.

Pour fermer l’API, créer un jeton dans le dossier de données :

```sh
docker compose exec app python3 -B access.py --create    # Docker
py -3 -B app/access.py --create                          # Windows, lanceur natif
```

Le jeton est affiché une seule fois et enregistré dans `config/access-token` (droits 0600). Toutes les routes `/api/` et `/camera/` l’exigent ensuite, sauf `/api/health`. Le navigateur affiche une page d’accès ; après saisie, il reçoit un cookie de session `HttpOnly`, `SameSite=Strict`, valable 30 jours, qui ne contient pas le jeton. Le jeton CSRF reste exigé en plus. Le pont MCP lit le même fichier et envoie `Authorization: Bearer` ; aucune modification de `mcp.json` n’est nécessaire tant qu’il tourne avec les mêmes données (`ATELIER_DATA` dans Docker, dossier du lanceur sur Windows).

Recréer le jeton déconnecte tous les navigateurs. `--remove` revient à l’accès ouvert, `--status` indique l’état. Pour `python3 app/server.py` lancé à la main, ajouter `--data data`.

Widget d’un tableau de bord sur une autre origine (Homepage, par exemple) : déclarer cette origine dans `ATELIER_EMBED_ORIGIN` et servir Vitrous en HTTPS (`ATELIER_PUBLIC_URL` en `https://`). Le cookie de session passe alors en `SameSite=None; Secure` pour être envoyé dans le cadre intégré ; le jeton CSRF, le contrôle d’`Origin` et `frame-ancestors` limité à cette origine restent en place. Sans HTTPS, les navigateurs refusent ce cookie : ouvrir le widget depuis la même origine que l’application.

## Notifications

Installer ntfy séparément. Dans **Automatisations**, renseigner le canal suivi et, si nécessaire, son jeton de publication dans le champ masqué. Le jeton est conservé dans le volume privé, jamais dans les variables d’exemple. L’acceptation du message par le serveur ne prouve pas la réception sur le téléphone. Le réveil iOS nécessite la configuration appropriée de son serveur ntfy.

## Modèle local pour les outils

Le pilotage depuis LM Studio utilise son support MCP natif ; le modèle se choisit dans LM Studio. Ce parcours ne dépend pas d’Ollama. Voir [LM_STUDIO.md](LM_STUDIO.md). La vision décrite ci-dessous reste une intégration distincte.

## Assistant intégré

Installation, utilisation et limites : [ASSISTANT.md](ASSISTANT.md).

## Vision locale facultative

Ollama doit déjà être installé et disposer d’un modèle de vision local compatible, de taille bornée. La liste est vérifiée auprès du service ; aucun modèle n’est téléchargé par l’application. La vision automatique est désactivée par défaut. Son résultat est consultatif : aucun arrêt, lancement, réglage ou validation du plateau n’en découle.

Le champ **Délai maximal · secondes** règle `vision_timeout`, de 30 à 900 s, avec 300 s par défaut. Il est distinct de l'intervalle entre examens. Une seule analyse est exécutée à la fois ; après sa fin, l'intervalle repart avant la prochaine tentative. Le modèle reste déchargé après l'examen pour libérer le serveur. Un CPU lent peut dépasser le délai : cette indisponibilité n'est ni une observation normale ni un diagnostic de la pièce.

Le dernier résultat se lit dans **Vue d'ensemble → Surveillance visuelle**, avec sa date. Une anomalie présumée crée une alerte locale, transmise à ntfy si configuré. Un résultat normal ou incertain ne produit pas d'alerte d'anomalie. En cas d'erreur, l'ancien résultat est retiré pour ne pas le présenter comme une nouvelle analyse. Le texte indique délai dépassé, réponse inexploitable ou service indisponible. Les durées et compteurs renvoyés par Ollama sont conservés avec le dernier résultat ; aucune image n'est incluse dans ces métadonnées.

### Vision sur un PC avec LM Studio

Le fournisseur **PC · LM Studio** utilise un worker sortant et une commande SSH fixe vers `app/agents/server.py --vision-worker` sur l'hôte du serveur. Il n'ouvre aucun port sur le PC ou le serveur. Copier [l'exemple de configuration](../tools/examples/vision-worker-pc.json) hors du dépôt, adapter seulement le transport déjà autorisé et l'adresse loopback de LM Studio, puis lancer :

```sh
python3 -B tools/vision_worker.py --config /CHEMIN/PRIVE/vision-worker.json
```

Le PC doit être éveillé, l'API LM Studio disponible et le modèle de vision choisi déjà chargé. Le worker ne télécharge ni ne charge de modèle, n'active aucune intégration MCP et ne fournit aucun outil de commande au modèle. Quand sa connexion apparaît dans Vitrous, choisir ce fournisseur, son modèle et enregistrer les réglages ; l'automatisation reste facultative. `--once` effectue un échange puis quitte ; `--max-seconds 7200` borne une session. Les chemins privés et la commande de transport restent hors Git.

Le navigateur affiche la dernière observation et le bouton **Observations** ouvre l'historique textuel. Les résultats, erreurs et durées sont associés au travail et inclus dans le dossier exporté. Le worker ne conserve pas les images ; la politique de journalisation de LM Studio est indépendante. Avec le worker du PC, chaque analyse examine une salve de quatre images prises à environ 2,5 s d’intervalle, parce que la tête d’impression cache souvent la pièce sur une image isolée ; si Pillow est installé sur le PC, le worker atténue aussi la dominante de couleur de l’éclairage avant l’envoi. Ce n’est pas une vidéo continue. Sur la Creator 5 Pro, l’angle de la caméra et l’éclairage bleu limitent ce qu’un modèle peut juger : allumer la lumière blanche aide. `check` envoie une alerte à vérifier ; `uncertain` n'est pas une réussite et n'envoie pas d'alerte d'anomalie. Une surveillance indisponible produit un diagnostic séparé pouvant être transmis à ntfy lorsqu'il persiste.

## Widget

Intégrer `/widget.html` depuis l’origine privée de l’application. Si le tableau de bord a une autre origine, la déclarer exactement dans `ATELIER_EMBED_ORIGIN`, puis redémarrer l’app au repos. Les messages utilisent `print-overview` et `print-visibility` ; le second contient `visible: true/false`. Le widget vérifie origine et fenêtre source, et ne lance aucune impression. Sans message de visibilité dans une iframe, la caméra reste en veille ; l’état et le lien vers l’app restent disponibles.
