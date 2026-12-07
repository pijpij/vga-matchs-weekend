# Charte graphique VGA (relevée sur le site officiel)

Source : https://www.vga-fr.org/sections/basket-ball/ (thème WordPress « VGA 2022 » sur Divi), relevé le 7 décembre 2026.
Fichiers lus : `style.min.css`, `style-header-footer-subsite.css`, `style-home-subsite.css`, les styles en ligne de la page, `logo-vga.svg`.

## Couleurs

Variables déclarées par le thème (`:root`) :

| Nom (thème) | Hex | Usage observé |
|---|---|---|
| `--cobalt` | `#172e70` | Couleur principale : titres h1–h6, liens, texte du corps (Divi), bandeau supérieur `#top-header`, fond du pied de page, bloc « Informations pratiques », logo |
| `--navy` | `#02164d` | Bleu nuit : boutons (`.btn-contact` fond navy, texte blanc), fonds de vignettes |
| `--sunflowerYellow` | `#ffce00` | Jaune : boutons du bandeau du haut (« Aides financières », « Faire un don »), icônes de réseaux sociaux, bordure jaune de 15 px autour des sections de contenu, bloc « Inscriptions », accent du logo |
| `--base` | `#f7d52b` | Jaune secondaire (déclaré, peu utilisé) |
| `--brownGrey` | `#a4a4a4` | Gris des textes secondaires |
| — | `#fcdf09` | Jaune des icônes X/TikTok |
| — | `#ffffff` | Fond de page, texte sur fond bleu |
| — | `#f4f1f1` / `#f6f6f6` | Gris très clair des fonds de section (sous-menu Accueil / Actualités / Stages, bloc de présentation) |
| — | `#666666` | Gris des textes courants |
| — | `rgba(0,0,0,.6)` | Texte du menu principal (l'élément actif passe en `#172e70`) |

Logo (`logo-vga.svg`) : uniquement `#172e70` (lettres « VGA », « Saint-Maur ») et `#ffce00` (silhouette et trait).

En résumé : **bleu cobalt `#172e70` + jaune `#ffce00` sur fond blanc**, avec un bleu nuit `#02164d` pour les boutons et des gris clairs pour les fonds de section.

## Polices

- **DINPro** (fichiers auto-hébergés par le thème : Light 300, Regular 400, Medium 500, Bold 700, Black 800) : toute l'interface (menus, titres, textes).
- **Get-Show** (police manuscrite / script, poids 400) : grands titres décoratifs des blocs « Informations pratiques », « Inscriptions », « Contact ».
- Open Sans (Google Fonts) est chargée par Divi, mais elle est peu visible dans la page.

DINPro et Get-Show sont des polices commerciales : elles ne sont pas copiées ici. Équivalents libres possibles (Google Fonts) : **Barlow** ou **Barlow Semi Condensed** pour DIN, et un script gras comme **Kaushan Script** ou **Yellowtail** pour Get-Show.

## Styles

- **Titres** : bleu cobalt, gras (700). Le titre de section (h1) fait 30 px / 34 px, centré. Sur une image de couverture, il est blanc sur un voile bleu.
- **Menu principal** : 20 px, gras 700. L'élément actif est en cobalt et souligné d'un trait cobalt.
- **Menu secondaire / bandeau du haut** : MAJUSCULES, 12 px, gras 700, espacement de lettres de 0,04 em. Boutons pleins jaunes `#ffce00` à texte blanc, coins carrés.
- **Titres du pied de page** : MAJUSCULES, graisse 800.
- **Onglets de sous-navigation** (Accueil / Actualités / Stages) : texte gris, onglet actif en cobalt avec un trait de soulignement cobalt de 2 px, sur un fond gris clair.
- **Boutons** : fond bleu nuit `#02164d` et texte blanc, ou fond jaune et texte blanc, sans ombre, coins carrés ou légèrement arrondis (3–4 px).
- **Cartes / vignettes** : coins arrondis de 10 px, sans bordure.
- **Blocs d'appel** : grands aplats de couleur pleine (cobalt, jaune, blanc) avec un titre en script.
- **Cadre** : les sections de contenu sont encadrées d'une bordure jaune de 15 px (gauche, droite, bas).
- **Pied de page** : fond cobalt `#172e70`, 60 px de marge en haut et en bas, texte blanc, logo du pied de page (`logo-vga-footer.png`, 160 × 181).

## Fichiers

- `logo-vga.svg` : logo de l'en-tête (vectoriel, cobalt + jaune).
- `logo-vga-footer.png` : logo du pied de page (écusson, 160 × 181, fond transparent).
- `capture-site.png` : capture de la page d'accueil de la section basket (largeur 1440 px réduite à 1200 px, haut de la page).
