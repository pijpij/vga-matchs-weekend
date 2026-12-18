#!/usr/bin/env python3
"""Recopie dans la base toutes les rencontres VGA d'une saison (et les classements actuels de leurs poules).

Sert au rattrapage depuis septembre (à lancer sur le Mac, qui joint l'API FFBB) et à la
resynchronisation hebdomadaire de la Lambda (matchs reportés, scores saisis en retard).

    python synchro.py                      # saison en cours, table de la pile vga-matchs
    python synchro.py --saison 2026-2027 --table <nom> [--profile vga-match]
    python synchro.py --sans-classements   # seulement les matchs
"""
import argparse
import datetime as dt
import sys
import time
import urllib.error

import generate as g
import stockage as st


def _poli(f, *a):
    """Réessaie sur HTTP 429 (limite de débit de l'API FFBB)."""
    for essai in range(6):
        try:
            return f(*a)
        except urllib.error.HTTPError as e:
            if e.code != 429 or essai == 5:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 0) or 5 * (essai + 1))


def matchs_periode(base, token, cid, debut, fin):
    """Rencontres du club entre deux dates, par tranches de 15 jours (l'API plafonne à 300 lignes)."""
    out, d = {}, debut
    while d <= fin:
        f = min(d + dt.timedelta(days=14), fin)
        for m in _poli(g.fetch_weekend, base, token, cid, d, f):
            out[str(m["id"])] = m
        d = f + dt.timedelta(days=1)
        time.sleep(0.3)
    return sorted(out.values(), key=lambda m: (m["date"], m["heure"] or ""))


def synchroniser(tbl, saison=None, classements=True, log=print):
    saison = saison or st.saison_de(g.today_paris())
    debut, fin = st.bornes_saison(saison)
    base, token = g.connect()
    club = g.find_club(base, token)
    matchs = matchs_periode(base, token, club["id"], debut, fin)
    st.enregistrer_matchs(tbl, matchs)
    joues = sum(1 for m in matchs if m["joue"])
    log(f"Saison {saison} : {len(matchs)} rencontres enregistrées ({joues} jouées)")
    n = 0
    if classements:
        poules = sorted({m["poule_id"] for m in matchs if m.get("poule_id")})
        cl = {}
        for pid in poules:
            try:
                c = _poli(g.fetch_classement, base, token, pid, club["id"])
            except Exception as e:  # noqa: BLE001  (coupes : pas de classement)
                log(f"  poule {pid} : pas de classement ({e})")
                continue
            if c["lignes"]:
                cl[pid] = c
            time.sleep(0.3)
        st.enregistrer_classements(tbl, cl, g.today_paris())
        n = len(cl)
        log(f"Classements enregistrés : {n} poules sur {len(poules)}")
    return {"saison": saison, "matchs": len(matchs), "joues": joues, "classements": n}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--saison", help="AAAA-AAAA (défaut : saison en cours)")
    ap.add_argument("--table", help="nom de la table (défaut : sortie TableName de la pile vga-matchs)")
    ap.add_argument("--profile", default=None, help="profil AWS CLI (ex. vga-match)")
    ap.add_argument("--region", default="eu-west-3")
    ap.add_argument("--sans-classements", action="store_true")
    a = ap.parse_args()
    import boto3
    sess = boto3.Session(profile_name=a.profile, region_name=a.region)
    nom = a.table
    if not nom:
        sortie = sess.client("cloudformation").describe_stacks(StackName="vga-matchs")["Stacks"][0]["Outputs"]
        nom = next(o["OutputValue"] for o in sortie if o["OutputKey"] == "TableName")
    print("Table :", nom, file=sys.stderr)
    synchroniser(sess.resource("dynamodb").Table(nom), a.saison, not a.sans_classements)


if __name__ == "__main__":
    main()
