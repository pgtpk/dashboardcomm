"""Backtest an historischen Ereignissen: Hätte das System zum Stichtag eine
Hypothese erzeugt, und wie hat sich der Weltmarktpreis danach entwickelt?

    python -m pipeline.backtest              # alle Fälle neu rechnen
    python -m pipeline.backtest --wenn-fehlt # nur, wenn noch kein Ergebnis existiert

Wetter: ERA5-Archiv, strikt nur Tage bis zum Stichtag (kein Blick in die Zukunft,
keine Prognose – das System hätte damals zusätzlich eine Prognose gehabt).
Preis: IMF-Monatsmittel (FRED). Referenz ist der Vormonat des Stichtags, weil
der Stichtagsmonat das Ereignis bereits enthält."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, timedelta

from . import config, sources
from .hypotheses import erzeuge_hypothese, wert_am
from .signals import STUFEN, bewerte_rohstoff

FAELLE = [
    {"id": "kaffee-frost-2021", "rohstoff": "kaffee", "stichtag": "2021-07-22",
     "titel": "Frost in Minas Gerais, Juli 2021",
     "beschreibung": "Schwerster Frost in den brasilianischen Arabica-Gebieten seit 1994 (20. Juli 2021)."},
    {"id": "kaffee-duerre-2014", "rohstoff": "kaffee", "stichtag": "2014-02-10",
     "titel": "Dürre in der Regenzeit, Jan/Feb 2014",
     "beschreibung": "Ausbleibender Regen in der Kirschentwicklung im Südosten Brasiliens."},
    {"id": "oliven-hitze-2023", "rohstoff": "olivenoel", "stichtag": "2023-05-10",
     "titel": "Dürre und Aprilhitze in Spanien, 2023",
     "beschreibung": "Zweites Dürrejahr in Folge, Hitzewelle Ende April während der Blüte."},
    {"id": "oliven-sommer-2022", "rohstoff": "olivenoel", "stichtag": "2022-07-25",
     "titel": "Hitzesommer und Dürre in Spanien, 2022",
     "beschreibung": "Rekordhitze im Juli 2022 bei bereits trockenen Böden."},
    {"id": "kaffee-kontrolle-2019", "rohstoff": "kaffee", "stichtag": "2019-07-15",
     "titel": "Kontrollfall: ruhiger Winter in Brasilien 2019",
     "beschreibung": "Kein relevantes Frostereignis – prüft, ob das System Fehlalarme erzeugt."},
]

PFAD = config.SITE_DATA_DIR / "backtest.json"


def _monat_plus(d: date, n: int) -> date:
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


def preisverlauf(monat: list[tuple[date, float]], stichtag: date) -> dict:
    ref_monat = _monat_plus(date(stichtag.year, stichtag.month, 1), -1)
    ref = wert_am(monat, ref_monat)
    out = {"referenz_monat": ref_monat.isoformat(), "referenz": ref[1] if ref else None, "veraenderung": {}}
    if not ref:
        return out
    for n in (1, 3, 6, 12):
        ziel = _monat_plus(ref_monat, n)
        w = wert_am(monat, ziel)
        if w and w[0] == ziel:
            out["veraenderung"][str(n)] = round(100 * (w[1] / ref[1] - 1), 1)
    out["reihe"] = [[d.isoformat(), v] for d, v in monat
                    if _monat_plus(ref_monat, -6) <= d <= _monat_plus(ref_monat, 15)]
    return out


def rechne_fall(fall: dict, karte: dict, klima: dict, monatspreise: list) -> dict:
    stichtag = date.fromisoformat(fall["stichtag"])
    tage = config.max_vergangen_tage(karte) + 5
    wetter = {}
    for r in karte["regionen"]:
        try:
            reihe = sources.fetch_weather_archive(r["lat"], r["lon"], stichtag - timedelta(days=tage), stichtag)
            wetter[r["id"]] = [d for d in reihe if d["date"] <= stichtag]
        except Exception as exc:
            print(f"⚠ {fall['id']} {r['id']}: {exc}", file=sys.stderr)
    bew = bewerte_rohstoff(karte, wetter, klima, stichtag)
    markt = {"referenz_reihe": {"monat": monatspreise}, "referenz_kennzahlen": None}
    hyp = erzeuge_hypothese(karte, bew, markt, None, {"kontrakte": []}, stichtag)
    return {
        **fall,
        "ampel": bew["ampel"], "ampel_label": STUFEN[bew["ampel"]],
        "angebotsrisiko": bew["angebotsrisiko"],
        "signale": [{k: s[k] for k in ("regel_name", "region_name", "wert", "einheit", "stufe")} for s in bew["signale"]],
        "hypothese": {k: hyp[k] for k in ("titel", "kernaussage", "ausmass", "konfidenz")} if hyp else None,
        "preis": preisverlauf(monatspreise, stichtag),
        "messungen": sorted(
            [{"region": r["name"], "gewicht": r["gewicht"], "regel": m["name"], "wert": m["wert"], "einheit": m["einheit"], "stufe": m["stufe"]}
             for r in karte["regionen"] for m in bew["regionen"][r["id"]].get("messungen", [])],
            key=lambda m: -m["gewicht"]),
        "abdeckung": f"{len(wetter)}/{len(karte['regionen'])}",
    }


def konfig_hash() -> str:
    h = hashlib.sha256()
    for p in sorted((config.CONFIG_DIR / "commodities").glob("*.yaml")):
        h.update(p.read_bytes())
    h.update(json.dumps(FAELLE, sort_keys=True).encode())
    return h.hexdigest()[:16]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wenn-fehlt", action="store_true")
    args = ap.parse_args(argv)
    if args.wenn_fehlt and PFAD.exists():
        alt = json.loads(PFAD.read_text())
        if not alt.get("demo") and alt.get("konfig_hash") == konfig_hash():
            print("Backtest aktuell (Regeln unverändert) – übersprungen.")
            return 0
    klima_pfad = config.DATA_DIR / "klimanormale.json"
    if not klima_pfad.exists():
        print("Klimanormale fehlen – zuerst python -m pipeline.climatology", file=sys.stderr)
        return 1
    klima_alle = json.loads(klima_pfad.read_text())
    karten = {k["id"]: k for k in config.lade_karten()}
    preise_cache = {}
    ergebnisse = []
    for fall in FAELLE:
        karte = karten[fall["rohstoff"]]
        ref = next(r for r in karte["markt"]["reihen"] if r["id"] == karte["markt"]["referenz"])
        if ref["fred"] not in preise_cache:
            preise_cache[ref["fred"]] = sources.fetch_fred(ref["fred"])
        klima = {r["id"]: klima_alle[f"{karte['id']}/{r['id']}"] for r in karte["regionen"]
                 if f"{karte['id']}/{r['id']}" in klima_alle}
        erg = rechne_fall(fall, karte, klima, preise_cache[ref["fred"]])
        erg["preis"]["einheit"] = ref["einheit"]
        erg["preis"]["name"] = ref["name"]
        ergebnisse.append(erg)
        print(f"{fall['titel']}: {erg['ampel_label']}, Preis Δ {erg['preis']['veraenderung']}")
    PFAD.parent.mkdir(parents=True, exist_ok=True)
    PFAD.write_text(json.dumps({"demo": False, "konfig_hash": konfig_hash(), "faelle": ergebnisse}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
