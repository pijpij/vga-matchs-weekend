#!/usr/bin/env python3
"""Génère la page des matchs du week-end de la VGA Saint-Maur à partir de l'API FFBB.

Usage :
    python generate.py                 # week-end auto, écrit site/index.html
    python generate.py --date 2026-12-12 --out site/index.html
    python generate.py --sample         # aperçu avec données d'exemple (sans réseau)

Fonctionnement de l'API (la même que celle du site competitions.ffbb.com) :
  1. GET  https://api.ffbb.app/items/configuration  -> jetons publics (aucun compte requis)
  2. GET  /items/ffbbserver_organismes?search=...    -> identifiant du club
  3. GET  /items/ffbbserver_rencontres?filter=...    -> rencontres du club sur le week-end

Variables d'environnement facultatives :
  FFBB_CLUB_ID     identifiant numérique de l'organisme (prioritaire)
  FFBB_CLUB_CODE   code FFBB du club (défaut : IDF0094032, VGA Saint-Maur)
  FFBB_CLUB_QUERY  texte de recherche du club (défaut : "Saint-Maur")
  FFBB_API_BASE    base de l'API (défaut : https://api.ffbb.app/)
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
API_BASES = [os.getenv("FFBB_API_BASE", "https://api.ffbb.app/"), "https://api.ffbb.com/"]
UA = "FFBB/2.4.1 (Linux; U; Android 14; com.ffbb.ffbb; Build/2412)"
HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json",
    "Referer": "https://competitions.ffbb.com/",
    "Origin": "https://competitions.ffbb.com",
}
# Code FFBB du club (fiche : competitions.ffbb.com/ligues/idf/comites/0094/clubs/idf0094032)
CLUB_CODE = "IDF0094032"
# Jeton public de repli publié dans le client open source ffbb-data-client.
FALLBACK_TOKEN = "bvBdsqADOnQmvFNzDRQnzYYw2g2J1ad6"


def get_json(url, token=None):
    h = dict(HEADERS)
    if token:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def connect():
    """Retourne (base, jeton) en lisant la configuration publique de l'API."""
    last = None
    for base in API_BASES:
        base = base.rstrip("/") + "/"
        try:
            cfg = get_json(base + "items/configuration")
            data = cfg.get("data", cfg)
            if isinstance(data, list):
                data = data[0] if data else {}
            token = (data.get("api_bearer_token") or data.get("apiBearerToken")
                     or data.get("bearer_token") or FALLBACK_TOKEN)
            return base, token
        except Exception as e:  # noqa: BLE001
            last = e
    print(f"Configuration FFBB inaccessible ({last}), jeton de repli utilisé.", file=sys.stderr)
    return API_BASES[0].rstrip("/") + "/", FALLBACK_TOKEN


def items(base, token, collection, **params):
    q = []
    for k, v in params.items():
        if k == "fields":
            q += [("fields[]", f) for f in v]
        elif v is not None:
            q.append((k, v if isinstance(v, str) else json.dumps(v)))
    url = f"{base}items/{collection}?" + urllib.parse.urlencode(q)
    data = get_json(url, token)
    return data.get("data", []) if isinstance(data, dict) else data


def find_club(base, token):
    if os.getenv("FFBB_CLUB_ID"):
        cid = os.getenv("FFBB_CLUB_ID")
        rows = items(base, token, "ffbbserver_organismes", filter={"id": {"_eq": cid}},
                     fields=["id", "nom", "code"], limit="1")
        return {"id": cid, "nom": (rows[0]["nom"] if rows else "VGA Saint-Maur")}
    code = os.getenv("FFBB_CLUB_CODE") or CLUB_CODE
    for flt in ({"code": {"_eq": code.upper()}}, {"code": {"_icontains": code}}):
        try:
            rows = items(base, token, "ffbbserver_organismes", filter=flt,
                         fields=["id", "nom", "code"], limit="5")
        except Exception as e:  # noqa: BLE001
            print(f"Recherche par code {code} impossible ({e})", file=sys.stderr)
            rows = []
        if rows:
            print("Club retenu (code) :", rows[0]["id"], rows[0].get("nom"), file=sys.stderr)
            return {"id": str(rows[0]["id"]), "nom": rows[0].get("nom") or "VGA Saint-Maur"}
    rows = items(base, token, "ffbbserver_organismes",
                 search=os.getenv("FFBB_CLUB_QUERY", "Saint-Maur"),
                 fields=["id", "nom", "code", "type"], limit="50")

    def score(r):
        n = (r.get("nom") or "").upper()
        return (("GRAND AIR" in n or "VGA" in n) * 2 + ("MAUR" in n)) - (r.get("type") not in (None, "Club", "CLUB"))
    rows.sort(key=score, reverse=True)
    if not rows or score(rows[0]) < 2:
        raise SystemExit("Club VGA introuvable : définissez FFBB_CLUB_ID. Candidats : "
                         + ", ".join(f"{r.get('id')}={r.get('nom')}" for r in rows[:10]))
    print("Club retenu :", rows[0]["id"], rows[0]["nom"], file=sys.stderr)
    return {"id": str(rows[0]["id"]), "nom": rows[0]["nom"]}


