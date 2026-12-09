# Coupes : exploration de l'API FFBB (onglet « Coupes »)

Relevé le 10 décembre 2026, club 11823 (VGA Saint-Maur), saison 2026-2027, avec les jetons publics de `generate.connect()`.
Les données brutes sont dans [`coupes-exploration.json`](coupes-exploration.json) : les rencontres de coupe de la VGA et la chaîne des tours de chaque coupe.

## 1. Rencontres de coupe de la VGA

Requête : `items/ffbbserver_rencontres`, avec le filtre `date_rencontre` entre le 2026-08-01 et le 2027-07-01 et `idOrganismeEquipe1|2 = 11823`.
Sur les 311 rencontres de la saison, 19 sont des rencontres de coupe.

- **Repérer une coupe :** le champ fiable est `competitionId.typeCompetition = "COUPE"`.
  - Ce champ est aussi à `COUPE` pour « ACCESSION REGION U13F » (code `AR13F`), qui est une phase 2 de championnat dérivée du brassage U13F. Il faut l'exclure, par exemple avec `type_competition(nom).cle != "championnat"` ou avec le code `AR*`.
- **Catégorie et sexe :** ils sont directement disponibles dans `competitionId.categorie.code` (U11, U13, U15, U18, U21, SE) et `competitionId.sexe` (M ou F). Pas besoin de les déduire du nom.
- **Champs utiles d'une rencontre :**
  - `id`, `date_rencontre`, `horaire`, `nomEquipe1|2`, `resultatEquipe1|2` (texte), `joue`, `validee`, `remise` ;
  - `forfaitEquipe1|2`, `defautEquipe1|2`, `penaliteEquipe1|2`, `etat`, `status` ;
  - `idEngagementEquipe1|2`, `idOrganismeEquipe1|2`, `idPoule`, `url_competition`.

## 2. Tours de chaque coupe

- **Chaque tour est une compétition à part entière**, et non une poule d'une même compétition. Par exemple, « CVM U18M 16EME FINALE » (`U18M16`) puis « CVM U18M 8EME FINALE » (`U18M8`). Chaque tour n'a qu'une seule poule, « Poule A ».
- **Chaîner les tours** (collection `items/ffbbserver_competitions/{id}`) :
  - `idCompetitionPere` : le tour précédent (null pour le premier tour) ;
  - `competition_origine` et `competition_origine_nom` : le premier tour de la coupe, que l'on peut utiliser comme clé de la coupe ;
  - `competition_origine_niveau` : 1 pour le premier tour, 2 pour le suivant, etc. ;
  - `phase_code` : `1/16`, `1/8`… pour la CVM, `T1`, `T2`… pour la Coupe de France ;
  - pour trouver le tour suivant : `ffbbserver_competitions?filter[idCompetitionPere][_eq]=<id>`.
- **Tours futurs :**
  - **CVM** : le dernier tour créé est le 8e de finale, qui se joue en ce moment. Les quarts n'existent pas encore dans l'API : aucune compétition n'a un 8e comme père. Le tour suivant est donc créé après le tirage.
  - **Coupe de France et Trophée Coupe de France** : tous les tours régionaux sont déjà créés à l'avance, avec leurs rencontres. Par exemple TCSM-1 à TCSM-6 (19, 16, 8, 4, 2 puis 1 rencontre), TCSF-1 à 5, CFU18M-1 à 3, CFU18F-1 à 4.

## 3. Équipe éliminée ou encore en lice

