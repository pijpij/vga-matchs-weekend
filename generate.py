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
    return {"club": club, "maj": dt.datetime.now(dt.timezone.utc).isoformat(),
            "courant": courant, "a_venir": a_venir, "classements": classements, "tours": tours,
            "weekend": courant["weekend"], "matchs": courant["matchs"]}


def assets():
    import base64
    logo = (HERE / "assets" / "logo-vga.svg").read_text(encoding="utf-8")
    logo = logo[logo.index("<svg"):].replace("<svg ", '<svg role="img" aria-label="VGA Saint-Maur" ', 1)
    crest = "data:image/png;base64," + base64.b64encode((HERE / "assets" / "logo-vga-footer.png").read_bytes()).decode()
    return logo, crest


def render(data, out):
    tpl = (HERE / "template.html").read_text(encoding="utf-8")
    logo, crest = assets()
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    out.parent.mkdir(parents=True, exist_ok=True)
    html = tpl.replace("__LOGO__", logo).replace("__CREST__", crest).replace("__DATA__", payload)
    out.write_text(html, encoding="utf-8")
    (out.parent / "matchs.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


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
