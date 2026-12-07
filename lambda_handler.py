"""Point d'entrée AWS Lambda : génère la page et la dépose dans le bucket S3."""
import json
import os
from pathlib import Path

import boto3

import generate

TYPES = {".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8"}
ETAT_KEY = "etat-classements.json"  # classements vus au passage précédent (pour les flèches de tendance)


def handler(event, context):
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
    out = Path("/tmp/site/index.html")
    generate.render(data, out)
    for f in out.parent.iterdir():
        if f.name == ETAT_KEY:
            continue
        s3.upload_file(str(f), bucket, f.name, ExtraArgs={
            "ContentType": TYPES.get(f.suffix, "application/octet-stream"),
            "CacheControl": "public, max-age=300",
        })
    s3.put_object(Bucket=bucket, Key=ETAT_KEY, Body=json.dumps(etat).encode(),
                  ContentType="application/json")
    return {"matchs": len(data["matchs"]), "weekend": data["weekend"],
            "classements": len(data.get("classements", {}))}
