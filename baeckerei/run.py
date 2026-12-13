"""Lauf des Bäckerei-Monitors Norddeutschland.

    python -m baeckerei.run          # echte öffentliche Daten
    python -m baeckerei.run --demo   # synthetische Daten, deutlich als DEMO markiert
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import fristen as fr
from . import index as ix
from . import insolvenzen as ins
from . import lagebild, quellen, radar

ROOT = Path(__file__).resolve().parent
CFG = ROOT / "config"
DATA = ROOT / "data"
SITE = ROOT.parent / "site" / "baeckerei" / "data"
START = "2019-01"
BACKTEST_BASIS = "2021-01"


def _yaml(name):
    return yaml.safe_load((CFG / name).read_text(encoding="utf-8"))


class Status(list):
    def ok(self, name, hinweis=""):
        self.append({"name": name, "ok": True, "hinweis": hinweis})

    def fehler(self, name, exc):
        print(f"⚠ {name}: {exc}", file=sys.stderr)
        self.append({"name": name, "ok": False, "hinweis": str(exc)[:1500]})


def daten_holen(heute: date, status: Status) -> dict:
    seit = date(2018, 1, 1)
    daten, osm, bgbl = {}, {}, []
    for rid in quellen.EUROSTAT_REIHEN:
        try:
            d = quellen.fetch_eurostat(rid)
            daten[rid] = d
            status.ok(d["name"], f"Eurostat · bis {max(d['monat'])} · " + ", ".join(list(d["auswahl"].values())[:4]))
        except Exception as exc:
            status.fehler(quellen.EUROSTAT_REIHEN[rid]["name"], exc)
    for rid, fn in (("weizen", lambda: quellen.fetch_getreide("weizen", seit)),
                    ("roggen", lambda: quellen.fetch_getreide("roggen", seit)),
                    ("butter", lambda: quellen.fetch_butter(seit)), ("eier", lambda: quellen.fetch_eier(seit)),
                    ("zucker", lambda: quellen.fetch_zucker(seit))):
        try:
            d = fn()
            daten[rid] = d
            status.ok(d["name"], f"Agri-food · bis {max(d['monat'])} · " + ", ".join(str(v) for v in d.get("auswahl", {}).values()))
        except Exception as exc:
            status.fehler({"weizen": "Brotweizen", "roggen": "Roggen", "butter": "Butter", "eier": "Eier",
                           "zucker": "Zucker"}[rid], exc)
    for iso, land in quellen.LAENDER.items():
        time.sleep(8)
        try:
            osm[land] = quellen.fetch_osm_land(iso)
            status.ok(f"OpenStreetMap {land}", f"{len(osm[land]['baeckereien'])} Bäckereien")
        except Exception as exc:
            status.fehler(f"OpenStreetMap {land}", exc)
    try:
        bgbl = quellen.fetch_bgbl()
        status.ok("Bundesgesetzblatt (RSS)", f"{len(bgbl)} Einträge")
    except Exception as exc:
        status.fehler("Bundesgesetzblatt (RSS)", exc)
    news = ins.holen(status)
    return {"reihen": daten, "osm": osm, "bgbl": bgbl, "news": news}


def _yoy(reihe: dict, stand: str):
    return ix.veraenderung(reihe, ix.ym_plus(stand, -12), stand)


def _ampel(v):
    if v is None:
        return None
    return 3 if v >= 10 else 2 if v >= 5 else 1 if v >= 2 else 0


def auswerten(roh: dict, heute: date, vorher_osm: dict | None, snapshot: dict | None = None) -> dict:
    kb, typen_cfg, fr_cfg = _yaml("kostenbloecke.yaml"), _yaml("betriebstypen.yaml"), _yaml("fristen.yaml")
    daten = roh["reihen"]
    pflicht = [r for r in ("ppi_mehl", "ppi_strom", "ppi_gas") if r in daten]
    stand = ix.stand_monat(daten, pflicht, heute)
    liste = ix.monate(START, stand)
    reihen = ix.block_reihen(kb["bloecke"], kb["mindestlohn"], daten, liste)

    # Ausblick: nächster Januar, alle Preise eingefroren außer Personal
    jan = f"{int(stand[:4]) + 1}-01"
    liste_aus = ix.monate(stand, jan)
    reihen_aus = {}
    for bid, b in kb["bloecke"].items():
        typ = b["indikator"]["typ"]
        if typ == "mindestlohn":
            reihen_aus[bid] = ix.mindestlohn_reihe(kb["mindestlohn"], liste_aus)
        elif typ == "annahme":
            reihen_aus[bid] = ix.annahme_reihe(b["indikator"]["prozent_pro_jahr"], liste_aus)
        elif stand in reihen[bid]:
            reihen_aus[bid] = {m: reihen[bid][stand] for m in liste_aus}

    vpi = daten.get("vpi_brot", {}).get("monat", {})
    vpi_rel = {m: round(100 * (v / vpi[BACKTEST_BASIS] - 1), 2) for m, v in vpi.items()} if BACKTEST_BASIS in vpi else {}

    typen = []
    for t in typen_cfg["typen"]:
        vj = ix.preisbedarf(t["anteile"], reihen, ix.ym_plus(stand, -12), stand)
        aus = ix.preisbedarf(t["anteile"], reihen_aus, stand, jan) if jan > stand else None
        if aus:
            aus["cent_broetchen"] = round(t["broetchen_preis_eur"] * aus["prozent"], 1)
            aus["cent_brot_kg"] = round(t["brot_preis_eur_kg"] * aus["prozent"], 0)
        verlauf = ix.zeitreihe(t["anteile"], reihen, BACKTEST_BASIS, liste)
        typen.append({**{k: t[k] for k in ("id", "name", "beschreibung", "umsatz_mio", "broetchen_preis_eur",
                                            "brot_preis_eur_kg", "anteile")},
                      "preisbedarf_vorjahr": vj,
                      "cent_broetchen_vorjahr": round(t["broetchen_preis_eur"] * vj["prozent"], 1),
                      "cent_brot_kg_vorjahr": round(t["brot_preis_eur_kg"] * vj["prozent"], 0),
                      "ausblick": aus, "verlauf": verlauf,
                      "vorlauf": ix.vorlauf(verlauf, vpi_rel, 5.0, BACKTEST_BASIS) if vpi_rel else None})

    bloecke = []
    for bid, b in kb["bloecke"].items():
        ind = b["indikator"]
        q = daten.get(ind.get("reihe", "")) if ind["typ"] in ("eurostat", "agrifood") else None
        yoy = _yoy(reihen[bid], stand)
        bloecke.append({"id": bid, "name": b["name"], "typ": ind["typ"], "veraenderung_vorjahr": yoy, "ampel": _ampel(yoy),
                        "quelle": (q["quelle"] + " · " + q["name"]) if q else
                        ("Gesetzlicher Mindestlohn" if ind["typ"] == "mindestlohn" else
                         f"Annahme {ind.get('prozent_pro_jahr')} % pro Jahr" if ind["typ"] == "annahme" else "fehlt"),
                        "verfuegbar": bool(reihen[bid]), "stand": max(q["monat"]) if q and q.get("monat") else stand})

    frueh = {}
    for rid in ("weizen", "roggen", "butter", "eier", "zucker"):
        d = daten.get(rid)
        if not d:
            continue
        m = d["monat"]
        last = max(m)
        frueh[rid] = {"name": d["name"], "einheit": d.get("einheit", ""), "auswahl": d.get("auswahl", {}),
                      "letzter_monat": last, "wert": m[last],
                      "veraenderung_3m": ix.veraenderung(m, ix.ym_plus(last, -3), last),
                      "veraenderung_12m": ix.veraenderung(m, ix.ym_plus(last, -12), last),
                      "woche": d.get("woche", [])[-156:], "monat": {k: v for k, v in m.items() if k >= START}}

    f0 = next(t for t in typen if t["id"] == "filialist")
    vl = f0.get("vorlauf") or {}
    bt = {"basis": BACKTEST_BASIS, **vl}
    if vl.get("vorlauf_monate") is not None:
        bt["aussage"] = (f"Der Kostendruck überschritt +5 % im {lagebild.monat_text(vl['kosten_ab'])}, die Brotpreise erst im "
                         f"{lagebild.monat_text(vl['brotpreis_ab'])} – {vl['vorlauf_monate']} Monate Vorlauf")
    radar_out = None
    osm = dict(roh["osm"])
    ergaenzt = []
    if snapshot:
        for land in quellen.LAENDER.values():
            if land not in osm and land in snapshot["laender"]:
                osm[land] = {"land": land, "baeckereien": snapshot["laender"][land], "supermaerkte": None, "discounter": None}
                ergaenzt.append(land)
    if len(osm) == len(quellen.LAENDER):
        radar_out = radar.auswerten(osm, vorher_osm if not ergaenzt else None)
        if ergaenzt:
            radar_out["hinweis"] = f"Abruf unvollständig – {', '.join(ergaenzt)} aus dem Abzug vom {snapshot['datum']}"

    lage = {
        "stand": stand, "ausblick_monat": jan,
        "kostenbloecke": bloecke, "typen": typen,
        "brotpreis": {"monat": {k: v for k, v in vpi.items() if k >= START}, "relativ_basis": vpi_rel,
                      "vorjahr_pct": _yoy(vpi, stand) if vpi else None,
                      "quelle": daten.get("vpi_brot", {}).get("quelle"),
                      "auswahl": daten.get("vpi_brot", {}).get("auswahl")},
        "ppi_brot": {"vorjahr_pct": _yoy(daten["ppi_brot"]["monat"], stand)} if "ppi_brot" in daten else None,
        "fruehindikatoren": frueh,
        "backtest": bt,
        "fristen": fr.kalender(fr_cfg["fristen"], heute),
        "gesetzesradar": fr.gesetzesradar(roh["bgbl"], fr_cfg["stichwoerter"], heute),
        "radar": radar_out,
        "mindestlohn": kb["mindestlohn"],
        "insolvenzen": roh.get("ins_auswertung"),
    }
    lage["lagebild"] = lagebild.erstelle(lage)
    return lage


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--datum")
    a = ap.parse_args(argv)
    heute = date.fromisoformat(a.datum) if a.datum else datetime.now(timezone.utc).date()
    status = Status()
    snap_pfad = DATA / "osm_snapshot.json"
    vorher = json.loads(snap_pfad.read_text()) if snap_pfad.exists() and not a.demo else None
    vergleich = vorher if vorher and (heute - date.fromisoformat(vorher["datum"])).days >= 20 else None
    if a.demo:
        from .demo import demo_daten
        roh = demo_daten(heute)
        status.ok("DEMO-Modus", "synthetische Daten – nicht für Entscheidungen")
    else:
        roh = daten_holen(heute, status)
    ins_pfad = DATA / "insolvenzen.json"
    bestand = json.loads(ins_pfad.read_text()) if ins_pfad.exists() and not a.demo else []
    alle_ins = ins.zusammenfuehren(ins.filtern(bestand), ins.filtern(roh.get("news", [])), heute)
    roh["ins_auswertung"] = ins.auswerten(alle_ins, heute)
    try:
        lage = auswerten(roh, heute, vergleich, vorher)
    except Exception as exc:
        traceback.print_exc()
        status.fehler("Auswertung", exc)
        SITE.mkdir(parents=True, exist_ok=True)
        (SITE / "status.json").write_text(json.dumps({"erstellt": datetime.now(timezone.utc).isoformat(timespec="minutes"),
                                                      "quellen_status": status}, ensure_ascii=False, indent=1))
        return 2
    lage.update({"erstellt": datetime.now(timezone.utc).isoformat(timespec="minutes"), "stichtag": heute.isoformat(),
                 "demo": a.demo, "quellen_status": status})
    SITE.mkdir(parents=True, exist_ok=True)
    DATA.mkdir(parents=True, exist_ok=True)
    (SITE / "lage.json").write_text(json.dumps(lage, ensure_ascii=False, separators=(",", ":")))
    (SITE / "status.json").write_text(json.dumps({"erstellt": lage["erstellt"], "quellen_status": status},
                                                 ensure_ascii=False, indent=1))
    if not a.demo:
        ins_pfad.write_text(json.dumps(alle_ins, ensure_ascii=False, indent=0))
    if not a.demo and len(roh["osm"]) == len(quellen.LAENDER):
        # neuen Abzug nur speichern, wenn alle Länder vollständig sind; alten als Vergleich behalten,
        # bis er mindestens 25 Tage alt ist (monatlicher Vergleich)
        if not vorher or (heute - date.fromisoformat(vorher["datum"])).days >= 25:
            snap_pfad.write_text(json.dumps({"datum": heute.isoformat(),
                                             "laender": {l: d["baeckereien"] for l, d in roh["osm"].items()}},
                                            ensure_ascii=False, separators=(",", ":")))
    print(lage["lagebild"]["headline"])
    for s in status:
        print(("✓ " if s["ok"] else "✕ ") + s["name"] + " · " + s["hinweis"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
