"""Tests de la base des résultats (DynamoDB simulée par moto) : python -m pytest tests"""
import copy
import json
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
import api_handler  # noqa: E402
import stockage as st  # noqa: E402

SAMPLE = json.loads((RACINE / "sample.json").read_text(encoding="utf-8"))


@pytest.fixture
def tbl(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-3")
    with mock_aws():
        db = boto3.resource("dynamodb", region_name="eu-west-3")
        t = db.create_table(
            TableName="t", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in ("PK", "SK", "GSI1PK", "GSI1SK")],
            KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}],
            GlobalSecondaryIndexes=[{"IndexName": "GSI1", "Projection": {"ProjectionType": "ALL"},
                                     "KeySchema": [{"AttributeName": "GSI1PK", "KeyType": "HASH"},
                                                   {"AttributeName": "GSI1SK", "KeyType": "RANGE"}]}])
        yield t


def matchs():
    ms = copy.deepcopy(SAMPLE["courant"]["matchs"] + SAMPLE["a_venir"]["matchs"])
    for i, m in enumerate(ms):
        m["id"] = str(1000 + i)
    return ms


def api(tbl, chemin, **qs):
    r = api_handler.handler({"rawPath": chemin, "queryStringParameters": qs or None,
                             "requestContext": {"http": {"method": "GET"}}}, None, tbl)
    return r["statusCode"], json.loads(r["body"])


def test_saison():
    assert st.saison_de("2026-09-12") == "2026-2027"
    assert st.saison_de("2027-03-01") == "2026-2027"
    assert st.saison_de("2027-07-01") == "2027-2028"


def test_cle_equipe_distingue_categories():
    a = st.cle_equipe({"categorie": "U13", "sexe": "F", "equipe_vga": "VIE AU GRAND AIR SAINT MAUR - 2"})
    b = st.cle_equipe({"categorie": "U15", "sexe": "F", "equipe_vga": "VIE AU GRAND AIR SAINT MAUR - 2"})
    assert a == "u13-f-vie-au-grand-air-saint-maur-2" and a != b


def test_pas_de_doublon_et_score_mis_a_jour(tbl):
    ms = matchs()
    st.enregistrer_matchs(tbl, ms)
    st.enregistrer_matchs(tbl, ms)
    stocke = st.contenu_saison(tbl, "2026-2027", "MATCH#")
    assert len(stocke) == len(ms)
    a_venir = next(m for m in ms if not m["joue"])
    a_venir.update(joue=True, score_vga=60, score_adv=50)
    st.enregistrer_matchs(tbl, [a_venir])
    lu = tbl.get_item(Key={"PK": "SAISON#2026-2027", "SK": f"MATCH#{a_venir['id']}"})["Item"]
    assert lu["score_vga"] == 60 and lu["joue"] is True
    assert st.saisons(tbl) == ["2026-2027"]


def test_tendance_depuis_la_base(tbl):
    pid, c = next(iter(SAMPLE["classements"].items()))
    c = copy.deepcopy(c)
    st.enregistrer_classements(tbl, {pid: c}, "2026-12-05")
    suivant = copy.deepcopy(c)
    suivant["journee"] += 1
    l0, l1 = suivant["lignes"][0], suivant["lignes"][1]
    l0["position"], l1["position"] = 2, 1
    st.enregistrer_classements(tbl, {pid: suivant}, "2026-12-12")
    assert l1["tendance"] == 1 and l0["tendance"] == -1
    assert len(st.classements_poule(tbl, pid)) == 2


def test_api(tbl):
    ms = matchs()
    st.enregistrer_matchs(tbl, ms)
    st.enregistrer_classements(tbl, copy.deepcopy(SAMPLE["classements"]), "2026-12-05")
    code, eqs = api(tbl, "/api/equipes")
    assert code == 200 and eqs["saison"] == "2026-2027" and eqs["equipes"]
    cle = eqs["equipes"][0]["cle"]
    code, fiche = api(tbl, f"/api/equipes/{cle}", saison="2026-2027")
    assert code == 200 and fiche["matchs"] and all(m["equipe"] == cle for m in fiche["matchs"])
    code, stats = api(tbl, "/api/stats")
    joues = [m for m in ms if m["joue"]]
    assert stats["global"]["joues"] == len(joues)
    assert stats["global"]["victoires"] == sum(m["score_vga"] > m["score_adv"] for m in joues)
    assert api(tbl, "/api/equipes/inconnue")[0] == 404
    pid = next(iter(SAMPLE["classements"]))
    assert api(tbl, f"/api/poules/{pid}/classements")[1]["journees"]


def test_serie():
    m = lambda d, a, b: {"date": d, "joue": True, "score_vga": a, "score_adv": b}
    assert st.serie([m("2026-10-01", 50, 60), m("2026-10-08", 70, 60), m("2026-10-15", 80, 60)]) == "V2"


def test_verrou(tbl):
    assert st.prendre_verrou(tbl) is True
    assert st.prendre_verrou(tbl) is False  # deuxième appel simultané refusé
    st.rendre_verrou(tbl)
    assert st.prendre_verrou(tbl) is True
    st.rendre_verrou(tbl)
    assert st.prendre_verrou(tbl, duree=-1) is True  # verrou expiré (Lambda plantée) : repris
    assert st.prendre_verrou(tbl) is True


def test_bouton_simultane(tbl, monkeypatch):
    import lambda_handler as lh
    monkeypatch.setenv("TABLE", "t")
    monkeypatch.setenv("BUCKET", "site-vga")
    boto3.client("s3", region_name="eu-west-3").create_bucket(
        Bucket="site-vga", CreateBucketConfiguration={"LocationConstraint": "eu-west-3"})
    st.prendre_verrou(tbl)  # une génération est en cours
    appels = []
    monkeypatch.setattr(lh, "generer", lambda e, c: appels.append(1))
    r = lh.handler({"requestContext": {"http": {"method": "POST"}}}, None)
    assert r["statusCode"] == 429 and json.loads(r["body"])["en_cours"] and not appels
