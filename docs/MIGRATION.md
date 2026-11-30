# Migrer une installation existante



Ne pas remplacer le service pendant une impression, un transfert, un lancement incertain ou un timelapse actif. Attendre un repos stable et préparer un retour arrière avant la bascule.



## Conserver les données



Le dossier de données privé contient la bibliothèque (`files`), `atelier.sqlite`, les `timelapses`, les mesures sous `replay`, les archives `cad` / `print-preparations` et la configuration sous `config`. Conserver le dossier entier. Les fichiers de configuration contiennent des secrets : ils restent hors de Git, des journaux et des conversations.



Sauvegarder les bases SQLite avec l’API de sauvegarde SQLite, pas en copiant seulement le fichier principal d’une base ouverte. Copier aussi les fichiers et vérifier leurs empreintes. Tester la nouvelle version sur une copie isolée, sans démarrer de surveillance imprimante ni d’envoi de notifications depuis cette copie.



Au repos, sauvegarder à nouveau, arrêter le seul ancien service et raccorder Vitrous au volume conservé. Vérifier le compte qui possède les données : le conteneur doit pouvoir les lire et écrire sans rendre la configuration publique. Garder les limites de ressources et l’accès privé de l’installation.



## Intégrations



Une adresse distante configurée active l’authentification de Vitrous. Les navigateurs doivent se connecter ; les collecteurs internes doivent utiliser le jeton conservé dans les données privées sans l’afficher. Le MCP peut lire ce jeton sur son hôte, sans le transmettre au modèle.



Pour un widget sur une autre origine HTTPS, renseigner `ATELIER_EMBED_ORIGIN`, conserver le contrôle d’origine et vérifier les messages `print-overview` et `print-visibility`. Après la connexion initiale à Vitrous, recharger le tableau de bord. Vérifier caméra, affichage pendant une impression et reprise lorsque le widget redevient visible.



Contrôler ensuite bibliothèque, historique, galerie, export vidéo, mesures, notifications et file. Les filaments détectés viennent de la machine ; une affectation de tranchage hors ligne ne prouve pas un chargement physique. Un lancement reste une action séparée après demande et confirmations actuelles.



## Retour arrière et limites



Conserver l’ancien logiciel, sa configuration de service et les sauvegardes vérifiées. Revenir à l’ancien service seulement au repos. Préserver les nouvelles données ; ne pas écraser la base courante par une sauvegarde antérieure après de nouvelles impressions ou de nouveaux imports. Si le schéma a changé, vérifier sa compatibilité avant retour arrière.



Le chargement d’une base existante a été vérifié sur une copie : les lignes existantes et mesures restent identiques, avec ajout d’une table vide de verrouillage. Cette vérification ne certifie pas toutes les anciennes versions ou installations. Le moteur de tranchage externe et les fonctions physiques demandent leurs propres validations.


## Demandes MCP à confirmer dans l'interface

Après cette mise à jour, `atelier_print` ne lance plus directement. Il crée une demande persistante dans la file, avec les mappings et les options de calibration, et retourne son lien privé. Les clients doivent reconnaître `awaiting_owner_confirmation:true` et `started:false`, donner le lien au propriétaire, puis suivre l'état après son clic dans Vitrous. Reconnecter les serveurs MCP pour relire le contrat. Aucun argument supplémentaire ne réactive l'ancien envoi direct.

La migration ajoute la table `owner_print_requests`. Les anciennes lignes, fichiers, captures, clés et options de lancement ne sont pas remplacés. Le retour arrière logiciel ne restaure pas une ancienne base par-dessus de nouvelles données. Revenir à un ancien pont restaure aussi son ancienne limite de confiance : les attestations du modèle pouvaient déclencher directement.
