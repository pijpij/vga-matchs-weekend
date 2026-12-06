"""Point d'entrée AWS Lambda : génère la page et la dépose dans le bucket S3."""
import os
from pathlib import Path

import boto3

import generate

TYPES = {".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8"}


def handler(event, context):
    day = generate.today_paris()
    if isinstance(event, dict) and event.get("date"):
        day = generate.dt.date.fromisoformat(event["date"])
    data = generate.fetch(day)
    out = Path("/tmp/site/index.html")
    generate.render(data, out)
    s3 = boto3.client("s3")
    bucket = os.environ["BUCKET"]
    for f in out.parent.iterdir():
        s3.upload_file(str(f), bucket, f.name, ExtraArgs={
            "ContentType": TYPES.get(f.suffix, "application/octet-stream"),
            "CacheControl": "public, max-age=300",
        })
    return {"matchs": len(data["matchs"]), "weekend": data["weekend"]}
