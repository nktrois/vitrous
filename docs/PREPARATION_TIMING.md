# Préparation et heure de fin estimée

Le temps du trancheur décrit surtout le trajet imprimé. Chauffage, nettoyage des buses et calibrations peuvent ajouter du temps avant les premières couches. Vitrous les sépare de l’impression.

## Sources de l’estimation

Seuls les départs envoyés par cette instance et reliés à leur télémétrie peuvent fournir une mesure de préparation. Une impression découverte en cours ne donne pas une durée de démarrage. La première observation doit précéder les couches déposées, et la fenêtre autour de la première couche doit être suffisamment couverte.

Les mesures sont rapprochées du profil de chauffe, du grade, des buses et du matériel déclaré, des options de calibration et des températures initiales. Le préfixe de slot ajouté par le compagnon ne change pas le grade. Des têtes de même profil peuvent partager une marge prudente ; une calibration de débit reste liée à la tête concernée.

Avec des conditions proches, Vitrous présente une fourchette élargie autour des mesures. Avec un départ plus chaud, une borne haute prudente peut être reprise, sans prétendre connaître séparément le temps de calibration. Un départ plus froid sans référence reste inconnu. Cette fourchette est une marge pratique, pas un intervalle de confiance statistique ; un seul départ ne caractérise pas toute la machine.

## Dans la confirmation

- **Maintenant** : le champ d’heure est masqué. Le propriétaire confirme le départ immédiat ; une préparation inconnue n’empêche pas ce choix.
- **Commencer à une heure précise** : l’heure choisie fixe le départ demandé. La durée totale reste estimée.
- **Viser une heure de fin** : le serveur soustrait le temps du trancheur et la marge de préparation. Sans mesure comparable, choisir une marge entre 0 et 120 minutes ; zéro signifie un choix explicite sans marge.

Une programmation déjà approuvée conserve son instant. Une nouvelle mesure ne la déplace pas silencieusement. La machine et les matières sont revérifiées à l’heure prévue ; un départ dépassé de plus de quinze minutes est abandonné.

Pendant une préparation encore non mesurée, l’accueil ne donne pas une fausse heure de fin. Le temps écoulé inclut la préparation. Après les premières couches, la fin estimée suit le temps restant frais communiqué par la machine ; elle peut évoluer.

## Pour les agents

`atelier_estimate` est en lecture seule. Utiliser le vrai `file_id`, les associations `tool`/`slot` et les options de calibration envisagées. Une marge facultative `preparation_minutes` permet de comparer un budget ; elle ne confirme ni ne programme une impression.

| Champ | Sens |
| --- | --- |
| `slicer_seconds` | Temps d’impression déclaré par le trancheur |
| `preparation_min_seconds`, `preparation_max_seconds` | Fourchette indicative, ou `null` si inconnue |
| `preparation_allowance_seconds` | Marge utilisée pour préparer un horaire |
| `observed_starts` | Nombre de départs comparables retenus |
| `method`, `allowance_source` | Mesures comparables, départ plus chaud, marge choisie ou inconnue |
| `budget_seconds` | Impression plus marge, si disponibles |
| `guaranteed_deadline` | Toujours `false` |

Une estimation ne prouve pas le plateau libre, la compatibilité des matières ou l’accord humain. `atelier_print` conserve sa confirmation propriétaire dans l’interface.