def weekend_for(day):
    """Lun–ven : week-end précédent (résultats). Sam–dim : week-end en cours.
    Bascule à minuit dans la nuit du vendredi au samedi (heure de Paris)."""
    wd = day.weekday()  # lundi = 0
    sat = day - dt.timedelta(days=wd - 5) if wd >= 5 else day - dt.timedelta(days=wd + 2)
    return sat - dt.timedelta(days=1), sat + dt.timedelta(days=1)  # vendredi -> dimanche


def heure(row):
    d = str(row.get("date_rencontre") or "")
    h = str(row.get("horaire") or "").replace(":", "").replace("h", "").strip()
    if len(h) in (3, 4) and h.isdigit():
        h = h.zfill(4)
        return f"{h[:2]}:{h[2:]}"
    if len(d) >= 16 and d[11:16] != "00:00":
        return d[11:16]
    return ""


def classify(comp, nom_equipe=""):
    """Catégorie d'âge (U13, Seniors…) et sexe (F, M ; mixte -> M) à partir du nom de compétition."""
    import re
    import unicodedata
    t = unicodedata.normalize("NFD", f"{comp} {nom_equipe}").encode("ascii", "ignore").decode().upper()
    m = re.search(r"\bU\s?(\d{1,2})(?!\d)", t)
    cat = f"U{int(m.group(1))}" if m else ("Loisirs" if "LOISIR" in t else "Seniors")
    if "FEMININ" in t or re.search(r"\b(DF|NF\d|RF\d|PNF|U\d{1,2}F|SF|SENIORS? F)\b", t):
        sexe = "F"
    else:
        sexe = "M"
    return cat, sexe


SALLES_DOMICILE = {"pate": ("PATE",), "brossolette": ("BROSSOLETTE",), "corneilles": ("CORNEILLE",)}


def type_competition(comp):
    """Type de compétition : cvm, cdf (Coupe de France), coupe_reg, championnat (+ phase TQR/R1/R2/D1/D2)."""
    import re
    import unicodedata
    t = unicodedata.normalize("NFD", comp or "").encode("ascii", "ignore").decode().upper()
    t = re.sub(r"[^A-Z0-9]+", " ", t)
    w = f" {t} "
    if " CVM " in w or "VAL DE MARNE" in t:
        return {"cle": "cvm", "libelle": "Coupe du Val-de-Marne", "phase": None}
    if "COUPE DE FRANCE" in t or " CDF " in w or "TROPHEE COUPE DE FRANCE" in t:
        return {"cle": "cdf", "libelle": "Coupe de France", "phase": None}
    if "COUPE" in t or " TROPHEE " in w:
        return {"cle": "coupe_reg", "libelle": "Coupe régionale", "phase": None}
    phase, libelle = None, "Championnat"
    niveau = "N" if "NATIONAL" in t or re.search(r"\bN[MF]\s?\d\b", t) else \
        "R" if "REGION" in t or re.search(r"\bR[MF]?\s?\d\b", t) else \
        "D" if "DEPART" in t or re.search(r"\bD[MF]?\s?\d\b", t) else None
    num = (re.search(r"\bDIVISION\s+(\d)\b", t) or re.search(r"\b(\d)\s?(?:ERE|EME|E|RE)\s+DIVISION\b", t)
           or re.search(r"\bNATIONALE\s+(?:MASCULINE|FEMININE)?\s*(\d)\b", t)
           or re.search(r"\b[NRD][MF]?\s?(\d)\b", t)
           or re.search(r"\b(?:REGIONALE|DEPARTEMENTALE)\s+(\d)\b", t))
    n = num.group(1) if num else ""
    if "ACCESSION" in t or "BARRAGE" in t:
        phase = "R" if niveau == "R" or "REGION" in t else niveau
        libelle = "Barrage d'accession" + (" régionale" if phase == "R" else " nationale" if phase == "N" else "")
    elif " TQR " in w or "QUALIF" in t:
        phase, libelle = "TQR", "Tournoi qualificatif régional"
    elif niveau:
        phase = niveau + n
        nom = {"N": "Nationale", "R": "Régionale", "D": "Départementale"}[niveau]
        div = f" {n}{'re' if n == '1' else 'e'} division" if n and niveau != "N" else (f" {n}" if n else "")
        if "BRASSAGE" in t:
            libelle = f"Brassage {'régional' if niveau == 'R' else 'départemental' if niveau == 'D' else 'national'}{div}"
        else:
            libelle = f"{nom}{div}"
    return {"cle": "championnat", "libelle": libelle, "phase": phase}


