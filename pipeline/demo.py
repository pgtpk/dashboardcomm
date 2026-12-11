"""Synthetische Demo-Daten, damit Dashboard und Logik ohne Netzwerk vorführbar
sind. Szenario: trockene Regenzeit im Südosten Brasiliens und anhaltende
Dürre in Andalusien. Alles wird im Dashboard deutlich als DEMO markiert."""
from __future__ import annotations

import math
import random
from datetime import date, timedelta

from .climatology import doy_index

SZENARIO = {  # Faktor auf den Niederschlag der letzten Tage
    "kaffee": {"sul_de_minas": (0.42, 75), "mogiana": (0.45, 75), "cerrado": (0.5, 75),
               "matas_minas": (0.62, 75), "espirito_santo": (0.66, 75)},
    "olivenoel": {"jaen": (0.55, 200), "cordoba": (0.57, 200), "sevilla": (0.6, 200),
                  "la_mancha": (0.7, 200), "sfax": (0.7, 200)},
}


def _saison(monat_peak: int, d: int) -> float:
    """Kosinus-Saison 0..1 mit Maximum im Monat `monat_peak` (d = Tag 0..365)."""
    return 0.5 + 0.5 * math.cos(2 * math.pi * (d - (monat_peak - 0.5) * 30.5) / 366)


def _klima_profil(region: dict) -> dict:
    land = region["land"]
    precip, tmin, tmax = [], [], []
    for d in range(366):
        if land == "BR":
            p = 0.4 + 7.5 * _saison(1, d) ** 2; tx = 26 + 3 * _saison(2, d); tn = 11 + 7 * _saison(2, d)
        elif land == "VN":
            p = 0.4 + 9 * _saison(8, d) ** 2; tx = 27 + 4 * _saison(4, d); tn = 16 + 4 * _saison(6, d)
        elif land in ("ES", "PT", "IT", "GR", "TN", "TR", "MA"):
            p = 0.1 + 2.2 * _saison(12, d) ** 1.5; tx = 14 + 20 * _saison(7, d); tn = 3 + 16 * _saison(7, d)
        elif land == "HN":
            p = 0.8 + 6 * _saison(8, d); tx = 26 + 3 * _saison(4, d); tn = 14 + 3 * _saison(6, d)
        elif land == "ET":
            p = 0.8 + 5 * _saison(7, d); tx = 25 + 3 * _saison(2, d); tn = 11 + 2 * _saison(4, d)
        else:  # CO, ID, UG – tropisch feucht
            p = 3 + 3 * _saison(4, d) + 2 * _saison(10, d); tx = 28; tn = 17
        precip.append(round(p, 2)); tmin.append(round(tn, 1)); tmax.append(round(tx, 1))
    return {"precip": precip, "tmin": tmin, "tmax": tmax, "zeitraum": "DEMO"}


def _wetter(region: dict, klima: dict, heute: date, tage: int, faktor: tuple | None, rng: random.Random) -> list[dict]:
    out = []
    for i in range(-tage, 17):
        d = heute + timedelta(days=i)
        j = doy_index(d)
        mittel = klima["precip"][j]
        if faktor and i >= -faktor[1]:
            mittel *= faktor[0]
        regen = rng.expovariate(1 / (mittel * 2.5)) if rng.random() < 0.4 and mittel > 0 else 0.0
        out.append({"date": d, "precip": round(regen, 1),
                    "tmin": round(klima["tmin"][j] + rng.gauss(0, 1.5), 1),
                    "tmax": round(klima["tmax"][j] + rng.gauss(0, 1.8), 1),
                    "forecast": i > 0})
    return out


def _walk(start: float, tage: int, heute: date, schluss_trend: float, rng: random.Random, vol: float):
    werte, v = [], start
    tage_liste = [heute - timedelta(days=tage - i) for i in range(tage + 1)]
    for n, d in enumerate(tage_liste):
        if d.weekday() >= 5:
            continue
        drift = schluss_trend / 20 if n > tage - 28 else 0.0
        v *= 1 + drift + rng.gauss(0, vol)
        werte.append((d, round(v, 2)))
    return werte


def _monat(daily):
    buckets = {}
    for d, v in daily:
        buckets.setdefault(date(d.year, d.month, 1), []).append(v)
    return [(k, round(sum(v) / len(v), 2)) for k, v in sorted(buckets.items())][:-1]


def demo_daten(karten: list[dict], heute: date) -> dict:
    rng = random.Random(7)
    wetter, klima = {}, {}
    for karte in karten:
        wetter[karte["id"]], klima[karte["id"]] = {}, {}
        for r in karte["regionen"]:
            k = _klima_profil(r)
            klima[karte["id"]][r["id"]] = k
            f = SZENARIO.get(karte["id"], {}).get(r["id"])
            wetter[karte["id"]][r["id"]] = _wetter(r, k, heute, 200, f, rng)

    arabica = _walk(240, 730, heute, 0.055, rng, 0.012)
    robusta = _walk(160, 730, heute, 0.03, rng, 0.012)
    oliv_tag = _walk(5200, 3900, heute, 0.0, rng, 0.006)
    preise = {
        "kaffee": {"arabica": {"tag": arabica, "monat": _monat(arabica)},
                   "robusta": {"tag": robusta, "monat": _monat(robusta)}},
        "olivenoel": {"olivenoel": {"tag": None, "monat": _monat(oliv_tag)}},
    }
    fx = {"USD": [(heute - timedelta(days=i), round(1.08 + 0.02 * math.sin(i / 60), 4)) for i in range(800, -1, -1)],
          "BRL": [(heute - timedelta(days=i), round(6.0 + 0.2 * math.sin(i / 45), 4)) for i in range(800, -1, -1)]}
    enso = {"phase": "la_nina", "label": "La Niña", "anomalie": -0.6, "saison": "DEMO",
            "verlauf": [{"saison": s, "jahr": heute.year, "anomalie": a} for s, a in
                        zip(["JFM", "FMA", "MAM", "AMJ", "MJJ", "JJA", "JAS", "ASO", "SON"],
                            [-0.1, 0.0, 0.1, 0.0, -0.1, -0.3, -0.4, -0.5, -0.6])]}
    gdacs = [{"titel": "DEMO – Dürrewarnung Südost-Brasilien", "link": "https://www.gdacs.org/", "typ": "DR",
              "stufe": "Orange", "lat": -20.5, "lon": -45.5, "datum": heute.isoformat()}]
    return {"wetter": wetter, "klima": klima, "fx": fx, "preise": preise, "enso": enso, "gdacs": gdacs}
