"""Laden der Commodity Cards und Beschaffungsdaten."""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
SITE_DATA_DIR = ROOT / "site" / "data"


def lade_karten() -> list[dict]:
    karten = []
    for p in sorted((CONFIG_DIR / "commodities").glob("*.yaml")):
        karte = yaml.safe_load(p.read_text(encoding="utf-8"))
        # YAML liest Schwellen-Schlüssel als int – sicherstellen
        for regel in karte["regeln"]:
            regel["schwellen"] = {int(k): float(v) for k, v in regel["schwellen"].items()}
        karte["massnahmen"] = {int(k): v for k, v in karte["massnahmen"].items()}
        karten.append(karte)
    return karten


def lade_beschaffung() -> dict:
    p = CONFIG_DIR / "beschaffung.yaml"          # echte Daten (nicht im Repo)
    if not p.exists():
        p = CONFIG_DIR / "beschaffung_beispiel.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def alle_regionen() -> list[dict]:
    out = []
    for karte in lade_karten():
        for r in karte["regionen"]:
            out.append({**r, "key": f"{karte['id']}/{r['id']}", "rohstoff": karte["id"]})
    return out


def max_vergangen_tage(karte: dict) -> int:
    return max(r["fenster"]["vergangen_tage"] for r in karte["regeln"])