def salle_cle(libelle):
    import unicodedata
    t = unicodedata.normalize("NFD", libelle or "").encode("ascii", "ignore").decode().upper()
    for k, mots in SALLES_DOMICILE.items():
        if any(w in t for w in mots):
            return k
    return None


def adresse_salle(salle):
    if not isinstance(salle, dict):
        return None
    com = salle.get("commune") or {}
    ville = " ".join(x for x in [str(com.get("codePostal") or ""), com.get("libelle") or ""] if x).strip()
    parts = [salle.get("adresse"), salle.get("adresseComplement"), ville]
    return ", ".join(p.strip() for p in parts if p and str(p).strip()) or None


def maps_url(salle):
    """Lien Google Maps : nom + adresse si l'adresse est complète, sinon coordonnées GPS."""
    if not isinstance(salle, dict):
        return None
    import re
    carto = salle.get("cartographie") or {}
    lat, lng = carto.get("latitude"), carto.get("longitude")
    adr = adresse_salle(salle)
    gps = lat not in (None, "") and lng not in (None, "")
    if adr and re.search(r"\d", salle.get("adresse") or "") or (adr and not gps):
        # adresse complète (avec numéro) : Google Maps affiche le nom du gymnase
        q = ", ".join(x for x in [salle.get("libelle"), adr] if x)
    elif gps:
        q = f"{lat},{lng}"  # adresse incomplète dans la FFBB : coordonnées GPS
    else:
        return None
    return "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote(q)


def fetch_weekend(base, token, cid, fri, sun):
    flt = {"_and": [
        {"date_rencontre": {"_between": [f"{fri}T00:00:00", f"{sun}T23:59:59"]}},
        {"_or": [{"idOrganismeEquipe1": {"_eq": cid}}, {"idOrganismeEquipe2": {"_eq": cid}}]},
    ]}
    fields = ["id", "date_rencontre", "horaire", "nomEquipe1", "nomEquipe2", "numeroJournee",
              "resultatEquipe1", "resultatEquipe2", "joue", "url_competition",
              "competitionId.nom", "idPoule.id", "idPoule.nom", "idOrganismeEquipe1.id", "idOrganismeEquipe2.id",
              "salle.libelle", "salle.adresse", "salle.adresseComplement", "salle.commune.libelle",
              "salle.commune.codePostal", "salle.cartographie.latitude", "salle.cartographie.longitude"]
    rows = items(base, token, "ffbbserver_rencontres", filter=flt, fields=fields,
                 limit="300", sort="date_rencontre")
    matchs = []
    for r in rows:
        o1 = r.get("idOrganismeEquipe1") or {}
        o1 = str(o1.get("id") if isinstance(o1, dict) else o1)
        dom = o1 == cid
        r1, r2 = r.get("resultatEquipe1"), r.get("resultatEquipe2")
        joue = bool(r.get("joue")) and r1 not in (None, "") and r2 not in (None, "")
        comp = (r.get("competitionId") or {}).get("nom") or ""
        poule = (r.get("idPoule") or {}).get("nom") or ""
        salle = r.get("salle") or {}
        salle_lib = salle.get("libelle") if isinstance(salle, dict) else None
        url = r.get("url_competition") or ""
        if url and not url.startswith("http"):
            url = "https://competitions.ffbb.com/" + url.lstrip("/")
        # url_competition pointe vers la page du match : on garde la page de la compétition
        url = re.sub(r"/match/[^/?#]+/?$", "", url)
        equipe_vga = r.get("nomEquipe1") if dom else r.get("nomEquipe2")
        cat, sexe = classify(comp, equipe_vga or "")
        matchs.append({
            "id": r.get("id"),
            "date": str(r.get("date_rencontre") or "")[:10],
            "heure": heure(r),
            "competition": comp + (f" · {poule}" if poule and poule not in comp else ""),
            "categorie": cat,
            "type_compet": type_competition(comp),
            "sexe": sexe,
            "journee": r.get("numeroJournee"),
            "domicile": dom,
            "equipe_vga": equipe_vga,
            "adversaire": r.get("nomEquipe2") if dom else r.get("nomEquipe1"),
            "score_vga": (r1 if dom else r2) if joue else None,
            "score_adv": (r2 if dom else r1) if joue else None,
            "joue": joue,
            "salle": salle_lib,
            "salle_cle": salle_cle(salle_lib) if dom else None,
            "commune": ((salle.get("commune") or {}).get("libelle") if isinstance(salle, dict) else None),
            "url": url or None,
            "adresse": adresse_salle(salle),
            "maps": maps_url(salle),
            "poule_id": str((r.get("idPoule") or {}).get("id") or "") or None,
        })
    return matchs


