"""Klimanormale je Region: mittlerer Tagesniederschlag sowie mittlere Tmin/Tmax je
Kalendertag (31-Tage-Glättung). Grundlage ist ERA5 über Open-Meteo.

Aufruf:  python -m pipeline.climatology            (fehlende Regionen ergänzen)
         python -m pipeline.climatology --neu       (alles neu berechnen)

Die Datei data/klimanormale.json wird ins Repo committet; der Lauf ist nur
einmalig bzw. jährlich nötig. Bei Erreichen des Open-Meteo-Limits wird der
Fortschritt gespeichert – den Workflow dann einfach erneut starten."""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

from . import config
from .sources import fetch_weather_archive

START, END = date(2001, 1, 1), date(2025, 12, 31)
PFAD = config.DATA_DIR / "klimanormale.json"


def doy_index(d: date) -> int:
    """Kalendertag 0..365 mit festem Platz für den 29.2. (Index 59)."""
    jan1 = date(d.year, 1, 1)
    idx = (d - jan1).days
    leap = d.year % 4 == 0 and (d.year % 100 != 0 or d.year % 400 == 0)
    if not leap and idx >= 59:
        idx += 1
    return idx


def _smooth(values: list[float], half: int = 15) -> list[float]:
    n = len(values)
    out = []
    for i in range(n):
        window = [values[(i + k) % n] for k in range(-half, half + 1)]
        out.append(sum(window) / len(window))
    return out


def build_from_days(days: list[dict]) -> dict:
    sums = {k: [0.0] * 366 for k in ("precip", "tmin", "tmax")}
    counts = [0] * 366
    for row in days:
        if row["precip"] is None or row["tmin"] is None or row["tmax"] is None:
            continue
        i = doy_index(row["date"])
        counts[i] += 1
        for k in sums:
            sums[k][i] += row[k]
    out = {}
    for k in sums:
        raw = [sums[k][i] / counts[i] if counts[i] else None for i in range(366)]
        # Lücken (z. B. 29.2. bei kurzen Reihen) mit Nachbarwerten füllen
        for i in range(366):
            if raw[i] is None:
                raw[i] = raw[i - 1] if raw[i - 1] is not None else 0.0
        out[k] = [round(v, 2) for v in _smooth(raw)]
    out["zeitraum"] = f"{START.year}–{END.year}"
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--neu", action="store_true")
    ap.add_argument("--pause", type=float, default=45.0, help="Sekunden zwischen Abrufen (Open-Meteo-Limit)")
    args = ap.parse_args(argv)

    bestand = {} if args.neu or not PFAD.exists() else json.loads(PFAD.read_text())
    punkte = config.alle_regionen()
    offen = [r for r in punkte if r["key"] not in bestand]
    print(f"{len(offen)} von {len(punkte)} Regionen fehlen.")
    for n, reg in enumerate(offen):
        try:
            days = fetch_weather_archive(reg["lat"], reg["lon"], START, END)
        except Exception as exc:  # Limit oder Netzwerk: Fortschritt sichern
            print(f"Abbruch bei {reg['key']}: {exc}", file=sys.stderr)
            break
        bestand[reg["key"]] = build_from_days(days)
        PFAD.parent.mkdir(parents=True, exist_ok=True)
        PFAD.write_text(json.dumps(bestand, separators=(",", ":")))
        print(f"✓ {reg['key']} ({len(days)} Tage)")
        if n < len(offen) - 1:
            time.sleep(args.pause)
    fehlend = [r["key"] for r in punkte if r["key"] not in bestand]
    if fehlend:
        print("Noch offen:", ", ".join(fehlend))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
