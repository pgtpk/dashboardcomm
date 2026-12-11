"""Täglicher Lauf: Daten holen → Signale → Hypothesen → JSON fürs Dashboard.

    python -m pipeline.run            # echter Lauf (Netzwerk nötig)
    python -m pipeline.run --demo     # synthetische Daten, klar als DEMO markiert
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date, datetime, timedelta, timezone

from . import config, sources
from .hypotheses import aktualisiere_log, erzeuge_hypothese, markt_kennzahlen
from .lagebild import erstelle_lagebild
from .signals import STUFEN, bewerte_rohstoff

LOG_PFAD = config.DATA_DIR / "hypothesen_log.json"


def _km(lat1, lon1, lat2, lon2) -> float:
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(a))


def _reihe_json(r):
    return [[d.isoformat(), v] for d, v in r] if r else None


class Status:
    def __init__(self):
        self.eintraege = []

    def ok(self, name, hinweis=""):
        self.eintraege.append({"name": name, "ok": True, "hinweis": hinweis})

    def fehler(self, name, exc):
        print(f"⚠ {name}: {exc}", file=sys.stderr)
        self.eintraege.append({"name": name, "ok": False, "hinweis": str(exc)[:200]})


# --------------------------------------------------------------------------
def daten_holen(karten, heute: date, status: Status) -> dict:
    klima_alle = json.loads((config.DATA_DIR / "klimanormale.json").read_text()) \
        if (config.DATA_DIR / "klimanormale.json").exists() else {}
    if klima_alle:
        status.ok("Klimanormale (ERA5)", f"{len(klima_alle)} Regionen")
    else:
        status.fehler("Klimanormale (ERA5)", "fehlen – Niederschlagsregeln inaktiv")

    wetter, klima = {}, {}
    fehler_wetter = 0
    for karte in karten:
        tage = config.max_vergangen_tage(karte) + 5
        wetter[karte["id"]], klima[karte["id"]] = {}, {}
        for r in karte["regionen"]:
            try:
                wetter[karte["id"]][r["id"]] = sources.fetch_weather(r["lat"], r["lon"], heute, tage)
            except Exception as exc:
                fehler_wetter += 1
                print(f"⚠ Wetter {r['id']}: {exc}", file=sys.stderr)
            k = klima_alle.get(f"{karte['id']}/{r['id']}")
            if k:
                klima[karte["id"]][r["id"]] = k
    gesamt = sum(len(k["regionen"]) for k in karten)
    if fehler_wetter < gesamt:
        status.ok("Wetter & Prognose (Open-Meteo)", f"{gesamt - fehler_wetter}/{gesamt} Regionen")
    else:
        status.fehler("Wetter & Prognose (Open-Meteo)", "keine Region abrufbar")

    fx = {}
    for cur in ("USD", "BRL"):
        try:
            fx[cur] = sources.fetch_ecb_fx(cur, heute - timedelta(days=800))
            status.ok(f"EZB-Referenzkurs EUR/{cur}")
        except Exception as exc:
            status.fehler(f"EZB-Referenzkurs EUR/{cur}", exc)

    preise = {}
    for karte in karten:
        preise[karte["id"]] = {}
        for reihe in karte["markt"]["reihen"]:
            eintrag = {"tag": None, "monat": None}
            if reihe.get("yahoo"):
                try:
                    eintrag["tag"] = sources.fetch_yahoo(reihe["yahoo"])
                    status.ok(f"Futures {reihe['name']} (Yahoo, inoffiziell)")
                except Exception as exc:
                    status.fehler(f"Futures {reihe['name']} (Yahoo, inoffiziell)", exc)
            if reihe.get("fred"):
                try:
                    eintrag["monat"] = [x for x in sources.fetch_fred(reihe["fred"]) if x[0].year >= 2015]
                    status.ok(f"{reihe['name']} Monatspreis (IMF/FRED)")
                except Exception as exc:
                    status.fehler(f"{reihe['name']} Monatspreis (IMF/FRED)", exc)
            preise[karte["id"]][reihe["id"]] = eintrag

    try:
        enso = sources.fetch_oni()
        status.ok("ENSO-Index (NOAA CPC)", enso["saison"])
    except Exception as exc:
        enso = None
        status.fehler("ENSO-Index (NOAA CPC)", exc)

    try:
        gdacs = sources.fetch_gdacs()
        status.ok("Katastrophenmeldungen (GDACS)", f"{len(gdacs)} Ereignisse")
    except Exception as exc:
        gdacs = []
        status.fehler("Katastrophenmeldungen (GDACS)", exc)

    return {"wetter": wetter, "klima": klima, "fx": fx, "preise": preise, "enso": enso, "gdacs": gdacs}


# --------------------------------------------------------------------------
def auswerten(karten, daten: dict, heute: date, beschaffung: dict, log: list[dict]) -> tuple[dict, dict, list]:
    rohstoffe, preis_export, hypothesen, markt_alle = [], {}, [], {}
    usd = daten["fx"].get("USD")
    for karte in karten:
        bew = bewerte_rohstoff(karte, daten["wetter"].get(karte["id"], {}), daten["klima"].get(karte["id"], {}), heute)
        # Öffentlicher Modus: Futures-Tageskurse fließen nur in die interne
        # Bewertung ("eingepreist?") ein, veröffentlicht werden IMF-Monatswerte.
        oeff = config.oeffentlich()
        reihen_out, kz_intern = [], {}
        for reihe in karte["markt"]["reihen"]:
            roh = daten["preise"][karte["id"]][reihe["id"]]
            anzeige = {"tag": None, "monat": roh.get("monat")} if oeff else roh
            kz_intern[reihe["id"]] = markt_kennzahlen(roh, heute, usd)
            reihen_out.append({"id": reihe["id"], "name": reihe["name"], "einheit": reihe["einheit"],
                               "kennzahlen": markt_kennzahlen(anzeige, heute, usd),
                               "quelle": reihe.get("quelle_tag") if anzeige.get("tag") else reihe.get("quelle_monat")})
            preis_export.setdefault(karte["id"], {})[reihe["id"]] = {
                "name": reihe["name"], "einheit": reihe["einheit"],
                "tag": _reihe_json(anzeige.get("tag")), "monat": _reihe_json(anzeige.get("monat"))}
        ref_id = karte["markt"]["referenz"]
        roh_ref = daten["preise"][karte["id"]][ref_id]
        markt = {"referenz_reihe": roh_ref, "referenz_kennzahlen": kz_intern[ref_id]}
        markt_log = markt if not oeff else {
            "referenz_reihe": {"tag": None, "monat": roh_ref.get("monat")},
            "referenz_kennzahlen": next(r["kennzahlen"] for r in reihen_out if r["id"] == ref_id)}
        markt_alle[karte["id"]] = markt_log

        hyp = erzeuge_hypothese(karte, bew, markt, daten["enso"], beschaffung, heute)
        if hyp:
            hypothesen.append(hyp)

        meldungen = []
        for ev in daten["gdacs"]:
            nah = min(((_km(ev["lat"], ev["lon"], r["lat"], r["lon"]), r["name"]) for r in karte["regionen"]))
            if nah[0] <= 400:
                meldungen.append({**ev, "naechste_region": nah[1], "entfernung_km": round(nah[0])})

        regionen = []
        for r in karte["regionen"]:
            st = bew["regionen"][r["id"]]
            regionen.append({**r, "stufe": st["stufe"], "stufe_label": STUFEN[st["stufe"]],
                             "signale": [s for s in bew["signale"] if s["region"] == r["id"]],
                             "messungen": st.get("messungen", []),
                             "daten": r["id"] in daten["wetter"].get(karte["id"], {})})
        rohstoffe.append({
            "id": karte["id"], "name": karte["name"], "untertitel": karte.get("untertitel", ""),
            "farbe_slot": karte.get("farbe_slot", 1),
            "ampel": bew["ampel"], "ampel_label": STUFEN[bew["ampel"]],
            "angebotsrisiko": bew["angebotsrisiko"],
            "puffer": karte["puffer"], "weitergabe": karte["weitergabe"], "kalender": karte["kalender"],
            "aktive_regeln": [{"id": r["id"], "name": r["name"]} for r in karte["regeln"] if heute.month in r["monate"]],
            "regionen": regionen,
            "markt": {"referenz": ref_id, "reihen": reihen_out, "hinweis": karte["markt"].get("hinweis")},
            "hypothese": hyp,
            "meldungen": meldungen,
            "exposure_beispiel": bool(beschaffung.get("beispieldaten")),
        })
    log = aktualisiere_log(log, hypothesen, markt_alle, heute)
    return {"rohstoffe": rohstoffe}, preis_export, log


def schreiben(lage: dict, preise: dict, log: list, demo: bool):
    config.SITE_DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    (config.SITE_DATA_DIR / "lage.json").write_text(json.dumps(lage, ensure_ascii=False, indent=1))
    (config.SITE_DATA_DIR / "preise.json").write_text(json.dumps(preise, ensure_ascii=False, separators=(",", ":")))
    (config.SITE_DATA_DIR / "hypothesen_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1))
    if not demo:  # der echte Log wird versioniert, der Demo-Log nicht
        LOG_PFAD.write_text(json.dumps(log, ensure_ascii=False, indent=1))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="synthetische Daten statt Abruf")
    ap.add_argument("--datum", help="Stichtag (JJJJ-MM-TT), Standard: heute (UTC)")
    args = ap.parse_args(argv)

    heute = date.fromisoformat(args.datum) if args.datum else datetime.now(timezone.utc).date()
    karten = config.lade_karten()
    beschaffung = config.lade_beschaffung()
    status = Status()
    if args.demo:
        from .demo import demo_daten
        daten = demo_daten(karten, heute)
        status.ok("DEMO-Modus", "synthetische Wetter-, Markt- und Ereignisdaten")
        log = []
    else:
        daten = daten_holen(karten, heute, status)
        log = json.loads(LOG_PFAD.read_text()) if LOG_PFAD.exists() else []

    lage, preise, log = auswerten(karten, daten, heute, beschaffung, log)
    lage.update({
        "erstellt": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "stichtag": heute.isoformat(),
        "demo": args.demo,
        "enso": daten["enso"],
        "quellen_status": status.eintraege,
        "beispiel_beschaffung": bool(beschaffung.get("beispieldaten")),
        "veroeffentlichung": "oeffentlich" if config.oeffentlich() else "intern",
    })
    lage["lagebild"] = erstelle_lagebild(lage)
    schreiben(lage, preise, log, args.demo)
    for r in lage["rohstoffe"]:
        print(f"{r['name']}: Ampel {r['ampel_label']} (Risiko {r['angebotsrisiko']}), "
              f"{len([s for g in r['regionen'] for s in g['signale']])} Signale, "
              f"Hypothese: {'ja' if r['hypothese'] else 'nein'}")
    wetter_ok = any(e["ok"] for e in status.eintraege if e["name"].startswith("Wetter") or e["name"] == "DEMO-Modus")
    return 0 if wetter_ok else 2


if __name__ == "__main__":
    sys.exit(main())
