"""Point d'entrée AWS Lambda : génère la page et la dépose dans le bucket S3."""
import json
import os
import time
from pathlib import Path

import boto3

import generate
import stockage

TYPES = {".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8"}
ETAT_KEY = "etat-classements.json"  # classements vus au passage précédent (pour les flèches de tendance)
DELAI_MIN = 180  # bouton « Mettre à jour » : au plus une interrogation de la FFBB toutes les 3 minutes


def _url_publique(context):
    """Adresse de la fonction (URL de fonction Lambda), injectée dans la page pour le bouton."""
    try:
        return boto3.client("lambda").get_function_url_config(FunctionName=context.function_name)["FunctionUrl"]
    except Exception:  # noqa: BLE001
        return ""


def _reponse(code, corps):
    return {"statusCode": code, "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
            "body": json.dumps(corps)}


def _verrou():
    """Table de la base si le verrou est pris, None si une génération tourne déjà, False sans base."""
    if not os.environ.get(stockage.TABLE_ENV):
        return False
    tbl = stockage.table()
    return tbl if stockage.prendre_verrou(tbl) else None


def handler(event, context):
    bouton = isinstance(event, dict) and "http" in (event.get("requestContext") or {})
    if bouton:
        s3 = boto3.client("s3")
        maj = None
        try:
            tete = s3.head_object(Bucket=os.environ["BUCKET"], Key="index.html")
            maj = tete["Metadata"].get("maj") or tete["LastModified"].isoformat()
            if time.time() - tete["LastModified"].timestamp() < DELAI_MIN:
                return _reponse(429, {"maj": maj, "recent": True})
        except Exception:  # noqa: BLE001
            pass
        verrou = _verrou()
        if verrou is None:  # appels simultanés : un seul interroge la FFBB
            return _reponse(429, {"maj": maj, "en_cours": True})
        try:
            res = generer({}, context)
        finally:
            if verrou:
                stockage.rendre_verrou(verrou)
        boto3.client("cloudfront").create_invalidation(
            DistributionId=os.environ["DISTRIBUTION_ID"],
            InvalidationBatch={"Paths": {"Quantity": 2, "Items": ["/", "/index.html"]},
                               "CallerReference": str(time.time())})
        return _reponse(200, res)
    # passage planifié : il a toujours lieu, mais bloque le bouton pendant qu'il tourne
    verrou = _verrou()
    try:
        return generer(event, context)
    finally:
        if verrou:
            stockage.rendre_verrou(verrou)


def generer(event, context):
    day = generate.today_paris()
    if isinstance(event, dict) and event.get("date"):
        day = generate.dt.date.fromisoformat(event["date"])
    s3 = boto3.client("s3")
    bucket = os.environ["BUCKET"]
    try:
        etat = json.loads(s3.get_object(Bucket=bucket, Key=ETAT_KEY)["Body"].read())
    except Exception:  # noqa: BLE001  (premier passage : pas encore d'état)
        etat = {}
    data = generate.fetch(day, etat)
    base = enregistrer(data, day, event)
    data["refresh_url"] = _url_publique(context)
    out = Path("/tmp/site/index.html")
    generate.render(data, out)
    for f in out.parent.iterdir():
        if f.name == ETAT_KEY:
            continue
        s3.upload_file(str(f), bucket, f.name, ExtraArgs={
            "ContentType": TYPES.get(f.suffix, "application/octet-stream"),
            "CacheControl": "public, max-age=300",
            "Metadata": {"maj": data["maj"]},
        })
    s3.put_object(Bucket=bucket, Key=ETAT_KEY, Body=json.dumps(etat).encode(),
                  ContentType="application/json")
    return {"maj": data["maj"], "matchs": len(data["matchs"]), "weekend": data["weekend"],
            "classements": len(data.get("classements", {})), "base": base}


def enregistrer(data, day, event):
    """Copie les matchs et classements du passage dans la base (une panne ici ne bloque pas la page).
    Avec {"synchro": "saison"} (planification du lundi), toute la saison est relue à la FFBB."""
    if not os.environ.get(stockage.TABLE_ENV):
        return None
    try:
        tbl = stockage.table()
        stockage.enregistrer_matchs(tbl, data["courant"]["matchs"] + data["a_venir"]["matchs"])
        stockage.enregistrer_classements(tbl, data.get("classements") or {}, day)
        res = {"ok": True}
        if isinstance(event, dict) and event.get("synchro") == "saison":
            import synchro
            res["synchro"] = synchro.synchroniser(tbl, log=lambda *a: print(*a))
        return res
    except Exception as e:  # noqa: BLE001
        print(f"Base de données : enregistrement impossible ({e!r})")
        return {"ok": False, "erreur": repr(e)}
