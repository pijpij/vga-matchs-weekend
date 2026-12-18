"""Base de données des résultats VGA (DynamoDB, une seule table).

Organisation de la table (clé PK + SK, index GSI1 pour « les matchs d'une équipe ») :

    PK                      SK                      contenu
    SAISONS                 SAISON#2026-2027        une ligne par saison archivée
    SAISON#2026-2027        MATCH#<id FFBB>         une rencontre d'une équipe VGA (score, salle…)
                                                    GSI1PK = EQUIPE#<saison>#<clé équipe>, GSI1SK = <date>#<id>
    SAISON#2026-2027        EQUIPE#<clé équipe>     une équipe VGA (nom, catégorie, sexe, poules)
    POULE#<id FFBB>         J#<journée sur 3 ch.>   photo du classement de la poule après cette journée

La clé d'une équipe tient compte de la catégorie et du sexe, car le même nom FFBB
(« VIE AU GRAND AIR SAINT MAUR - 2 ») sert dans plusieurs catégories.
Les saisons ne sont jamais effacées : elles restent consultables les années suivantes.
"""
import datetime as dt
import os
import re
import time
import unicodedata
from decimal import Decimal

TABLE_ENV = "TABLE"
# Champs d'une rencontre conservés en base (le reste se recalcule à l'affichage)
CHAMPS_MATCH = ("id", "date", "heure", "competition", "categorie", "sexe", "type_compet", "journee",
                "domicile", "equipe_vga", "adversaire", "score_vga", "score_adv", "joue", "salle",
                "salle_cle", "commune", "adresse", "maps", "url", "poule_id")


def saison_de(jour):
    """Saison FFBB d'une date : du 1er juillet au 30 juin (« 2026-2027 »)."""
    if isinstance(jour, str):
        jour = dt.date.fromisoformat(jour[:10])
    an = jour.year if jour.month >= 7 else jour.year - 1
    return f"{an}-{an + 1}"


def bornes_saison(saison):
    an = int(saison[:4])
    return dt.date(an, 7, 1), dt.date(an + 1, 6, 30)


