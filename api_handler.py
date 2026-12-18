"""API en lecture seule de la base des résultats VGA (Lambda derrière CloudFront, chemins /api/...).

    GET /api/saisons                              saisons archivées (la plus récente d'abord)
    GET /api/equipes?saison=2026-2027             équipes VGA de la saison, avec leur bilan
    GET /api/equipes/<clé>?saison=2026-2027       fiche d'une équipe : matchs, bilan, classements de ses poules
    GET /api/poules/<id>/classements              classement de la poule après chaque journée enregistrée
    GET /api/stats?saison=2026-2027               statistiques du club

Sans « saison », c'est la saison en cours.
"""
import json
import re

import stockage as st

CACHE = "public, max-age=300"  # CloudFront et le navigateur gardent la réponse 5 minutes


def _rep(code, corps, cache=CACHE):
    return {"statusCode": code,
            "headers": {"Content-Type": "application/json; charset=utf-8", "Cache-Control": cache},
            "body": json.dumps(corps, ensure_ascii=False)}


def _saison(params, tbl):
    s = (params or {}).get("saison")
    if s and re.fullmatch(r"\d{4}-\d{4}", s):
        return s
    connues = st.saisons(tbl)
    return connues[0] if connues else st.saison_de(st.dt.date.today())


def _contenu(tbl, saison):
    contenu = st.contenu_saison(tbl, saison)
    return [i for i in contenu if i.get("type") == "match"], [i for i in contenu if i.get("type") == "equipe"]


def _nettoyer(item):
    return {k: v for k, v in item.items() if k not in ("PK", "SK", "GSI1PK", "GSI1SK", "type")}


def liste_equipes(saison, matchs, equipes):
    par_eq = {}
    for m in matchs:
        par_eq.setdefault(m["equipe"], []).append(m)
    out = []
    for e in equipes:
        ms = par_eq.get(e["cle"], [])
        prochain = min((m for m in ms if not m.get("joue")), key=lambda m: m["date"], default=None)
        joues = sorted((m for m in ms if m.get("joue")), key=lambda m: m["date"])
        out.append({**_nettoyer(e), "bilan": st.bilan(ms), "serie": st.serie(ms),
                    "forme": [("V" if m["score_vga"] > m["score_adv"] else "D" if m["score_vga"] < m["score_adv"]
                               else "N") for m in joues[-5:] if m.get("score_vga") is not None],
                    "prochain": prochain and {k: prochain.get(k) for k in
                                              ("date", "heure", "adversaire", "domicile", "salle")}})
    ordre = {c: i for i, c in enumerate(["U7", "U9", "U11", "U13", "U15", "U17", "U18", "U20", "U21", "Seniors", "Loisirs"])}
    out.sort(key=lambda e: (e.get("sexe") or "", ordre.get(e.get("categorie"), 99), e.get("nom") or ""))
    return {"saison": saison, "equipes": out}


def fiche_equipe(saison, equipe, matchs, classements):
    ms = sorted((_nettoyer(x) for x in matchs), key=lambda x: (x["date"], x.get("heure") or ""))
    return {"saison": saison, "equipe": _nettoyer(equipe), "bilan": st.bilan(ms),
            "domicile": st.bilan([x for x in ms if x.get("domicile")]),
            "exterieur": st.bilan([x for x in ms if not x.get("domicile")]),
            "serie": st.serie(ms), "matchs": ms, "classements": classements}


def stats(saison, matchs, equipes):
    return {"saison": saison, **st.stats_club(matchs, equipes)}


def hors_ligne(matchs, classements, saison):
    """Mêmes réponses que l'API, calculées sans base (aperçu avec les données d'exemple)."""
    matchs = [{**m, "id": str(m.get("id") or i), "equipe": st.cle_equipe(m), "saison": saison}
              for i, m in enumerate(matchs)]
    equipes = {}
    for m in matchs:
        e = equipes.setdefault(m["equipe"], {"cle": m["equipe"], "nom": m["equipe_vga"], "categorie": m["categorie"],
                                             "sexe": m["sexe"], "saison": saison, "poules": {}})
        if m.get("poule_id"):
            e["poules"][m["poule_id"]] = {"nom": m.get("competition"), "date": m["date"]}
    eqs = list(equipes.values())
    out = {"/saisons": {"saisons": [saison]}, "/equipes": liste_equipes(saison, matchs, eqs),
           "/stats": stats(saison, matchs, eqs)}
    for e in eqs:
        cl = {pid: classements[pid] for pid in e["poules"] if pid in classements}
        out[f"/equipes/{e['cle']}"] = fiche_equipe(saison, e, [m for m in matchs if m["equipe"] == e["cle"]], cl)
    return out


def handler(event, context, tbl=None):
    tbl = tbl or st.table()
    chemin = (event.get("rawPath") or "/").rstrip("/")
    chemin = re.sub(r"^/api", "", chemin) or "/"
    params = event.get("queryStringParameters") or {}
    if (event.get("requestContext") or {}).get("http", {}).get("method", "GET") != "GET":
        return _rep(405, {"erreur": "lecture seule"}, "no-store")

    if chemin == "/saisons":
        return _rep(200, {"saisons": st.saisons(tbl)})

    if chemin == "/equipes":
        saison = _saison(params, tbl)
        return _rep(200, liste_equipes(saison, *_contenu(tbl, saison)))

    m = re.fullmatch(r"/equipes/([a-z0-9-]+)", chemin)
    if m:
        saison = _saison(params, tbl)
        e = tbl.get_item(Key={"PK": f"SAISON#{saison}", "SK": f"EQUIPE#{m.group(1)}"}).get("Item")
        if not e:
            return _rep(404, {"erreur": "équipe inconnue", "saison": saison})
        e = st._python(e)
        classements = {}
        for pid in (e.get("poules") or {}):
            photos = st.classements_poule(tbl, pid)
            if photos:
                classements[pid] = _nettoyer(photos[-1])
        return _rep(200, fiche_equipe(saison, e, st.matchs_equipe(tbl, saison, m.group(1)), classements))

    m = re.fullmatch(r"/poules/(\d+)/classements", chemin)
    if m:
        return _rep(200, {"poule": m.group(1),
                          "journees": [_nettoyer(x) for x in st.classements_poule(tbl, m.group(1))]})

    if chemin == "/stats":
        saison = _saison(params, tbl)
        return _rep(200, stats(saison, *_contenu(tbl, saison)))

    return _rep(404, {"erreur": "chemin inconnu"})
