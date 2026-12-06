# Matchs du week-end de la VGA Saint-Maur

Page qui résume les matchs du week-end (vendredi au dimanche) de toutes les équipes du club de basket VGA Saint-Maur, avec les données de l'API FFBB (client de référence : [nickdesi/ffbb-data-client](https://github.com/nickdesi/ffbb-data-client)).

- `generate.py` récupère les rencontres et écrit `site/index.html` et `site/matchs.json`. Le lundi et le mardi : week-end passé ; à partir du mercredi : week-end à venir.
- `template.html` est la mise en page.
- `.github/workflows/weekend.yml` régénère et publie la page sur GitHub Pages le vendredi soir, toutes les 2 h le samedi et le dimanche, et le lundi matin. Lancement manuel : onglet Actions, « Matchs du week-end », Run workflow.

En local : `python generate.py` (vraies données) ou `python generate.py --sample` (données d'exemple).

Si le club n'est pas trouvé automatiquement, ajouter la variable de dépôt `FFBB_CLUB_ID` (Settings, Secrets and variables, Actions, Variables).
