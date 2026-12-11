"""Vom Signal zur Beschaffungshypothese: Marktreaktion prüfen, Exposure aus den
Kontrakten ableiten, Hypothese formulieren und im Log nachverfolgen."""
from __future__ import annotations

from datetime import date, timedelta

from .signals import STUFEN

MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
          "September", "Oktober", "November", "Dezember"]

AUSMASS = {
    "angespannt": {1: "gering bis moderat (ca. 0–5 %)", 2: "moderat (ca. 5–15 %)", 3: "deutlich (> 15 %)"},
    "normal":     {1: "gering (ca. 0–3 %)", 2: "gering bis moderat (ca. 3–8 %)", 3: "moderat bis deutlich (ca. 8–20 %)"},
    "entspannt":  {1: "vernachlässigbar", 2: "gering (ca. 0–5 %)", 3: "moderat (ca. 5–12 %)"},
}


# --------------------------------------------------------------------------
# Markt
# --------------------------------------------------------------------------
def wert_am(reihe: list[tuple[date, float]], d: date) -> tuple[date, float] | None:
    kandidat = None
    for t, v in reihe:
        if t <= d:
            kandidat = (t, v)
        else:
            break
    return kandidat


def _de(v: float, stellen: int = 1, vorzeichen: bool = False) -> str:
    fmt = f"{{:{'+' if vorzeichen else ''}.{stellen}f}}"
    return fmt.format(v).replace(".", ",")


def _pct(neu: float, alt: float) -> float:
    return round(100.0 * (neu / alt - 1.0), 1)


def markt_kennzahlen(reihe: dict, as_of: date, usd_je_eur: list[tuple[date, float]] | None = None) -> dict | None:
    """reihe: {'tag': [(d, v)] | None, 'monat': [(d, v)] | None}. Tageswerte
    haben Vorrang; sonst Monatswerte (IMF, mit ~1 Monat Verzug)."""
    if reihe.get("tag"):
        daten, aufloesung, kurz, mittel = reihe["tag"], "Tag", 28, 91
    elif reihe.get("monat"):
        daten, aufloesung, kurz, mittel = reihe["monat"], "Monat", 31, 92
    else:
        return None
    letzt = wert_am(daten, as_of)
    if not letzt:
        return None
    t1, v1 = letzt
    k = wert_am(daten, t1 - timedelta(days=kurz))
    m = wert_am(daten, t1 - timedelta(days=mittel))
    jahr = [v for t, v in daten if t1 - timedelta(days=365) <= t <= t1]
    out = {
        "aufloesung": aufloesung,
        "stand": t1.isoformat(),
        "wert": v1,
        "veraenderung_kurz": _pct(v1, k[1]) if k else None,
        "veraenderung_mittel": _pct(v1, m[1]) if m else None,
        "label_kurz": "4 Wochen" if aufloesung == "Tag" else "1 Monat",
        "label_mittel": "3 Monaten",
        "jahr_min": min(jahr) if jahr else None,
        "jahr_max": max(jahr) if jahr else None,
    }
    if usd_je_eur and m:
        fx1, fx0 = wert_am(usd_je_eur, t1), wert_am(usd_je_eur, m[0])
        if fx1 and fx0:
            out["veraenderung_mittel_eur"] = _pct(v1 / fx1[1], m[1] / fx0[1])
    return out