CLASSEMENT_FIELDS = ["id", "nom", "classements.position", "classements.points", "classements.matchJoues",
                     "classements.gagnes", "classements.perdus", "classements.paniersMarques",
                     "classements.paniersEncaisses", "classements.difference", "classements.horsClassement",
                     "classements.idEngagement.id", "classements.idEngagement.nom", "classements.organisme.id"]


def num(v):
    """L'API renvoie les nombres du classement en texte ("10") : les convertir en entiers."""
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def fetch_classement(base, token, poule_id, cid):
    q = [("fields[]", f) for f in CLASSEMENT_FIELDS] + [("deep[classements][_limit]", "100")]
    data = get_json(f"{base}items/ffbbserver_poules/{poule_id}?" + urllib.parse.urlencode(q), token)
    p = data.get("data", data) if isinstance(data, dict) else {}
    lignes = []
    for c in p.get("classements") or []:
        if c.get("horsClassement"):
            continue
        eng = c.get("idEngagement") or {}
        org = c.get("organisme") or {}
        org_id = str(org.get("id") if isinstance(org, dict) else org or "")
        lignes.append({
            "engagement": str(eng.get("id") if isinstance(eng, dict) else eng or ""),
            "nom": (eng.get("nom") if isinstance(eng, dict) else None) or "",
            "vga": org_id == str(cid),
            "position": num(c.get("position")), "points": num(c.get("points")),
            "joues": num(c.get("matchJoues")),
            "gagnes": num(c.get("gagnes")), "perdus": num(c.get("perdus")),
            "marques": num(c.get("paniersMarques")), "encaisses": num(c.get("paniersEncaisses")),
            "difference": num(c.get("difference")),
        })
    lignes.sort(key=lambda l: (l["position"] is None, l["position"] or 0))
    return {"nom": p.get("nom") or "", "journee": max((l["joues"] or 0) for l in lignes) if lignes else None,
            "lignes": lignes}


TOUR_FIELDS = ["id", "nom", "rencontres.id", "rencontres.numeroJournee", "rencontres.nomEquipe1",
               "rencontres.nomEquipe2", "rencontres.resultatEquipe1", "rencontres.resultatEquipe2",
               "rencontres.joue", "rencontres.date_rencontre", "rencontres.horaire"]


def est_barrage(comp):
    """Match de barrage pour l'accession (pas de classement : on montre les rencontres du barrage)."""
    return bool(re.search(r"ACCESSION|BARRAGE", (comp or "").upper()))


def nom_tour(*textes, nb_rencontres=None):
    """« 16e de finale », « 8e de finale », « Quart de finale »… d'après le nom, sinon le nombre de rencontres."""
    import re
    import unicodedata
    for txt in textes:
        t = unicodedata.normalize("NFD", txt or "").encode("ascii", "ignore").decode().upper()
        m = re.fullmatch(r"\s*1/(\d{1,2})\s*", t)
        if m:
            n = int(m.group(1))
            return {1: "Finale", 2: "Demi-finale", 4: "Quart de finale"}.get(n, f"{n}e de finale")
        m = re.fullmatch(r"\s*T(\d{1,2})\s*", t)
        if m:
            return f"{int(m.group(1))}{'er' if m.group(1) == '1' else 'e'} tour"
        m = re.search(r"\b(\d{1,2})\s?(?:E|EME|IEME|EMES)?\s+(?:DE\s+)?FINALE", t)
        if m:
            return f"{int(m.group(1))}e de finale"
        if "QUART" in t:
            return "Quart de finale"
        if "DEMI" in t:
            return "Demi-finale"
        if re.search(r"\bFINALE\b", t):
            return "Finale"
        m = re.search(r"\b(\d{1,2})\s?(?:E|ER|EME|IEME)\s+TOUR\b", t)
        if m:
            return f"{int(m.group(1))}{'er' if m.group(1) == '1' else 'e'} tour"
    if nb_rencontres:
        return {1: "Finale", 2: "Demi-finale", 4: "Quart de finale"}.get(nb_rencontres, f"{nb_rencontres}e de finale")
    return "Tour de coupe"


