"""Regel-Engine: aus Wetterreihen und Klimanormalen werden Signale je Region und
ein gewichteter Angebotsrisiko-Wert je Rohstoff. Reine Funktionen ohne Netzwerk,
damit sie identisch für Tagesbetrieb, Backtest und Tests laufen."""
from __future__ import annotations

from datetime import date, timedelta

from .climatology import doy_index

STUFEN = {0: "Unauffällig", 1: "Beobachten", 2: "Warnung", 3: "Kritisch"}
# Beitrag einer Signalstufe zum Angebotsrisiko (Anteil der Regionsgewichtung)
STUFEN_GEWICHT = {0: 0.0, 1: 0.2, 2: 0.6, 3: 1.0}
# Schwellen des Angebotsrisiko-Werts (gewichtete % der Weltproduktion) → Ampel
AMPEL_GRENZEN = [(12.0, 3), (6.0, 2), (2.0, 1)]


def _fenster(days: list[dict], as_of: date, vergangen: int, prognose: int) -> list[dict]:
    start = as_of - timedelta(days=vergangen - 1)
    ende = as_of + timedelta(days=prognose)
    return [d for d in days if start <= d["date"] <= ende]


def _messwert(regel: dict, tage: list[dict], klima: dict | None) -> tuple[float | None, dict]:
    m = regel["metrik"]
    info: dict = {}
    if not tage:
        return None, info
    if m == "min_tmin":
        t = min(tage, key=lambda d: d["tmin"])
        info = {"datum": t["date"].isoformat(), "prognose": t["forecast"]}
        return round(t["tmin"], 1), info
    if m == "max_tmax":
        t = max(tage, key=lambda d: d["tmax"])
        info = {"datum": t["date"].isoformat(), "prognose": t["forecast"]}
        return round(t["tmax"], 1), info
    if m == "tage_tmax_ab":
        treffer = [d for d in tage if d["tmax"] >= regel["grenze"]]
        info = {"prognose_tage": sum(1 for d in treffer if d["forecast"])}
        return float(len(treffer)), info
    if m == "niederschlag_pct":
        if not klima:
            return None, {"fehlt": "Klimanormale"}
        ist = sum(d["precip"] or 0.0 for d in tage)
        normal = sum(klima["precip"][doy_index(d["date"])] for d in tage)
        info = {"ist_mm": round(ist, 1), "normal_mm": round(normal, 1)}
        if normal < regel.get("min_normal_mm", 0):
            info["hinweis"] = "Trockenzeit – Prozentwert nicht aussagekräftig"
            return None, info
        return round(100.0 * ist / normal, 0), info
    raise ValueError(f"Unbekannte Metrik {m}")


def _stufe(regel: dict, wert: float | None) -> int:
    if wert is None:
        return 0
    stufe = 0
    for lvl, grenze in sorted(regel["schwellen"].items()):
        if regel["richtung"] == "unter" and wert <= grenze:
            stufe = lvl
        if regel["richtung"] == "ueber" and wert >= grenze:
            stufe = lvl
    return stufe


def bewerte_regel(regel: dict, days: list[dict], klima: dict | None, as_of: date) -> dict:
    """Bewertet eine Regel für eine Region: Gesamtfenster und nur Beobachtung."""
    f = regel["fenster"]
    alle = _fenster(days, as_of, f["vergangen_tage"], f.get("prognose_tage", 0))
    beob = [d for d in alle if not d["forecast"]]
    wert, info = _messwert(regel, alle, klima)
    wert_beob, _ = _messwert(regel, beob, klima)
    stufe = _stufe(regel, wert)
    stufe_beob = _stufe(regel, wert_beob)
    return {
        "wert": wert,
        "wert_beobachtet": wert_beob,
        "stufe": stufe,
        "basis": "beobachtet" if stufe and stufe_beob >= stufe else ("Prognose" if stufe else None),
        "details": info,
    }


def ampel(score: float) -> int:
    for grenze, stufe in AMPEL_GRENZEN:
        if score >= grenze:
            return stufe
    return 0


def bewerte_rohstoff(karte: dict, wetter: dict[str, list[dict]], klima: dict[str, dict], as_of: date) -> dict:
    """wetter/klima: Schlüssel = Regions-ID der Karte."""
    regionen = {r["id"]: r for r in karte["regionen"]}
    signale = []
    region_status = {rid: {"stufe": 0, "signale": []} for rid in regionen}
    for regel in karte["regeln"]:
        if as_of.month not in regel["monate"]:
            continue
        for rid in regel["regionen"]:
            if rid not in wetter:
                continue
            ergebnis = bewerte_regel(regel, wetter[rid], klima.get(rid), as_of)
            region_status[rid].setdefault("messungen", []).append(
                {"regel": regel["id"], "name": regel["name"], "wert": ergebnis["wert"],
                 "einheit": _einheit(regel), "stufe": ergebnis["stufe"],
                 "hinweis": ergebnis["details"].get("hinweis") or ergebnis["details"].get("fehlt")})
            if ergebnis["stufe"] > 0:
                sig = {
                    "regel": regel["id"],
                    "regel_name": regel["name"],
                    "region": rid,
                    "region_name": regionen[rid]["name"],
                    "gewicht": regionen[rid]["gewicht"],
                    "metrik": regel["metrik"],
                    "einheit": _einheit(regel),
                    **ergebnis,
                }
                signale.append(sig)
                region_status[rid]["signale"].append(regel["id"])
                region_status[rid]["stufe"] = max(region_status[rid]["stufe"], ergebnis["stufe"])

    score = sum(regionen[rid]["gewicht"] * STUFEN_GEWICHT[s["stufe"]] for rid, s in region_status.items())
    aktive_regeln = sorted({r["id"] for r in karte["regeln"] if as_of.month in r["monate"]})
    signale.sort(key=lambda s: (-s["stufe"], -s["gewicht"]))
    return {
        "rohstoff": karte["id"],
        "as_of": as_of.isoformat(),
        "angebotsrisiko": round(score, 1),
        "ampel": ampel(score),
        "signale": signale,
        "regionen": region_status,
        "aktive_regeln": aktive_regeln,
        "abdeckung": sum(1 for rid in regionen if rid in wetter),
    }


def _einheit(regel: dict) -> str:
    return {"min_tmin": "°C", "max_tmax": "°C", "tage_tmax_ab": f"Tage ≥ {regel.get('grenze')} °C",
            "niederschlag_pct": "% vom Normal"}[regel["metrik"]]