def eingepreist(karte: dict, kennzahlen: dict | None) -> dict:
    if not kennzahlen:
        return {"status": "unbekannt", "text": "Keine Marktdaten verfügbar."}
    mk = karte["markt"]
    if kennzahlen["aufloesung"] == "Tag" and "eingepreist_ab_pct_20t" in mk:
        chg, grenze, label = kennzahlen["veraenderung_kurz"], mk["eingepreist_ab_pct_20t"], kennzahlen["label_kurz"]
    else:
        chg = kennzahlen["veraenderung_mittel"]
        grenze = mk.get("eingepreist_ab_pct_60t", mk.get("eingepreist_ab_pct_20t", 10) * 1.5)
        label = kennzahlen["label_mittel"]
    if chg is None:
        return {"status": "unbekannt", "text": "Zu kurze Preisreihe."}
    if chg >= 2 * grenze:
        return {"status": "weitgehend", "text": f"Preis {_de(chg, vorzeichen=True)} % in {label} – Ereignis weitgehend eingepreist. Die Weitergabe in die Einkaufspreise steht aber noch aus."}
    if chg >= grenze:
        return {"status": "teilweise", "text": f"Preis {_de(chg, vorzeichen=True)} % in {label} – teilweise eingepreist."}
    return {"status": "offen", "text": f"Preis {_de(chg, vorzeichen=True)} % in {label} – noch keine deutliche Marktreaktion."}


