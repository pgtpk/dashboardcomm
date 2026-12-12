"""Kostendruck-Index und Brötchenrechner.

Preisbedarf = Preiserhöhung, die nötig ist, um die Marge (in Prozent vom Umsatz)
zu halten:  Σ wᵢ · Pᵢ(t)/Pᵢ(basis) / Σ wᵢ − 1   (wᵢ = Kostenanteil am Umsatz).
Beitrag je Block = wᵢ · (Pᵢ(t)/Pᵢ(basis) − 1) / Σ wᵢ  (in Prozentpunkten).
Reine Funktionen ohne Netzwerk."""
from __future__ import annotations

from datetime import date


def ym(d: date) -> str:
    return f"{d.year}-{d.month:02d}"


def ym_plus(s: str, n: int) -> str:
    y, m = int(s[:4]), int(s[5:7]) - 1 + n
    return f"{y + m // 12}-{m % 12 + 1:02d}"


def monate(von: str, bis: str) -> list[str]:
    out, s = [], von
    while s <= bis:
        out.append(s)
        s = ym_plus(s, 1)
    return out


def _ffill(werte: dict, liste: list[str], max_luecke: int = 3) -> dict:
    """Lücken vorwärts füllen, höchstens max_luecke Monate über die letzte Beobachtung hinaus."""
    out, last = {}, None
    ende = max(werte) if werte else None
    grenze = ym_plus(ende, max_luecke) if ende else None
    for m in liste:
        if m in werte:
            last = werte[m]
        if last is not None and m <= grenze:
            out[m] = last
    return out


def mindestlohn_reihe(stufen: list[dict], liste: list[str]) -> dict:
    out, aktuell = {}, None
    stufen = sorted(stufen, key=lambda s: s["ab"])
    for m in liste:
        for s in stufen:
            if s["ab"] <= m:
                aktuell = s["eur"]
        if aktuell is not None:
            out[m] = aktuell
    return out


def annahme_reihe(prozent_pro_jahr: float, liste: list[str]) -> dict:
    f = (1 + prozent_pro_jahr / 100) ** (1 / 12)
    return {m: round(100 * f ** i, 4) for i, m in enumerate(liste)}


def block_reihen(bloecke: dict, mindestlohn: list, daten: dict, liste: list[str]) -> dict:
    """Für jeden Kostenblock eine Monatsreihe (Index-Niveau beliebig)."""
    out = {}
    for bid, b in bloecke.items():
        ind = b["indikator"]
        if ind["typ"] == "mindestlohn":
            out[bid] = mindestlohn_reihe(mindestlohn, liste)
        elif ind["typ"] == "annahme":
            out[bid] = annahme_reihe(ind["prozent_pro_jahr"], liste)
        else:
            quelle = daten.get(ind["reihe"])
            out[bid] = _ffill(quelle["monat"], liste) if quelle else {}
    return out


def preisbedarf(anteile: dict, reihen: dict, basis: str, ziel: str) -> dict:
    summe_w = sum(anteile.values())
    beitraege, fehlend, abgedeckt = {}, [], 0.0
    for bid, w in anteile.items():
        r = reihen.get(bid, {})
        if basis in r and ziel in r and r[basis]:
            rel = r[ziel] / r[basis]
            beitraege[bid] = 100 * w * (rel - 1) / summe_w
            abgedeckt += w
        else:
            beitraege[bid] = 0.0
            fehlend.append(bid)
    return {"basis": basis, "ziel": ziel, "prozent": round(sum(beitraege.values()), 2),
            "beitraege": {k: round(v, 2) for k, v in beitraege.items()},
            "fehlend": fehlend, "abdeckung_pct": round(100 * abgedeckt / summe_w)}


def veraenderung(reihe: dict, basis: str, ziel: str) -> float | None:
    if basis in reihe and ziel in reihe and reihe[basis]:
        return round(100 * (reihe[ziel] / reihe[basis] - 1), 1)
    return None


def zeitreihe(anteile: dict, reihen: dict, basis: str, liste: list[str]) -> list[dict]:
    out = []
    for m in liste:
        if m < basis:
            continue
        pb = preisbedarf(anteile, reihen, basis, m)
        out.append({"monat": m, "preisbedarf": pb["prozent"], "abdeckung": pb["abdeckung_pct"]})
    return out


def stand_monat(daten: dict, pflicht: list[str], heute: date) -> str:
    """Letzter Monat, für den alle Pflichtreihen Werte haben (höchstens Vormonat)."""
    letzte = [max(daten[r]["monat"]) for r in pflicht if daten.get(r) and daten[r]["monat"]]
    vormonat = ym_plus(ym(heute), -1)
    return min(letzte + [vormonat]) if letzte else vormonat


def vorlauf(serie_a: list[dict], serie_b: dict, schwelle: float, basis: str) -> dict:
    """Ab wann überschreitet der Preisbedarf (a) und ab wann der Brotpreis (b) die Schwelle?"""
    a = next((p["monat"] for p in serie_a if p["preisbedarf"] >= schwelle), None)
    b = next((m for m in sorted(serie_b) if m >= basis and serie_b[m] >= schwelle), None)
    diff = None
    if a and b:
        diff = (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])
    return {"schwelle": schwelle, "kosten_ab": a, "brotpreis_ab": b, "vorlauf_monate": diff}