- **Éliminée :** une rencontre avec `joue = true` et un score inférieur à celui de l'adversaire. Il n'y a pas de match nul en coupe.
- **Forfait :** les champs `forfaitEquipe1|2` passent à `true`, et le score est inscrit à 20-0 ou 0-20, avec `joue = true`. Exemples relevés ailleurs dans les coupes FFBB : « U.S. COLOMIERS BASKET 0 - 20 AS TOURNEFEUILLE », avec `forfaitEquipe1 = true`. Il existe aussi `defautEquipe1|2` (défaut) et `penaliteEquipe1|2`. Aucune rencontre VGA n'est concernée cette saison.
- **Exempt :** la rencontre n'a qu'une équipe (`nomEquipe1` ou `nomEquipe2` vide), par exemple deux exempts dans U13F8 et un dans U15F8 et U18F8. L'équipe exemptée passe au tour suivant.
- **Entrée directe à un tour :** plusieurs équipes VGA n'ont pas joué le tour précédent. Elles sont absentes des 16es U21M, U15F et Senior M (aucun engagement VGA dans la poule) et apparaissent directement en 8e. Même cas en Coupe de France : la VGA U18F commence au 2e tour régional.
- **Match à date non fixée :** « CVM SENIOR M 8EME FINALE » L'Haÿ-les-Roses – VGA est daté du 2026-11-21T00:00:00 avec `joue = false`. Les 4 rencontres de ce jour sont toutes à 00:00 et non jouées, alors que deux autres se jouent le 19/12 et le 12/01. C'est une date provisoire : l'heure 00:00 signifie « à fixer ». Il ne faut pas l'afficher comme « Reporté », ni compter l'équipe comme éliminée.

## 4. Relier les matchs d'une même équipe d'un tour à l'autre

- **L'identifiant d'engagement change à chaque tour**, puisque chaque tour est une compétition distincte. Par exemple, la VGA U18M 2 est `200000005386333` en 16e et `200000005430026` en 8e. On ne peut donc pas s'en servir pour suivre une équipe d'un tour à l'autre.
- **Clé conseillée pour une équipe de coupe :** `competition_origine` (la coupe) combinée avec l'équipe VGA. Comme le club n'engage qu'une seule équipe par catégorie et par sexe dans chaque coupe, la coupe suffit en pratique. On peut garder `categorie.code` et `sexe` pour l'affichage.
- **Le nom d'équipe ne suffit pas :** il peut changer de suffixe. La VGA U15F est « VIE AU GRAND AIR SAINT MAUR - 2 » en CVM. Si besoin, l'engagement (`items/ffbbserver_engagements/{id}`) donne `numeroEquipe`.
  - Attention : cette fiche contient aussi des coordonnées personnelles (correspondant, téléphone, e-mail). Il ne faut demander que les champs `id`, `idOrganisme`, `numeroEquipe` et `idCompetition`.

## Situation au 10 décembre 2026

**Coupe du Val-de-Marne : 11 équipes engagées, 10 encore en lice**

| Équipe | Parcours | Prochain match |
|---|---|---|
| U11M | 16e : perdu à Charenton, 9-78 | Éliminée |
| U13M | 16e : gagné à Bry, 79-24 | 8e : VGA – Ivry, 12/12 |
| U15M | 16e : gagné contre New Towns Kings, 61-56 | 8e : à Arcueil, 12/12 |
| U18M (équipe 2) | 16e : gagné contre Vitry, 93-41 | 8e : à VSG, 13/12 |
| U21M | Entrée directe en 8e | 8e : VGA – Charenton 2, 12/12 |
| Senior M | Entrée directe en 8e | 8e : à L'Haÿ-les-Roses, date à fixer |
| U11F | Entrée directe en 8e | 8e : à Vincennes, 12/12 |
| U13F | Entrée directe en 8e | 8e : VGA – Val de Bièvre/Fresnes, 12/12 |
| U15F (équipe 2) | Entrée directe en 8e | 8e : à Plessis-Trévise, 12/12 |
| U18F (équipe 2) | Entrée directe en 8e | 8e : VGA – Maisons-Alfort, 13/12 |
| Senior F | Entrée directe en 8e | 8e : à Créteil, 13/12 |

**Coupe de France et Trophée Coupe de France : 4 équipes engagées, aucune encore en lice**

| Équipe | Parcours |
|---|---|
| U18M | T1 : gagné au CTC Centre Essonne, 76-73. T2 : perdu contre Boulogne-Billancourt, 68-109 |
| U18F | T2 (entrée directe) : perdu à Paris Rive Gauche, 59-76 |
| Trophée Seniors M | T2 : perdu à Malakoff, 56-61 |
| Trophée Seniors F | T2 : perdu contre le Stade Français, 57-84 |

**Coupe régionale :** aucune rencontre VGA cette saison. Dans l'API, la Coupe de France jeunes apparaît sous forme de « Tours Régionaux ».