# --------------------------------------------------------------------------
# Exposure aus den Kontrakten
# --------------------------------------------------------------------------
def _monat_plus(d: date, monate: int) -> date:
    m = d.month - 1 + monate
    return date(d.year + m // 12, m % 12 + 1, 1)


def exposure(karte: dict, beschaffung: dict, as_of: date) -> dict:
    ek_bis = _monat_plus(as_of, karte["weitergabe"]["ek_monate"][1] + 1)
    kontrakte = [k for k in beschaffung.get("kontrakte", []) if k["rohstoff"] == karte["id"]]
    gesamt = sum(k["menge_t_jahr"] for k in kontrakte)
    betroffen = []
    for k in kontrakte:
        fix_bis = date.fromisoformat(str(k["preis_fix_bis"]))
        if fix_bis <= ek_bis:
            betroffen.append({**k, "preis_fix_bis": fix_bis.isoformat(),
                              "monate_bis_ende": max(0, (fix_bis.year - as_of.year) * 12 + fix_bis.month - as_of.month),
                              "abgelaufen": fix_bis < as_of})
    betroffen.sort(key=lambda k: k["preis_fix_bis"])
    menge = sum(k["menge_t_jahr"] for k in betroffen)
    return {
        "beispieldaten": bool(beschaffung.get("beispieldaten")),
        "menge_gesamt_t": gesamt,
        "menge_im_wirkfenster_t": menge,
        "anteil_pct": round(100 * menge / gesamt) if gesamt else 0,
        "kontrakte": betroffen,
        "wirkfenster_bis": ek_bis.isoformat(),
    }


# --------------------------------------------------------------------------
# Hypothese
# --------------------------------------------------------------------------
def _monat_text(d: date) -> str:
    return f"{MONATE[d.month - 1]} {d.year}"


def _signal_text(s: dict) -> str:
    w = s["wert"]
    if s["metrik"] == "niederschlag_pct":
        return f"{s['region_name']}: {w:.0f} % des normalen Niederschlags"
    if s["metrik"] == "tage_tmax_ab":
        return f"{s['region_name']}: {w:.0f} {s['einheit']}"
    return f"{s['region_name']}: {_de(w)} {s['einheit']}"


def _konfidenz(karte: dict, regel_id: str, gruppe: list[dict], enso: dict | None, abdeckung_ok: bool) -> tuple[str, list[str]]:
    punkte, gruende = 0, []
    if max(s["stufe"] for s in gruppe) == 3:
        punkte += 1; gruende.append("kritische Schwelle gerissen")
    if any(s["basis"] == "beobachtet" for s in gruppe):
        punkte += 1; gruende.append("durch Messwerte bestätigt")
    else:
        punkte -= 1; gruende.append("nur Prognose – kann sich noch ändern")
    if len(gruppe) >= 2:
        punkte += 1; gruende.append(f"{len(gruppe)} Regionen betroffen")
    if enso and enso.get("phase") in ("el_nino", "la_nina"):
        if regel_id in karte["enso"][enso["phase"]]["verstaerkt"]:
            punkte += 1; gruende.append(f"passt zum ENSO-Zustand ({enso['label']})")
    if not abdeckung_ok:
        punkte -= 1; gruende.append("Wetterdaten unvollständig")
    stufe = "hoch" if punkte >= 3 else "mittel" if punkte >= 1 else "niedrig"
    return stufe, gruende


def erzeuge_hypothese(karte: dict, bewertung: dict, markt: dict, enso: dict | None,
                      beschaffung: dict, as_of: date) -> dict | None:
    if bewertung["ampel"] == 0:
        return None
    signale = bewertung["signale"]
    # Signale nach Regel bündeln; die Regel mit dem höchsten Beitrag führt
    gruppen: dict[str, list[dict]] = {}
    for s in signale:
        gruppen.setdefault(s["regel"], []).append(s)
    beitrag = {rid: sum(s["gewicht"] * s["stufe"] for s in g) for rid, g in gruppen.items()}
    haupt_id = max(beitrag, key=beitrag.get)
    haupt = gruppen[haupt_id]
    regel = next(r for r in karte["regeln"] if r["id"] == haupt_id)
    regionen_gewicht = sum(s["gewicht"] for s in haupt)

    ref = markt.get("referenz_kennzahlen")
    ep = eingepreist(karte, ref)
    puffer = karte["puffer"]["stufe"]
    ausmass = AUSMASS.get(puffer, AUSMASS["normal"])[bewertung["ampel"]]
    ek_von = _monat_plus(as_of, karte["weitergabe"]["ek_monate"][0])
    ek_bis = _monat_plus(as_of, karte["weitergabe"]["ek_monate"][1])
    konf, konf_gruende = _konfidenz(karte, haupt_id, haupt, enso,
                                    bewertung["abdeckung"] == len(karte["regionen"]))
    exp = exposure(karte, beschaffung, as_of)

    grosse_ohne_signal = [r["name"] for r in karte["regionen"]
                          if r["gewicht"] >= 5 and bewertung["regionen"][r["id"]]["stufe"] == 0]
    gegen = []
    if grosse_ohne_signal:
        gegen.append("Ohne Auffälligkeit: " + ", ".join(grosse_ohne_signal) + ".")
    gegen += karte["gegenindikatoren"]

    massnahmen = list(karte["massnahmen"][bewertung["ampel"]])
    for k in exp["kontrakte"][:4]:
        ende = date.fromisoformat(k["preis_fix_bis"]).strftime("%d.%m.%Y")
        zusatz = "bereits ausgelaufen" if k["abgelaufen"] else f"Preisbindung endet {ende}"
        massnahmen.append(f"{k['id']} {k['artikel']} ({k['lieferant']}): {zusatz} – Gespräch vorbereiten")

    weitere = [g[0]["regel_name"] for rid, g in gruppen.items() if rid != haupt_id]
    titel = f"{karte['name']}: Aufwärtsrisiko für Einkaufspreise – {regel['name']}"
    kette = [
        {"schritt": "Ereignis", "text": "; ".join(_signal_text(s) for s in haupt[:4])
         + (f" (+{len(haupt) - 4} weitere)" if len(haupt) > 4 else "")
         + f". Basis: {haupt[0]['basis']}."},
        {"schritt": "Wirkung auf die Pflanze", "text": regel["wirkung"]},
        {"schritt": "Angebot", "text": f"Betroffene Regionen stehen für rund {regionen_gewicht} % der Weltproduktion; "
                                         f"gewichteter Angebotsrisiko-Wert {_de(bewertung['angebotsrisiko'])}. "
                                         f"Marktpuffer: {puffer}."
                                         + (f" Zusätzlich aktiv: {', '.join(weitere)}." if weitere else "")},
        {"schritt": "Weltmarkt", "text": ep["text"]},
        {"schritt": "Einkaufspreis LEH", "text": karte["weitergabe"]["text"]},
    ]
    return {
        "rohstoff": karte["id"],
        "titel": titel,
        "haupt_regel": haupt_id,
        "stufe": bewertung["ampel"],
        "stufe_label": STUFEN[bewertung["ampel"]],
        "kernaussage": (f"{regel['name']} in {len(haupt)} Region(en). Erwartete Richtung Weltmarkt: steigend, "
                        f"indikativ {ausmass}. Einkaufspreise voraussichtlich betroffen zwischen "
                        f"{_monat_text(ek_von)} und {_monat_text(ek_bis)}."),
        "richtung": "steigend",
        "ausmass": ausmass,
        "ausmass_hinweis": "Indikative Größenordnung als Regelannahme (Ampel × Marktpuffer) – mit Backtests kalibrieren.",
        "zeitfenster": {"boerse": karte["weitergabe"]["boerse"],
                        "ek_von": ek_von.isoformat(), "ek_bis": ek_bis.isoformat(),
                        "ek_text": f"{_monat_text(ek_von)} – {_monat_text(ek_bis)}"},
        "konfidenz": konf,
        "konfidenz_gruende": konf_gruende,
        "eingepreist": ep,
        "kausalkette": kette,
        "gegenindikatoren": gegen,
        "massnahmen": massnahmen,
        "exposure": exp,
        "signale": signale,
        "quellen": karte["quellen"],
    }


# --------------------------------------------------------------------------
# Trefferbilanz
# --------------------------------------------------------------------------
def aktualisiere_log(log: list[dict], hypothesen: list[dict], markt: dict[str, dict], as_of: date,
                     aktiv_tage: int = 21) -> list[dict]:
    """Neue Hypothesen anlegen bzw. laufende fortschreiben, ältere auswerten."""
    for h in hypothesen:
        ref = markt[h["rohstoff"]].get("referenz_kennzahlen")
        offen = [e for e in log if e["rohstoff"] == h["rohstoff"] and e["haupt_regel"] == h["haupt_regel"]
                 and (as_of - date.fromisoformat(e["zuletzt_gesehen"])).days <= aktiv_tage]
        if offen:
            e = offen[-1]
            e["zuletzt_gesehen"] = as_of.isoformat()
            e["stufe_max"] = max(e["stufe_max"], h["stufe"])
            e["tage_aktiv"] = (as_of - date.fromisoformat(e["erstellt"])).days + 1
            continue
        log.append({
            "id": f"{h['rohstoff']}-{as_of:%Y%m%d}-{h['haupt_regel']}",
            "rohstoff": h["rohstoff"],
            "haupt_regel": h["haupt_regel"],
            "titel": h["titel"],
            "erstellt": as_of.isoformat(),
            "zuletzt_gesehen": as_of.isoformat(),
            "tage_aktiv": 1,
            "stufe_max": h["stufe"],
            "konfidenz": h["konfidenz"],
            "richtung": h["richtung"],
            "eingepreist_bei_erstellung": h["eingepreist"]["status"],
            "referenz": ({"wert": ref["wert"], "stand": ref["stand"], "aufloesung": ref["aufloesung"]} if ref else None),
            "auswertung": {},
            "status": "offen",
        })
    for e in log:
        if not e.get("referenz"):
            continue
        reihe = markt.get(e["rohstoff"], {}).get("referenz_reihe", {})
        daten = reihe.get("tag") if e["referenz"]["aufloesung"] == "Tag" else reihe.get("monat")
        if not daten:
            continue
        start = date.fromisoformat(e["referenz"]["stand"])
        for n in (30, 90, 180):
            ziel = start + timedelta(days=n)
            if str(n) in e["auswertung"] or ziel > as_of:
                continue
            w = wert_am(daten, ziel)
            if w and w[0] > start:
                e["auswertung"][str(n)] = _pct(w[1], e["referenz"]["wert"])
        a90 = e["auswertung"].get("90")
        if a90 is not None:
            e["status"] = "bestätigt" if a90 >= 3 else "widerlegt" if a90 <= -3 else "neutral"
        elif e["auswertung"].get("30") is not None:
            e["status"] = "vorläufig"
    return log
