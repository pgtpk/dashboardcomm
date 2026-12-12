"""Fristenkalender (kuratiert) und Gesetzesradar (Bundesgesetzblatt, Stichwortfilter)."""
from __future__ import annotations

import re
from datetime import date


def kalender(fristen: list[dict], heute: date, horizont_tage: int = 550) -> list[dict]:
    out = []
    for f in fristen:
        d = date.fromisoformat(f["datum"])
        tage = (d - heute).days
        if -30 <= tage <= horizont_tage:
            out.append({**f, "tage": tage, "status": "läuft" if tage < 0 else "bald" if tage <= 45 else "geplant"})
    return sorted(out, key=lambda f: f["datum"])


def gesetzesradar(eintraege: list[dict], stichwoerter: list[str], heute: date | None = None, tage: int = 120) -> list[dict]:
    rx = re.compile(r"\b(" + "|".join(re.escape(s) for s in stichwoerter) + r")", re.I)
    treffer = []
    aus = re.compile(r"Schlüsselzahlen|Geltungsbereich|Meisterprüfung|Atomenergie", re.I)
    for e in eintraege:
        if aus.search(e["titel"]):
            continue
        if heute and e.get("datum"):
            try:
                if (heute - date.fromisoformat(e["datum"])).days > tage:
                    continue
            except ValueError:
                pass
        m = rx.findall(f"{e['titel']} {e['text']}")
        if m:
            treffer.append({**e, "stichwoerter": sorted({x.capitalize() for x in m})})
    return treffer