def fetch_tour(base, token, match, club_nom):
    """Rencontres du même tour de coupe que `match` (même poule, même journée)."""
    q = [("fields[]", f) for f in TOUR_FIELDS] + [("deep[rencontres][_limit]", "300")]
    data = get_json(f"{base}items/ffbbserver_poules/{match['poule_id']}?" + urllib.parse.urlencode(q), token)
    p = data.get("data", data) if isinstance(data, dict) else {}
    rows = p.get("rencontres") or []
    # Une poule de coupe correspond à un tour : on montre toutes ses rencontres
    # (elles peuvent s'étaler sur plusieurs semaines, et chacune a son propre numéro de journée).
    meme = rows
    cle_club = (club_nom or "").upper()
    rencontres = []
    for r in sorted(meme, key=lambda r: (str(r.get("date_rencontre") or ""), str(r.get("horaire") or ""))):
        e1, e2 = r.get("nomEquipe1") or "", r.get("nomEquipe2") or ""
        r1, r2 = r.get("resultatEquipe1"), r.get("resultatEquipe2")
        joue = bool(r.get("joue")) and r1 not in (None, "") and r2 not in (None, "")
        rencontres.append({
            "date": str(r.get("date_rencontre") or "")[:10], "heure": heure(r),
            "equipe1": e1 or "Exempt", "equipe2": e2 or "Exempt", "exempt": not (e1 and e2),
            "score1": _int(r1) if joue else None, "score2": _int(r2) if joue else None, "joue": joue,
            "vga": str(r.get("id")) == str(match.get("id")) or (cle_club and (cle_club in e1.upper() or cle_club in e2.upper())),
        })
    nom = "Barrage d'accession" if est_barrage(match.get("competition")) else \
        nom_tour(match.get("competition"), p.get("nom"), nb_rencontres=len(rencontres))
    return {"nom": nom,
            "competition": (match.get("type_compet") or {}).get("libelle"), "rencontres": rencontres}


CAT_CODES = {"SE": "Seniors", "SEN": "Seniors", "SENIOR": "Seniors"}
COUPE_FIELDS = ["id", "date_rencontre", "horaire", "nomEquipe1", "nomEquipe2", "resultatEquipe1",
                "resultatEquipe2", "joue", "forfaitEquipe1", "forfaitEquipe2", "url_competition",
                "idOrganismeEquipe1.id", "idPoule.id",
                "competitionId.id", "competitionId.nom", "competitionId.code", "competitionId.typeCompetition",
                "competitionId.sexe", "competitionId.categorie.code", "competitionId.idCompetitionPere",
                "competitionId.competition_origine", "competitionId.competition_origine_niveau",
                "competitionId.phase_code",
                "salle.libelle", "salle.adresse", "salle.adresseComplement", "salle.commune.libelle",
                "salle.commune.codePostal", "salle.cartographie.latitude", "salle.cartographie.longitude"]


def _rid(v):
    return str(v.get("id")) if isinstance(v, dict) else (str(v) if v not in (None, "") else None)


def court_tour(nom):
    """Libellé court d'un tour pour le parcours : 16e, 8e, ¼, ½, Finale, T2…"""
    m = re.match(r"(\d+)e de finale", nom or "")
    if m:
        return f"{m.group(1)}e"
    m = re.match(r"(\d+)(?:er|e) tour", nom or "")
    if m:
        return f"T{m.group(1)}"
    return {"Quart de finale": "¼", "Demi-finale": "½", "Finale": "Finale"}.get(nom, nom or "?")


def tours_suivants(base, token, comp):
    """Tours déjà créés après `comp` (idCompetitionPere), puis tours déduits du code de phase 1/n."""
    out, cur, phase = [], comp.get("id"), comp.get("phase_code") or ""
    for _ in range(8):
        rows = items(base, token, "ffbbserver_competitions", filter={"idCompetitionPere": {"_eq": cur}},
                     fields=["id", "nom", "phase_code"], limit="5")
        if not rows:
            break
        c = rows[0]
        nom = nom_tour(c.get("phase_code"), c.get("nom"))
        out.append({"tour": nom, "court": court_tour(nom), "cree": True})
        cur, phase = c.get("id"), c.get("phase_code") or ""
    m = re.fullmatch(r"1/(\d{1,2})", phase.strip())
    n = int(m.group(1)) if m else 0
    while n > 1:
        n //= 2
        nom = nom_tour(f"1/{n}")
        out.append({"tour": nom, "court": court_tour(nom), "cree": False})
    return out


