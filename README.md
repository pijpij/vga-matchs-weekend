# Matchs du week-end de la VGA Saint-Maur

Page qui résume les matchs du week-end (vendredi au dimanche) de toutes les équipes du club de basket VGA Saint-Maur, avec les données de l'API FFBB (client de référence : [nickdesi/ffbb-data-client](https://github.com/nickdesi/ffbb-data-client)). Du lundi au vendredi, l'onglet « Résultats » montre les résultats du week-end passé ; il bascule sur le nouveau week-end à minuit dans la nuit du vendredi au samedi.

## Fichiers

- `generate.py` : récupère les rencontres et écrit `index.html` et `matchs.json`.
- `template.html` : la mise en page.
- `lambda_handler.py` : version AWS Lambda, dépose la page dans S3.
- `template.yaml` : infrastructure AWS (SAM) : bucket S3 privé, CloudFront (HTTPS), Lambda, planifications.

## Onglet « Bilan »

Bilan des équipes à la fin des brassages (jeunes) et à mi-saison (seniors), deux fois par saison. Les chiffres viennent de la FFBB, les textes (division obtenue, parcours, avis) sont rédigés à la main :

1. `python outils/bilan_donnees.py` (machine qui joint l'API FFBB) : écrit `data/bilan-brut.json`.
2. Compléter `data/bilan-textes.json` (une entrée par poule VGA, clé = identifiant de poule).
3. `python outils/bilan_construire.py` : écrit `bilan.json`, que `generate.py` injecte dans la page.

## Base des résultats (onglets « Équipes » et « Club »)

Chaque passage de la Lambda copie les matchs et les classements dans une table DynamoDB (`stockage.py`) ; le lundi à 8 h, toute la saison est relue à la FFBB (`synchro.py`). Une seconde Lambda (`api_handler.py`) sert l'API en lecture sous `/api/` (même adresse CloudFront) : `/api/saisons`, `/api/equipes`, `/api/equipes/<clé>`, `/api/poules/<id>/classements`, `/api/stats` (paramètre `?saison=2026-2027`, sinon la saison en cours). Les saisons ne sont jamais effacées, et la table est conservée même si la pile est supprimée.

Rattrapage de la saison (sur une machine qui joint l'API FFBB, après le déploiement) :
```bash
python synchro.py --profile vga-match
```

Tests : `python -m pytest tests` (base simulée, `pip install boto3 moto pytest`).

## Déploiement sur AWS (depuis CloudShell, rien à installer)

1. Ouvrir **CloudShell** dans la console AWS, dans la région voulue (par exemple `eu-west-3`, Paris).
2. Lancer :
   ```bash
   git clone https://github.com/pijpij/vga-matchs-weekend && cd vga-matchs-weekend
   sam build && sam deploy --guided
   ```
   Répondre : nom de pile `vga-matchs`, laisser `ClubId` vide (le club est retrouvé par son code FFBB IDF0094032), puis accepter les valeurs proposées.
   Si le dépôt est privé, `git clone` demande un identifiant GitHub et un jeton d'accès à la place du mot de passe.
3. Générer la page tout de suite (sinon elle apparaît au prochain créneau) :
   ```bash
   aws lambda invoke --function-name "$(aws cloudformation describe-stacks --stack-name vga-matchs --query "Stacks[0].Outputs[?OutputKey=='FunctionName'].OutputValue" --output text)" /dev/stdout
   ```
4. L'adresse de la page est la sortie `PageUrl` de la pile (CloudFront met environ 5 minutes à s'activer).

Mises à jour automatiques (heure de Paris) : vendredi 18 h, samedi 0 h 05 (bascule des onglets), samedi et dimanche toutes les 2 h de 10 h à 22 h, lundi et mercredi 8 h.

Coût attendu : quelques centimes par mois au plus (une soixantaine d'exécutions Lambda par mois, quelques Ko dans S3, trafic CloudFront minime, quelques milliers d'écritures DynamoDB à la demande et quelques Mo stockés, sauvegarde continue comprise).

## Si ça ne marche pas

- Journaux : CloudWatch, groupe `/aws/lambda/<nom de la fonction>`.
- « Club VGA introuvable » : le message liste les clubs candidats ; redéployer avec `sam deploy --parameter-overrides ClubId=<id>`.

## En local

`python generate.py --out site/index.html` (vraies données) ou `python generate.py --sample --out site/index.html` (données d'exemple).
