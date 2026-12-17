#!/usr/bin/env python3
"""Récupère toutes les données utiles au bilan des équipes VGA (saison en cours).

Pour chaque championnat (pas les coupes) où joue une équipe VGA : la compétition, toutes ses
poules (pour comparer les « meilleurs 4e »), leurs classements et toutes leurs rencontres.
Écrit data/bilan-brut.json (à lancer sur une machine qui joint l'API FFBB).

    python outils/bilan_donnees.py [--out data/bilan-brut.json]
"""
import argparse
import datetime as dt
import json
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import generate as g  # noqa: E402
import time  # noqa: E402
import urllib.error  # noqa: E402

_get_json_brut = g.get_json


def _get_json_poli(url, token=None):
    """Espace les appels et réessaie sur HTTP 429 (limite de débit de l'API FFBB)."""
    for essai in range(6):
        time.sleep(0.4)
        try:
            return _get_json_brut(url, token)
        except urllib.error.HTTPError as e:
            if e.code != 429 or essai == 5:
                raise
            attente = int(e.headers.get("Retry-After") or 0) or 5 * (essai + 1)
            time.sleep(attente)


g.get_json = _get_json_poli

COMP_FIELDS = ["id", "nom", "code", "typeCompetition", "sexe", "categorie.code", "categorie.libelle",
               "idCompetitionPere", "competition_origine", "competition_origine_niveau",
               "phase_code", "organisateur.id", "organisateur.nom", "organisateur.code",
               "poules.id", "poules.nom"]
POULE_FIELDS = g.CLASSEMENT_FIELDS + [
    "rencontres.id", "rencontres.numeroJournee", "rencontres.nomEquipe1", "rencontres.nomEquipe2",
    "rencontres.resultatEquipe1", "rencontres.resultatEquipe2", "rencontres.joue",
    "rencontres.forfaitEquipe1", "rencontres.forfaitEquipe2", "rencontres.date_rencontre",
    "rencontres.horaire", "rencontres.idOrganismeEquipe1.id", "rencontres.idOrganismeEquipe2.id",
    "rencontres.idEngagementEquipe1.id", "rencontres.idEngagementEquipe2.id"]


def get_poule(base, token, pid):
    q = [("fields[]", f) for f in POULE_FIELDS] + [("deep[classements][_limit]", "100"),
                                                    ("deep[rencontres][_limit]", "500")]
    data = g.get_json(f"{base}items/ffbbserver_poules/{pid}?" + urllib.parse.urlencode(q), token)
    return data.get("data", data) if isinstance(data, dict) else data


def get_comp(base, token, cid):
    q = [("fields[]", f) for f in COMP_FIELDS] + [("deep[poules][_limit]", "100")]
    try:
        data = g.get_json(f"{base}items/ffbbserver_competitions/{cid}?" + urllib.parse.urlencode(q), token)
    except Exception as e:  # noqa: BLE001  (champ refusé : on retente avec le strict minimum)
        print(f"compétition {cid} : {e}, champs réduits", file=sys.stderr)
        q = [("fields[]", f) for f in ["id", "nom", "code", "typeCompetition", "poules.id", "poules.nom",
                                        "idCompetitionPere", "phase_code"]]
        data = g.get_json(f"{base}items/ffbbserver_competitions/{cid}?" + urllib.parse.urlencode(q), token)
    return data.get("data", data) if isinstance(data, dict) else data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "data" / "bilan-brut.json"))
    a = ap.parse_args()
    base, token = g.connect()
    club = g.find_club(base, token)
    cid = str(club["id"])
    day = g.today_paris()
    an = day.year if day.month >= 8 else day.year - 1
    flt = {"_and": [
        {"date_rencontre": {"_between": [f"{an}-08-01T00:00:00", f"{an + 1}-07-31T23:59:59"]}},
        {"_or": [{"idOrganismeEquipe1": {"_eq": cid}}, {"idOrganismeEquipe2": {"_eq": cid}}]},
    ]}
    fields = ["id", "date_rencontre", "nomEquipe1", "nomEquipe2", "resultatEquipe1", "resultatEquipe2",
              "joue", "numeroJournee", "idOrganismeEquipe1.id", "idPoule.id", "idPoule.nom",
              "competitionId.id", "competitionId.nom", "competitionId.code", "competitionId.typeCompetition"]
    rows = g.items(base, token, "ffbbserver_rencontres", filter=flt, fields=fields, limit="2000",
                   sort="date_rencontre")
    print(f"{len(rows)} rencontres VGA sur la saison", file=sys.stderr)
    comps = {}
    for r in rows:
        c = r.get("competitionId") or {}
        if c.get("id"):
            comps.setdefault(str(c["id"]), c)
    out = {"club": club, "extrait_le": dt.datetime.now(dt.timezone.utc).isoformat(), "saison": f"{an}-{an + 1}",
           "rencontres_vga": rows, "competitions": {}, "poules": {}}
    for k, c in comps.items():
        try:
            comp = get_comp(base, token, k)
        except Exception as e:  # noqa: BLE001
            print(f"compétition {k} ({c.get('nom')}) indisponible : {e}", file=sys.stderr)
            comp = dict(c)
        out["competitions"][k] = comp
        # Compétitions filles (finales, phases suivantes) déjà créées
        try:
            filles = g.items(base, token, "ffbbserver_competitions", filter={"idCompetitionPere": {"_eq": k}},
                             fields=["id", "nom", "code", "phase_code"], limit="20")
            comp["_filles"] = filles
        except Exception as e:  # noqa: BLE001
            print(f"filles de {k} : {e}", file=sys.stderr)
        if str(comp.get("typeCompetition") or c.get("typeCompetition") or "").upper() == "COUPE":
            continue
        pids = [str(p.get("id")) for p in comp.get("poules") or [] if isinstance(p, dict) and p.get("id")]
        pids += [str((r.get("idPoule") or {}).get("id")) for r in rows
                 if str((r.get("competitionId") or {}).get("id")) == k and (r.get("idPoule") or {}).get("id")]
        for pid in dict.fromkeys(pids):
            if pid in out["poules"]:
                continue
            try:
                p = get_poule(base, token, pid)
                p["_competition"] = k
                out["poules"][pid] = p
            except Exception as e:  # noqa: BLE001
                print(f"poule {pid} indisponible : {e}", file=sys.stderr)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(out['competitions'])} compétitions, {len(out['poules'])} poules -> {a.out}")


if __name__ == "__main__":
    main()
