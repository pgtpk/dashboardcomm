"""Synthetische Daten nur für Entwicklung und Tests – im Dashboard als DEMO markiert."""
from __future__ import annotations

import math
import random
from datetime import date, timedelta

from . import index as ix
from .quellen import EUROSTAT_REIHEN, LAENDER


def _reihe(liste, form):
    return {m: round(100 * form(i), 2) for i, m in enumerate(liste)}


def demo_daten(heute: date) -> dict:
    rng = random.Random(3)
    liste = ix.monate("2018-01", ix.ym_plus(ix.ym(heute), -2))
    krise = lambda i, h, b=48: 1 + h * math.exp(-((i - b) / 7) ** 2)  # Spitze um 2022
    formen = {
        "ppi_mehl": lambda i: (1 + .004 * i) * krise(i, .45, 52),
        "ppi_nahrungsmittel": lambda i: 1 + .0035 * i + .12 * (i > 50),
        "ppi_brot": lambda i: 1 + .003 * i + .18 * (i > 54),
        "ppi_strom": lambda i: krise(i, 1.3, 56) * (1 + .002 * i),
        "ppi_gas": lambda i: krise(i, 2.0, 56) * (1 + .002 * i),
        "ppi_kraftstoff": lambda i: krise(i, .5, 53),
        "vpi_brot": lambda i: 1 + .0025 * i + .2 * (i > 58) * min(1, (i - 58) / 10),
    }
    reihen = {}
    for rid, f in formen.items():
        reihen[rid] = {"id": rid, "name": EUROSTAT_REIHEN[rid]["name"], "quelle": "DEMO", "auswahl": {"x": "synthetisch"},
                       "monat": {m: v * (1 + rng.gauss(0, .004)) for m, v in _reihe(liste, f).items()}}
    for rid, name, basis, h in (("weizen", "Brotweizen", 190, .7), ("roggen", "Roggen", 160, .6),
                                ("butter", "Butter", 420, .5), ("eier", "Eier (Bodenhaltung)", 150, .4),
                                ("zucker", "Weißzucker (EU-Durchschnitt)", 380, .6)):
        wochen, d = [], date(2018, 1, 1)
        i = 0
        while d < heute - timedelta(days=7):
            wochen.append((d.isoformat(), round(basis * krise(i / 4.3, h, 52) * (1 + rng.gauss(0, .01)), 2)))
            d += timedelta(days=7)
            i += 1
        monat = {}
        for w, v in wochen:
            monat.setdefault(w[:7], []).append(v)
        reihen[rid] = {"id": rid, "name": name, "quelle": "DEMO", "einheit": "€/t", "auswahl": {"x": "synthetisch"},
                       "woche": wochen, "monat": {k: sum(v) / len(v) for k, v in monat.items()}}
    osm = {}
    zentren = {"Hamburg": (53.55, 10.0, 600), "Bremen": (53.08, 8.8, 250), "Niedersachsen": (52.6, 9.3, 2600),
               "Schleswig-Holstein": (54.2, 9.8, 900), "Mecklenburg-Vorpommern": (53.8, 12.5, 500)}
    for land, (la, lo, n) in zentren.items():
        b = {f"n{land[:2]}{k}": {"n": rng.choice(["Bäckerei Junge", "Von Allwörden", "Bäckerei Müller", "Backshop", "Hof-Bäckerei"]),
                                 "b": "", "o": "", "p": "", "lat": la + rng.gauss(0, .5), "lon": lo + rng.gauss(0, .7)}
             for k in range(n // 10)}
        osm[land] = {"land": land, "baeckereien": b, "supermaerkte": n // 3, "discounter": n // 6}
    bgbl = [{"titel": "DEMO: Verordnung zur Anpassung der Höhe des Mindestlohns", "link": "https://www.recht.bund.de",
             "datum": heute.isoformat(), "text": "Mindestlohn"}]
    news = [{"titel": "DEMO: Bäckerei Beispiel aus Kiel ist insolvent", "link": "https://example.org", "datum": (heute - timedelta(days=12)).isoformat(),
             "quelle": "Demo", "text": ""},
            {"titel": "DEMO: Großbäckerei in Thüringen stellt Insolvenzantrag", "link": "https://example.org", "datum": (heute - timedelta(days=40)).isoformat(),
             "quelle": "Demo", "text": ""}]
    return {"reihen": reihen, "osm": osm, "bgbl": bgbl, "news": news}
