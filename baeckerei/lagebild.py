"""Klare Aussagen aus den Zahlen: Headline, Kernbotschaften, Aussage-Titel."""
from __future__ import annotations

MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember"]


def de(v, n=1, plus=False):
    if v is None:
        return "–"
    s = f"{v:+,.{n}f}" if plus else f"{v:,.{n}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".").replace("-", "−")


def monat_text(m: str) -> str:
    return f"{MONATE[int(m[5:7]) - 1]} {m[:4]}"


def erstelle(lage: dict) -> dict:
    typen = {t["id"]: t for t in lage["typen"]}
    f = typen.get("filialist") or next(iter(typen.values()))
    namen = {b["id"]: b["name"] for b in lage["kostenbloecke"]}
    vj, aus = f["preisbedarf_vorjahr"], f["ausblick"]
    vpi = lage["brotpreis"].get("vorjahr_pct")
    luecke = round(vj["prozent"] - vpi, 1) if vpi is not None else None

    # Headline
    teile = []
    if luecke is not None and luecke >= 1:
        teile.append(f"Die Kosten steigen schneller als die Brotpreise ({de(vj['prozent'], plus=True)} % Kosten, "
                     f"{de(vpi, plus=True)} % Brotpreise)")
    elif luecke is not None and luecke <= -1:
        teile.append(f"Die Brotpreise sind stärker gestiegen als die Kosten ({de(vpi, plus=True)} % gegenüber "
                     f"{de(vj['prozent'], plus=True)} %)")
    elif luecke is not None:
        teile.append(f"Kosten und Brotpreise laufen im Gleichschritt ({de(vj['prozent'], plus=True)} % zum Vorjahr)")
    else:
        teile.append(f"Bäckereien brauchen {de(vj['prozent'])} % höhere Preise als vor einem Jahr")
    if aus and aus["cent_broetchen"] >= 0.5:
        haupt = max(aus["beitraege"], key=aus["beitraege"].get)
        teile.append(f"ab {monat_text(aus['ziel']).split()[0]} fehlen weitere {de(aus['cent_broetchen'])} Cent "
                     f"pro Brötchen durch {namen.get(haupt, haupt)}")
    headline = " – ".join(teile)

    b = []
    hoch = sorted(vj["beitraege"].items(), key=lambda kv: -kv[1])
    t_ids = [k for k, v in hoch[:2] if v > 0.05]
    e_ids = [k for k, v in reversed(hoch) if v < -0.05][:2]
    treiber = [f"{namen[k]} ({de(vj['beitraege'][k], plus=True)} Pp.)" for k in t_ids]
    entlast = [f"{namen[k]} ({de(vj['beitraege'][k], plus=True)} Pp.)" for k in e_ids]
    b.append({"text": f"**Kosten:** Eine typische Filialbäckerei braucht gegenüber {monat_text(vj['basis'])} "
                      f"um {de(vj['prozent'])} % höhere Preise, um ihre Marge zu halten – rund "
                      f"{de(f['cent_broetchen_vorjahr'])} Cent je Brötchen. "
                      + (f"Haupttreiber: {', '.join(treiber)}." if treiber else "")
                      + (f" Entlastung: {', '.join(entlast)}." if entlast else "")})
    if vpi is not None:
        b.append({"text": f"**Preise:** Brot ist im selben Zeitraum um {de(abs(vpi))} % "
                          f"{'teurer' if vpi >= 0 else 'billiger'} geworden (Verbraucherpreise Deutschland). "
                          + (f"Es bleibt eine Lücke von {de(luecke)} Prozentpunkten, die Betriebe aus der Marge tragen."
                             if luecke and luecke > 0.3 else "Die Preise decken die Kostensteigerung.")})
    seit = f["verlauf"][-1]["preisbedarf"] if f.get("verlauf") else None
    br = lage["brotpreis"].get("relativ_basis") or {}
    br_jetzt = br.get(lage["stand"])
    if seit is not None and br_jetzt is not None:
        polster = br_jetzt - seit
        b.append({"text": f"**Seit Januar 2021:** Kostendruck {de(seit, plus=True)} %, Brotpreise {de(br_jetzt, plus=True)} %. "
                          + (f"Rechnerisch liegen die Preise {de(polster)} Prozentpunkte über dem Kostenanstieg der Muster-GuV – ein Polster, das die aktuelle Lücke noch trägt."
                             if polster > 1 else f"Rechnerisch liegen die Preise {de(-polster)} Prozentpunkte unter dem Kostenanstieg der Muster-GuV – die Marge ist dauerhaft geschrumpft."
                             if polster < -1 else "Preise und Kosten sind seitdem etwa gleich stark gestiegen.")})
    if aus:
        betroffen = max(lage["typen"], key=lambda t: t["ausblick"]["prozent"] if t["ausblick"] else 0)
        b.append({"text": f"**{monat_text(aus['ziel'])}:** Mindestlohn und Tarife erhöhen den Preisbedarf um "
                          f"{de(aus['prozent'], plus=True)} % ({de(aus['cent_broetchen'])} Cent je Brötchen). "
                          f"Am stärksten trifft es die {betroffen['name']} mit {de(betroffen['ausblick']['prozent'], plus=True)} %."})
    fr = lage.get("fruehindikatoren", {})
    w = fr.get("weizen")
    if w and w.get("veraenderung_3m") is not None and abs(w["veraenderung_3m"]) >= 5:
        richtung = "steigen" if w["veraenderung_3m"] > 0 else "sinken"
        b.append({"text": f"**Frühindikator:** Brotweizen hat sich in drei Monaten um {de(w['veraenderung_3m'], plus=True)} % "
                          f"bewegt – Mehlpreise dürften in den nächsten Monaten {richtung}."})
    nf = next((x for x in lage["fristen"] if x["tage"] >= 0), None)
    if nf:
        b.append({"text": f"**Nächste Frist:** {nf['thema']} – in {nf['tage']} Tagen."})
    iv = lage.get("insolvenzen")
    if iv:
        n = iv["nord_90"]
        txt = (f"**Insolvenzen:** {n} {'neuer Insolvenzfall' if n == 1 else 'neue Insolvenzfälle'} bei Bäckereien in "
               f"Norddeutschland in 90 Tagen laut Presse; bundesweit {iv['bund_90']} Meldungen")
        if iv["nord"]:
            x = iv["nord"][0]
            wer = x.get("name") or (f"eine Bäckerei in {x['ort']}" if x.get("ort") else "eine Bäckerei")
            txt += f"; aktuell: {wer} ({x['region']}, {x['berichte']} Berichte)"
        b.append({"text": txt + "."})
    r = lage.get("radar")
    if r and r.get("summe"):
        txt = f"**Standorte:** {de(r['summe'], 0)} Bäckereien in Norddeutschland in OpenStreetMap erfasst"
        if r.get("vergleich_mit"):
            txt += f"; seit dem letzten Abzug {r['neu_anzahl']} neu, {r['weg_anzahl']} entfernt"
        b.append({"text": txt + "."})

    titel = {
        "kosten": (f"{namen[t_ids[0]]} treibt die Kosten am stärksten" if t_ids else "Kein Kostenblock treibt die Kosten deutlich")
                  + (f", {namen[e_ids[0]]} entlastet" if e_ids else ""),
        "rechner": (f"Eine Filialbäckerei braucht {de(f['cent_broetchen_vorjahr'])} Cent mehr je Brötchen als vor einem Jahr"
                    + (f" – ab {monat_text(aus['ziel']).split()[0]} weitere {de(aus['cent_broetchen'])} Cent" if aus else "")),
        "verlauf": lage["backtest"].get("aussage", "Kostendruck und Brotpreise im Zeitverlauf"),
    }
    return {"headline": headline, "kernbotschaften": b, "titel": titel, "luecke_pp": luecke}
