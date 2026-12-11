"""Lagebild: verdichtet die Ergebnisse zu klaren Aussagen – Headline,
Kernbotschaften, Handlungsbedarf und ein Aussage-Titel je Exhibit.
Jede Aussage wird aus den Daten abgeleitet, nichts ist hart codiert."""
from __future__ import annotations

from datetime import date

from .hypotheses import MONATE

LAENDER = {"BR": "Brasilien", "VN": "Vietnam", "CO": "Kolumbien", "ID": "Indonesien", "ET": "Äthiopien",
           "HN": "Honduras", "UG": "Uganda", "ES": "Spanien", "PT": "Portugal", "IT": "Italien",
           "GR": "Griechenland", "TN": "Tunesien", "TR": "Türkei", "MA": "Marokko"}

MARKT_SATZ = {
    "offen": "Der Weltmarkt hat noch nicht reagiert",
    "teilweise": "Der Weltmarkt preist das Ereignis teilweise ein",
    "weitgehend": "Der Weltmarkt hat das Ereignis weitgehend eingepreist",
    "unbekannt": "Die Marktreaktion ist derzeit nicht messbar",
}


def _de(v, stellen=0):
    return f"{v:,.{stellen}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _aufzaehlung(xs: list[str]) -> str:
    xs = [x for x in xs if x]
    if len(xs) <= 1:
        return "".join(xs)
    return ", ".join(xs[:-1]) + " und " + xs[-1]


def _betroffen(r: dict) -> tuple[list[dict], int]:
    reg = [g for g in r["regionen"] if g["stufe"] > 0]
    return reg, sum(g["gewicht"] for g in reg)


def _laender(regionen: list[dict]) -> list[str]:
    seen = []
    for g in sorted(regionen, key=lambda g: -g["gewicht"]):
        n = LAENDER.get(g["land"], g["land"])
        if n not in seen:
            seen.append(n)
    return seen


def _titel_je_rohstoff(r: dict, monat: int) -> dict:
    h = r["hypothese"]
    reg, gew = _betroffen(r)
    n = len(r["regionen"])
    ref = next((x for x in r["markt"]["reihen"] if x["id"] == r["markt"]["referenz"]), None)
    kz = ref["kennzahlen"] if ref else None
    chg = kz.get("veraenderung_mittel") if kz else None
    chg_txt = f"{'+' if chg and chg > 0 else ''}{_de(chg, 1)} % in 3 Monaten" if chg is not None else "ohne aktuelle Daten"

    if reg:
        karte = f"{len(reg)} von {n} Anbauregionen zeigen Signale – betroffen sind rund {gew} % der Weltproduktion"
    else:
        karte = f"Alle {n} Anbauregionen ohne auffällige Signale"

    if h:
        a, b = r["weitergabe"]["ek_monate"]
        status = h["eingepreist"]["status"]
        preis = {
            "offen": f"Weltmarktpreis hat noch nicht reagiert ({chg_txt}) – das Zeitfenster für Verhandlungen ist offen",
            "teilweise": f"Markt preist das Ereignis teilweise ein ({chg_txt}) – Weitergabe an den Handel folgt in {a}–{b} Monaten",
            "weitgehend": f"Markt hat das Ereignis eingepreist ({chg_txt}) – Lieferanten werden Preiserhöhungen fordern",
        }.get(status, f"Weltmarktpreis {chg_txt} – Marktreaktion nicht eindeutig messbar")
    else:
        preis = f"Weltmarktpreis {chg_txt} – kein wetterbedingter Handlungsbedarf"

    regionen = (f"Signale konzentrieren sich auf {_aufzaehlung(_laender(reg))}; "
                f"die übrigen Herkünfte sind unauffällig") if reg else "Keine Region überschreitet eine Warnschwelle"

    phasen = [f"{p['phase']} ({g['region_gruppe']})" if len(r["kalender"]) > 1 else p["phase"]
              for g in r["kalender"] for p in g["phasen"] if monat in p["monate"]]
    kalender = (f"Im {MONATE[monat - 1]} verwundbar: {_aufzaehlung(phasen)}" if phasen
                else f"Im {MONATE[monat - 1]} keine verwundbare Phase")

    if h and h["exposure"]["kontrakte"]:
        e = h["exposure"]
        erste = date.fromisoformat(e["kontrakte"][0]["preis_fix_bis"]).strftime("%d.%m.%Y")
        exposure = (f"{_de(e['menge_im_wirkfenster_t'])} t ({e['anteil_pct']} %) des Einkaufsvolumens verlieren "
                    f"im Wirkfenster ihre Preisbindung – erste Frist {erste}")
    elif h:
        exposure = "Kein Kontrakt verliert im Wirkfenster seine Preisbindung"
    else:
        exposure = None
    return {"karte": karte, "preis": preis, "regionen": regionen, "kalender": kalender, "exposure": exposure}