def fetch_coupes(base, token, club, day, tours):
    """Parcours de chaque équipe VGA engagée en coupe cette saison (une équipe par catégorie et par sexe)."""
    cid = str(club["id"])
    an = day.year if day.month >= 8 else day.year - 1
    flt = {"_and": [
        {"date_rencontre": {"_between": [f"{an}-08-01T00:00:00", f"{an + 1}-07-31T23:59:59"]}},
        {"_or": [{"idOrganismeEquipe1": {"_eq": cid}}, {"idOrganismeEquipe2": {"_eq": cid}}]},
    ]}
    rows = items(base, token, "ffbbserver_rencontres", filter=flt, fields=COUPE_FIELDS,
                 limit="1000", sort="date_rencontre")
    groupes = {}
    for r in rows:
        comp = r.get("competitionId") or {}
        nom = comp.get("nom") or ""
        if str(comp.get("typeCompetition") or "").upper() != "COUPE" or est_barrage(nom) \
                or str(comp.get("code") or "").upper().startswith("AR"):
            continue
        tc = type_competition(nom)
        if tc["cle"] == "championnat":
            continue
        cle = _rid(comp.get("competition_origine")) or _rid(comp.get("id"))
        groupes.setdefault(cle, []).append((r, comp, tc))
    familles = {}
    for cle, lst in groupes.items():
        lst.sort(key=lambda x: (int(x[1].get("competition_origine_niveau") or 0), str(x[0].get("date_rencontre"))))
        r0, comp0, tc = lst[0]
        nom0 = comp0.get("nom") or ""
        trophee = "TROPHEE" in nom0.upper().replace("É", "E")
        code_cat = str((comp0.get("categorie") or {}).get("code") or "").upper()
        cat = CAT_CODES.get(code_cat) or (code_cat if code_cat else classify(nom0)[0])
        sexe = "F" if str(comp0.get("sexe") or "").upper().startswith("F") else "M"
        parcours, prochain, equipe = [], None, None
        for r, comp, _ in lst:
            o1 = _rid(r.get("idOrganismeEquipe1"))
            dom = o1 == cid
            e1, e2 = r.get("nomEquipe1") or "", r.get("nomEquipe2") or ""
            equipe = (e1 if dom else e2) or equipe
            adv = e2 if dom else e1
            r1, r2 = r.get("resultatEquipe1"), r.get("resultatEquipe2")
            joue = bool(r.get("joue")) and r1 not in (None, "") and r2 not in (None, "")
            sv, sa = (_int(r1), _int(r2)) if dom else (_int(r2), _int(r1))
            if not adv:
                resultat = "exempt"
            elif joue:
                resultat = "win" if sv > sa else "loss"
            else:
                resultat = "a_venir"
            nom_t = nom_tour(comp.get("phase_code"), comp.get("nom"))
            salle = r.get("salle") or {}
            url = r.get("url_competition") or ""
            if url and not url.startswith("http"):
                url = "https://competitions.ffbb.com/" + url.lstrip("/")
            url = re.sub(r"/match/[^/?#]+/?$", "", url)
            h = heure(r)
            e = {"tour": nom_t, "court": court_tour(nom_t), "date": str(r.get("date_rencontre") or "")[:10],
                 "heure": h, "a_fixer": resultat == "a_venir" and not h and str(r.get("date_rencontre") or "")[:10] < str(day), "adversaire": adv or None,
                 "domicile": dom, "score_vga": sv if joue else None, "score_adv": sa if joue else None,
                 "resultat": resultat, "forfait": bool(r.get("forfaitEquipe1") or r.get("forfaitEquipe2")),
                 "salle": salle.get("libelle") if isinstance(salle, dict) else None,
                 "commune": ((salle.get("commune") or {}).get("libelle") if isinstance(salle, dict) else None),
                 "maps": maps_url(salle) if isinstance(salle, dict) else None, "url": url or None}
            if resultat == "a_venir" and prochain is None:
                pid = _rid(r.get("idPoule"))
                if pid:
                    tk = str(pid)
                    e["tour_cle"] = tk
                    if tk not in tours:
                        try:
                            tours[tk] = fetch_tour(base, token, {"id": r.get("id"), "poule_id": pid,
                                                                 "competition": comp.get("nom"),
                                                                 "type_compet": tc}, club.get("nom"))
                            tours[tk]["nom"] = nom_t
                        except Exception as ex:  # noqa: BLE001
                            print(f"Tour de coupe {tk} indisponible ({ex})", file=sys.stderr)
                prochain = e
            parcours.append(e)
        elim = next((e for e in parcours if e["resultat"] == "loss"), None)
        try:
            suite = [] if elim else tours_suivants(base, token, lst[-1][1])
        except Exception as ex:  # noqa: BLE001
            print(f"Tours suivants de {cle} indisponibles ({ex})", file=sys.stderr)
            suite = []
        vainqueur = not elim and parcours and parcours[-1]["resultat"] == "win" and parcours[-1]["tour"] == "Finale"
        fam = tc["cle"]  # le Trophée Coupe de France fait partie de la Coupe de France
        familles.setdefault(fam, []).append({
            "cle": cle, "categorie": cat, "sexe": sexe, "equipe": equipe, "trophee": trophee,
            "statut": "vainqueur" if vainqueur else "eliminee" if elim else "en_lice",
            "elimine_au": elim["tour"] if elim else None,
            "entree_directe": int(comp0.get("competition_origine_niveau") or 1) > 1,
            "parcours": parcours, "prochain": prochain if not elim else None, "suite": suite,
            "url": parcours[-1]["url"] if parcours else None,
        })
    ordre_cat = {c: i for i, c in enumerate(["U7", "U9", "U11", "U13", "U15", "U17", "U18", "U20", "U21", "Seniors"])}
    libelles = {"cvm": "Coupe du Val-de-Marne", "coupe_reg": "Coupe régionale", "cdf": "Coupe de France"}
    out = []
    for fam in ["cvm", "coupe_reg", "cdf"]:
        eq = familles.get(fam)
        if not eq:
            continue
        eq.sort(key=lambda e: (e["sexe"], ordre_cat.get(e["categorie"], 99)))
        out.append({"cle": fam, "libelle": libelles[fam], "equipes": eq})
    return {"saison": f"{an}-{an + 1}", "familles": out}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return v


