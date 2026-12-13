"""Standortradar: Bäckereien in Norddeutschland aus OpenStreetMap, mit
Veränderungen gegenüber dem letzten Abzug. OSM-Änderungen können auch reine
Kartierungsänderungen sein – im Dashboard so ausgewiesen."""
from __future__ import annotations

import re
from collections import Counter


def kette(rec: dict) -> str:
    name = rec.get("b") or rec.get("n") or ""
    name = re.sub(r"['’`´]s\b", "s", name)
    name = re.sub(r"(?i)\b(bäckerei|baeckerei|backshop|backstube|konditorei|café|cafe|die|gmbh|& co\.? kg|kg)\b", " ", name)
    name = re.sub(r"[^\wäöüÄÖÜß\- ]", " ", name)
    return re.sub(r"\s+", " ", name).strip().title()


def auswerten(laender: dict, vorher: dict | None, max_liste: int = 60) -> dict:
    """laender: {land: {baeckereien: {id: rec}, supermaerkte, discounter}}"""
    zaehlung, punkte, ketten = [], [], Counter()
    alle = {}
    for land, d in laender.items():
        b = d["baeckereien"]
        zaehlung.append({"land": land, "baeckereien": len(b), "discounter": d["discounter"],
                         "supermaerkte": d["supermaerkte"]})
        for i, rec in b.items():
            alle[i] = {**rec, "land": land}
            k = kette(rec)
            if k:
                ketten[k] += 1
    top = [{"name": k, "filialen": n} for k, n in ketten.most_common(12) if n >= 5]
    topnamen = {t["name"] for t in top}
    for i, rec in alle.items():
        punkte.append([rec["lat"], rec["lon"], rec.get("n") or "Bäckerei", rec["land"], 1 if kette(rec) in topnamen else 0])

    neu, weg = [], []
    if vorher:
        alt = {i: {**r, "land": land} for land, d in vorher["laender"].items() for i, r in d.items()}
        neu = [{"id": i, **alle[i]} for i in alle if i not in alt]
        weg = [{"id": i, **alt[i]} for i in alt if i not in alle]
    zaehlung.sort(key=lambda z: -z["baeckereien"])
    gesamt_disc = None if any(z["discounter"] is None for z in zaehlung) else sum(z["discounter"] for z in zaehlung)
    return {
        "zaehlung": zaehlung,
        "summe": sum(z["baeckereien"] for z in zaehlung),
        "discounter_summe": gesamt_disc,
        "ketten": top,
        "punkte": punkte,
        "vergleich_mit": vorher.get("datum") if vorher else None,
        "neu": sorted(neu, key=lambda r: (r["land"], r.get("o", "")))[:max_liste],
        "weg": sorted(weg, key=lambda r: (r["land"], r.get("o", "")))[:max_liste],
        "neu_anzahl": len(neu), "weg_anzahl": len(weg),
    }