def cle_equipe(match):
    """Identifiant lisible et stable d'une équipe : « u13-f-vie-au-grand-air-saint-maur-2 »."""
    texte = f"{match.get('categorie') or ''} {match.get('sexe') or ''} {match.get('equipe_vga') or ''}"
    t = unicodedata.normalize("NFD", texte).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def _dynamo(v):
    """DynamoDB refuse les float et les chaînes vides dans les index : on nettoie."""
    if isinstance(v, float):
        return Decimal(str(v))
    if isinstance(v, dict):
        return {k: _dynamo(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return [_dynamo(x) for x in v]
    return v


def _python(v):
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    if isinstance(v, dict):
        return {k: _python(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_python(x) for x in v]
    return v


def table(nom=None):
    import boto3
    return boto3.resource("dynamodb").Table(nom or os.environ[TABLE_ENV])


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- écriture

def enregistrer_matchs(tbl, matchs):
    """Ajoute ou met à jour les rencontres (clé = identifiant FFBB : jamais de doublon)."""
    vus_saisons, equipes = set(), {}
    with tbl.batch_writer(overwrite_by_pkeys=["PK", "SK"]) as bw:
        for m in matchs:
            if not m.get("id") or not m.get("date"):
                continue
            saison = saison_de(m["date"])
            cle = cle_equipe(m)
            item = {k: m.get(k) for k in CHAMPS_MATCH}
            item["id"] = str(m["id"])
            item.update({"PK": f"SAISON#{saison}", "SK": f"MATCH#{m['id']}", "type": "match",
                         "saison": saison, "equipe": cle, "maj": _now(),
                         "GSI1PK": f"EQUIPE#{saison}#{cle}", "GSI1SK": f"{m['date']}#{m['id']}"})
            bw.put_item(Item=_dynamo(item))
            vus_saisons.add(saison)
            e = equipes.setdefault((saison, cle), {"nom": m.get("equipe_vga"), "categorie": m.get("categorie"),
                                                   "sexe": m.get("sexe"), "poules": {}})
            if m.get("poule_id"):
                e["poules"][str(m["poule_id"])] = {"nom": m.get("competition"), "date": m["date"],
                                                   "type": (m.get("type_compet") or {}).get("cle")}
        for saison in vus_saisons:
            bw.put_item(Item={"PK": "SAISONS", "SK": f"SAISON#{saison}", "saison": saison})
    for (saison, cle), e in equipes.items():
        _fusionner_equipe(tbl, saison, cle, e)
    return len(matchs)


def _fusionner_equipe(tbl, saison, cle, e):
    """Fiche équipe : on garde toutes les poules traversées (brassage puis championnat…)."""
    cur = tbl.get_item(Key={"PK": f"SAISON#{saison}", "SK": f"EQUIPE#{cle}"}).get("Item") or {}
    poules = dict(cur.get("poules") or {})
    for pid, p in e["poules"].items():
        if pid not in poules or p["date"] >= poules[pid].get("date", ""):
            poules[pid] = p
    tbl.put_item(Item=_dynamo({"PK": f"SAISON#{saison}", "SK": f"EQUIPE#{cle}", "type": "equipe",
                               "saison": saison, "cle": cle, "nom": e["nom"], "categorie": e["categorie"],
                               "sexe": e["sexe"], "poules": poules, "maj": _now()}))


def enregistrer_classements(tbl, classements, jour=None):
    """Photo du classement de chaque poule, une par journée (la dernière vue l'emporte),
    et tendance = place à la journée précédente enregistrée - place actuelle."""
    from boto3.dynamodb.conditions import Key
    saison = saison_de(jour or dt.date.today())
    for pid, c in classements.items():
        j = c.get("journee")
        if j is None or not c.get("lignes"):
            continue
        prec = tbl.query(KeyConditionExpression=Key("PK").eq(f"POULE#{pid}") & Key("SK").lt(f"J#{j:03d}"),
                         ScanIndexForward=False, Limit=1).get("Items")
        avant = {l["engagement"]: int(l["position"]) for l in (prec[0]["lignes"] if prec else [])
                 if l.get("position") is not None}
        if avant:  # sinon (première photo de la poule) on garde la tendance calculée par la page
            for l in c["lignes"]:
                a = avant.get(l["engagement"])
                l["tendance"] = (a - l["position"]) if a and l["position"] else 0
        lignes = [{k: v for k, v in l.items()} for l in c["lignes"]]
        tbl.put_item(Item=_dynamo({"PK": f"POULE#{pid}", "SK": f"J#{j:03d}", "type": "classement",
                                   "saison": saison, "poule_id": str(pid), "nom": c.get("nom"),
                                   "journee": j, "lignes": lignes, "maj": _now()}))


# --------------------------------------------------------------------------- verrou

VERROU = {"PK": "VERROU", "SK": "GENERATION"}


def prendre_verrou(tbl, duree=300):
    """Écriture conditionnelle atomique : une seule génération à la fois. Le verrou expire
    tout seul après `duree` secondes (durée maximale de la Lambda) si un passage plante."""
    from botocore.exceptions import ClientError
    now = int(time.time())
    try:
        tbl.put_item(Item={**VERROU, "expire": now + duree},
                     ConditionExpression="attribute_not_exists(PK) OR expire < :now",
                     ExpressionAttributeValues={":now": now})
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def rendre_verrou(tbl):
    tbl.delete_item(Key=VERROU)


# --------------------------------------------------------------------------- lecture

def _tout(appel, **kw):
    items, dernier = [], None
    while True:
        if dernier:
            kw["ExclusiveStartKey"] = dernier
        r = appel(**kw)
        items += r.get("Items", [])
        dernier = r.get("LastEvaluatedKey")
        if not dernier:
            return [_python(i) for i in items]


def saisons(tbl):
    from boto3.dynamodb.conditions import Key
    return sorted((i["saison"] for i in _tout(tbl.query, KeyConditionExpression=Key("PK").eq("SAISONS"))),
                  reverse=True)


def contenu_saison(tbl, saison, prefixe=""):
    from boto3.dynamodb.conditions import Key
    cond = Key("PK").eq(f"SAISON#{saison}")
    return _tout(tbl.query, KeyConditionExpression=cond & Key("SK").begins_with(prefixe) if prefixe else cond)


def matchs_equipe(tbl, saison, cle):
    from boto3.dynamodb.conditions import Key
    return _tout(tbl.query, IndexName="GSI1", KeyConditionExpression=Key("GSI1PK").eq(f"EQUIPE#{saison}#{cle}"))


def classements_poule(tbl, pid):
    from boto3.dynamodb.conditions import Key
    return _tout(tbl.query, KeyConditionExpression=Key("PK").eq(f"POULE#{pid}"))


# --------------------------------------------------------------------------- statistiques

def bilan(matchs):
    """Bilan d'une liste de rencontres jouées : V, D, N, points marqués et encaissés."""
    b = {"joues": 0, "victoires": 0, "defaites": 0, "nuls": 0, "marques": 0, "encaisses": 0}
    for m in matchs:
        if not m.get("joue") or m.get("score_vga") is None or m.get("score_adv") is None:
            continue
        sv, sa = int(m["score_vga"]), int(m["score_adv"])
        b["joues"] += 1
        b["marques"] += sv
        b["encaisses"] += sa
        b["victoires" if sv > sa else "defaites" if sv < sa else "nuls"] += 1
    b["difference"] = b["marques"] - b["encaisses"]
    b["pourcentage"] = round(100 * b["victoires"] / b["joues"]) if b["joues"] else None
    return b


def serie(matchs):
    """Série en cours (« V3 » : trois victoires de suite, « D1 »…), du plus récent au plus ancien."""
    joues = sorted((m for m in matchs if m.get("joue") and m.get("score_vga") is not None),
                   key=lambda m: (m["date"], m.get("heure") or ""), reverse=True)
    if not joues:
        return None
    res = lambda m: "V" if m["score_vga"] > m["score_adv"] else "D" if m["score_vga"] < m["score_adv"] else "N"
    premier, n = res(joues[0]), 0
    for m in joues:
        if res(m) != premier:
            break
        n += 1
    return f"{premier}{n}"


def stats_club(matchs, equipes):
    """Statistiques du club sur une saison."""
    joues = [m for m in matchs if m.get("joue") and m.get("score_vga") is not None]

    def groupe(cle):
        out = {}
        for m in joues:
            out.setdefault(cle(m), []).append(m)
        return {k: bilan(v) for k, v in sorted(out.items(), key=lambda kv: str(kv[0]))}

    ecart = lambda m: int(m["score_vga"]) - int(m["score_adv"])
    resume = lambda m: {k: m.get(k) for k in ("id", "date", "equipe", "equipe_vga", "categorie", "sexe",
                                               "adversaire", "score_vga", "score_adv", "domicile")}
    par_equipe = {}
    for m in matchs:
        par_equipe.setdefault(m.get("equipe"), []).append(m)
    classement_equipes = sorted(
        ({"cle": e["cle"], "nom": e.get("nom"), "categorie": e.get("categorie"), "sexe": e.get("sexe"),
          **bilan(par_equipe.get(e["cle"], [])), "serie": serie(par_equipe.get(e["cle"], []))} for e in equipes),
        key=lambda e: (-(e["pourcentage"] or -1), -e["difference"]))
    return {
        "global": bilan(joues),
        "a_jouer": sum(1 for m in matchs if not m.get("joue")),
        "par_sexe": groupe(lambda m: m.get("sexe")),
        "par_categorie": groupe(lambda m: m.get("categorie")),
        "domicile_exterieur": groupe(lambda m: "domicile" if m.get("domicile") else "exterieur"),
        "par_mois": groupe(lambda m: m["date"][:7]),
        "plus_larges_victoires": [resume(m) for m in sorted(joues, key=ecart, reverse=True)[:5] if ecart(m) > 0],
        "equipes": classement_equipes,
    }