def erstelle_lagebild(lage: dict) -> dict:
    stichtag = date.fromisoformat(lage["stichtag"])
    rs = sorted(lage["rohstoffe"], key=lambda r: (-r["ampel"], -r["angebotsrisiko"]))
    alle = _aufzaehlung([r["name"] for r in rs])
    hoch = [r for r in rs if r["ampel"] >= 2]
    beob = [r for r in rs if r["ampel"] == 1]

    kontrakte = sorted([(k, r) for r in rs if r["hypothese"] for k in r["hypothese"]["exposure"]["kontrakte"]],
                       key=lambda x: x[0]["preis_fix_bis"])
    if hoch:
        headline = f"Wetterextreme erhöhen das Einkaufspreisrisiko für {_aufzaehlung([r['name'] for r in hoch])}"
        if kontrakte:
            headline += f" – {len(kontrakte)} Kontrakt{'e' if len(kontrakte) > 1 else ''} im Wirkfenster jetzt verhandeln"
        else:
            erst = min(r["hypothese"]["zeitfenster"]["ek_von"] for r in hoch)
            d = date.fromisoformat(erst)
            headline += f" – Preisweitergabe ab {MONATE[d.month - 1]} {d.year} erwartet"
    elif beob:
        headline = f"Erste Wettersignale bei {_aufzaehlung([r['name'] for r in beob])} – noch kein Handlungsbedarf, Lage eng beobachten"
    else:
        headline = f"Keine kritischen Ernteereignisse – Beschaffungslage für {alle} aktuell stabil"

    botschaften = []
    for r in rs:
        h = r["hypothese"]
        reg, gew = _betroffen(r)
        if h:
            regel = next(s["regel_name"] for s in h["signale"] if s["regel"] == h["haupt_regel"])
            n_reg = sum(1 for s in h["signale"] if s["regel"] == h["haupt_regel"])
            botschaften.append({
                "rohstoff": r["id"], "stufe": r["ampel"],
                "text": (f"**{r['name']}:** {regel} in {n_reg} Region{'en' if n_reg > 1 else ''} mit rund {gew} % der "
                         f"Weltproduktion. {MARKT_SATZ[h['eingepreist']['status']]}; Einkaufspreise voraussichtlich "
                         f"{h['zeitfenster']['ek_text']} betroffen (Konfidenz {h['konfidenz']}).")})
        elif reg:
            botschaften.append({"rohstoff": r["id"], "stufe": r["ampel"],
                                "text": f"**{r['name']}:** einzelne Beobachtungssignale ({_aufzaehlung(_laender(reg))}), kein Handlungsbedarf."})
        else:
            phasen = ", ".join(x["name"] for x in r["aktive_regeln"]) or "keine verwundbare Phase"
            botschaften.append({"rohstoff": r["id"], "stufe": 0,
                                "text": f"**{r['name']}:** keine Auffälligkeiten in den aktiven Prüfungen ({phasen})."})
    enso = lage.get("enso")
    if enso:
        v = f"{enso['anomalie']:+.1f}".replace(".", ",").replace("-", "−")
        botschaften.append({"rohstoff": None, "stufe": None,
                            "text": (f"**Klimakontext:** {enso['label']} (ONI {v}) – passende Regeln werden mit höherer Konfidenz bewertet."
                                     if enso["phase"] != "neutral" else
                                     f"**Klimakontext:** ENSO-neutral (ONI {v}) – kein zusätzlicher Verstärker.")})

    handlung = []
    for k, r in kontrakte[:5]:
        handlung.append({"rohstoff": r["name"], "frist": k["preis_fix_bis"], "abgelaufen": k["abgelaufen"],
                         "text": f"{k['id']} {k['artikel']}", "lieferant": k["lieferant"], "menge_t": k["menge_t_jahr"]})

    return {
        "headline": headline,
        "kernbotschaften": botschaften,
        "handlungsbedarf": handlung,
        "uebersicht_titel": (f"{len(hoch)} von {len(rs)} Rohstoffen mit erhöhtem Einkaufspreisrisiko" if hoch
                             else f"Kein Rohstoff mit erhöhtem Einkaufspreisrisiko"),
        "rohstoffe": {r["id"]: _titel_je_rohstoff(r, stichtag.month) for r in rs},
    }