def apply_trends(classements, etat):
    """Tendance = place au classement précédent - place actuelle (> 0 : l'équipe monte).

    `etat` (dict persistant entre deux exécutions) garde, par poule, le dernier classement vu
    et celui d'avant ; il est mis à jour sur place.
    """
    for pid, c in classements.items():
        actuel = {l["engagement"]: l["position"] for l in c["lignes"]}
        e = etat.get(pid) or {}
        if e.get("actuel") != actuel:
            e = {"precedent": e.get("actuel") or {}, "actuel": actuel}
            etat[pid] = e
        prec = e.get("precedent") or {}
        for l in c["lignes"]:
            avant = prec.get(l["engagement"])
            l["tendance"] = (avant - l["position"]) if avant and l["position"] else 0
    return etat


def fetch(day, etat=None):
    base, token = connect()
    club = find_club(base, token)
    fri, sun = weekend_for(day)
    nfri, nsun = fri + dt.timedelta(days=7), sun + dt.timedelta(days=7)
    courant = {"weekend": {"debut": str(fri), "fin": str(sun)},
               "matchs": fetch_weekend(base, token, club["id"], fri, sun)}
    a_venir = {"weekend": {"debut": str(nfri), "fin": str(nsun)},
               "matchs": fetch_weekend(base, token, club["id"], nfri, nsun)}
    classements = {}
    for pid in sorted({m["poule_id"] for m in courant["matchs"] + a_venir["matchs"] if m.get("poule_id")}):
        try:
            classements[pid] = fetch_classement(base, token, pid, club["id"])
        except Exception as e:  # noqa: BLE001
            print(f"Classement de la poule {pid} indisponible ({e})", file=sys.stderr)
    apply_trends(classements, etat if etat is not None else {})
    tours = {}
    for m in courant["matchs"] + a_venir["matchs"]:
        barrage = est_barrage(m.get("competition"))
        if not m.get("poule_id") or (not barrage and (m.get("type_compet") or {}).get("cle") in (None, "championnat")):
            continue
        m["barrage"] = barrage
        cle = str(m["poule_id"])
        m["tour_cle"] = cle
        if cle not in tours:
            try:
                tours[cle] = fetch_tour(base, token, m, club.get("nom"))
            except Exception as e:  # noqa: BLE001
                print(f"Tour de coupe {cle} indisponible ({e})", file=sys.stderr)
    try:
        coupes = fetch_coupes(base, token, club, day, tours)
    except Exception as e:  # noqa: BLE001
        print(f"Suivi des coupes indisponible ({e})", file=sys.stderr)
        coupes = None
    return {"club": club, "maj": dt.datetime.now(dt.timezone.utc).isoformat(), "coupes": coupes,
            "courant": courant, "a_venir": a_venir, "classements": classements, "tours": tours,
            "weekend": courant["weekend"], "matchs": courant["matchs"]}


