#!/usr/bin/env python3
"""Construit bilan.json (onglet « Bilan » de la page) à partir de :
  - data/bilan-brut.json   : données FFBB extraites par outils/bilan_donnees.py ;
  - data/bilan-textes.json : la partie rédigée (qualification, parcours, avis), une entrée par poule VGA.

Les chiffres (classement, bilan, forme) viennent de la FFBB ; seuls les textes sont écrits à la main.

    python outils/bilan_construire.py
"""
import json
import re
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
import generate as g  # noqa: E402

CAT = {"SE": "Seniors", "VE": "Seniors"}


def num(v):
    return g.num(v)


def main():
    brut = json.loads((RACINE / "data" / "bilan-brut.json").read_text(encoding="utf-8"))
    textes = json.loads((RACINE / "data" / "bilan-textes.json").read_text(encoding="utf-8"))
    cid = str(brut["club"]["id"])
    equipes = []
    for pid, t in textes["equipes"].items():
        p = brut["poules"][pid]
        comp = brut["competitions"][p["_competition"]]
        code_cat = str((comp.get("categorie") or {}).get("code") or "").upper()
        cat = CAT.get(code_cat) or code_cat or g.classify(comp.get("nom") or "")[0]
        sexe = "F" if str(comp.get("sexe") or "").upper().startswith("F") else "M"
        lignes = []
        for c in p.get("classements") or []:
            eng = c.get("idEngagement") or {}
            nom = eng.get("nom") if isinstance(eng, dict) else ""
            if c.get("horsClassement") or not nom or (num(c.get("matchJoues")) or 0) == 0:
                continue  # exempt ou équipe retirée
            org = c.get("organisme") or {}
            lignes.append({
                "engagement": str(eng.get("id") or ""), "nom": nom,
                "vga": str(org.get("id") if isinstance(org, dict) else org) == cid,
                "position": num(c.get("position")), "points": num(c.get("points")),
                "joues": num(c.get("matchJoues")), "gagnes": num(c.get("gagnes")), "perdus": num(c.get("perdus")),
                "marques": num(c.get("paniersMarques")), "encaisses": num(c.get("paniersEncaisses")),
                "difference": num(c.get("difference")), "tendance": 0})
        lignes.sort(key=lambda l: l["position"] or 99)
        # Rencontres VGA jouées dans cette poule, dans l'ordre chronologique
        jouees, nom_vga = [], None
        for r in sorted(p.get("rencontres") or [], key=lambda r: str(r.get("date_rencontre"))):
            o1 = str((r.get("idOrganismeEquipe1") or {}).get("id"))
            o2 = str((r.get("idOrganismeEquipe2") or {}).get("id"))
            if cid not in (o1, o2) or not r.get("joue"):
                continue
            dom = o1 == cid
            nom_vga = r.get("nomEquipe1") if dom else r.get("nomEquipe2")
            s1, s2 = num(r.get("resultatEquipe1")), num(r.get("resultatEquipe2"))
            if s1 is None or s2 is None or (s1 == 0 and s2 == 0):
                continue  # 0-0 : forfait, vainqueur non indiqué dans la rencontre
            sv, sa = (s1, s2) if dom else (s2, s1)
            jouees.append("V" if sv > sa else "D" if sv < sa else "N")
        m = re.search(r"-\s*(\d)\s*$", nom_vga or "")
        equipe = "VGA Saint-Maur" + (f" {m.group(1)}" if m else "")
        nom_comp = comp.get("nom") or ""
        org = str((comp.get("organisateur") or {}).get("code") or "").upper()
        echelon = "National" if org == "FEDE" else "Régional" if org.startswith("IDF") or org == "IDF" else "Départemental"
        phase = g.type_competition(nom_comp).get("phase") or ""
        m2 = re.search(r"(\d)$", phase)
        division = t.get("division") or (
            ("1re division" if m2.group(1) == "1" else f"{m2.group(1)}e division") if m2 else "Sans division")
        equipes.append({
            "poule_id": pid, "moment": t.get("moment", "brassage"), "categorie": cat, "sexe": sexe,
            "titre": t.get("titre"), "court": t.get("court"), "echelon": echelon, "division": division, "equipe": t.get("equipe") or equipe,
            "niveau": t.get("niveau") or g.type_competition(nom_comp)["libelle"], "poule": p.get("nom"),
            "classement": {"nom": f"{nom_comp} · {p.get('nom')}",
                           "journee": max((l["joues"] or 0) for l in lignes) if lignes else None, "lignes": lignes},
            "forme": jouees[-5:], "qualification": t["qualification"],
            "parcours": t.get("parcours"), "avis": t.get("avis")})
    out = {k: v for k, v in textes.items() if k not in ("equipes", "archives_mi_saison")}
    out["donnees_du"] = brut.get("extrait_le")
    out["equipes"] = equipes
    (RACINE / "bilan.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(equipes)} équipes -> bilan.json")


if __name__ == "__main__":
    main()