def assets():
    import base64
    logo = (HERE / "assets" / "logo-vga.svg").read_text(encoding="utf-8")
    logo = logo[logo.index("<svg"):].replace("<svg ", '<svg role="img" aria-label="VGA Saint-Maur" ', 1)
    crest = "data:image/png;base64," + base64.b64encode((HERE / "assets" / "logo-vga-footer.png").read_bytes()).decode()
    ico = {k: "data:image/svg+xml;base64," + base64.b64encode((HERE / "assets" / f).read_bytes()).decode()
           for k, f in (("F", "icone-feminines.svg"), ("M", "icone-masculins.svg"))}
    return logo, crest, ico


def render(data, out):
    tpl = (HERE / "template.html").read_text(encoding="utf-8")
    logo, crest, ico = assets()
    bilan_f = HERE / "bilan.json"  # bilan des équipes : rédigé à la main, mis à jour deux fois par saison
    if "bilan" not in data and bilan_f.exists():
        data = {**data, "bilan": json.loads(bilan_f.read_text(encoding="utf-8"))}
    if data.get("exemple") and "api_exemple" not in data:
        data = {**data, "api_exemple": api_exemple(data)}
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    out.parent.mkdir(parents=True, exist_ok=True)
    html = tpl.replace("__LOGO__", logo).replace("__CREST__", crest).replace("__ICO_F__", ico["F"]).replace("__ICO_M__", ico["M"]).replace("__DATA__", payload)
    out.write_text(html, encoding="utf-8")
    (out.parent / "matchs.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def api_exemple(data):
    """Aperçu des onglets Équipes et Club sans base : saison fictive construite autour des données d'exemple."""
    import random
    import api_handler
    import stockage
    actuels = (data.get("courant") or {}).get("matchs", []) + (data.get("a_venir") or {}).get("matchs", [])
    debut = dt.date.fromisoformat(data["courant"]["weekend"]["debut"])
    rnd, adv = random.Random(7), sorted({m["adversaire"] for m in actuels})
    histo = []
    for m in actuels:
        if any(h["equipe_vga"] == m["equipe_vga"] and h["categorie"] == m["categorie"] for h in histo):
            continue
        for k in range(1, 10):
            a = rnd.randint(30, 85)
            histo.append({**m, "id": f"x{len(histo)}", "date": str(debut - dt.timedelta(days=7 * k + 1)),
                          "adversaire": rnd.choice(adv), "domicile": k % 2 == 0, "joue": True,
                          "score_vga": a + (rnd.randint(-18, 22) or 3), "score_adv": a, "journee": max(1, 10 - k)})
    ms = histo + [{**m, "id": m.get("id") or f"a{i}"} for i, m in enumerate(actuels)]
    return api_handler.hors_ligne(ms, data.get("classements") or {}, stockage.saison_de(debut))


def today_paris():
    """Date du jour à Paris (UTC+1 l'hiver, UTC+2 de fin mars à fin octobre)."""
    now = dt.datetime.now(dt.timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return now.astimezone(ZoneInfo("Europe/Paris")).date()
    except Exception:  # noqa: BLE001  (pas de base de fuseaux sur certaines images Lambda)
        y = now.year
        last_sun = lambda m: max(dt.datetime(y, m, d, 1, tzinfo=dt.timezone.utc)
                                 for d in range(25, 32) if dt.date(y, m, d).weekday() == 6)
        off = 2 if last_sun(3) <= now < last_sun(10) else 1
        return (now + dt.timedelta(hours=off)).date()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="jour de référence AAAA-MM-JJ (défaut : aujourd'hui, heure de Paris)")
    ap.add_argument("--out", default=str(HERE / "site" / "index.html"))
    ap.add_argument("--sample", action="store_true")
    a = ap.parse_args()
    day = dt.date.fromisoformat(a.date) if a.date else today_paris()
    if a.sample:
        data = json.loads((HERE / "sample.json").read_text(encoding="utf-8"))
    else:
        etat_f = Path(a.out).parent / "etat-classements.json"
        etat = json.loads(etat_f.read_text(encoding="utf-8")) if etat_f.exists() else {}
        data = fetch(day, etat)
        etat_f.parent.mkdir(parents=True, exist_ok=True)
        etat_f.write_text(json.dumps(etat), encoding="utf-8")
    render(data, Path(a.out))
    print(f"{len(data['matchs'])} matchs -> {a.out}")


if __name__ == "__main__":
    main()
