"""Insolvenzradar: Presseberichte über Bäckerei-Insolvenzen aus offenen
Nachrichtenquellen (Google News RSS, GDELT). Es werden nur Schlagzeile, Quelle,
Datum und Link gespeichert – keine Daten aus insolvenzbekanntmachungen.de.

Treffer müssen ein Bäckerei-Wort UND ein Insolvenz-Wort in der Schlagzeile
enthalten. Die Region wird über Orts- und Ländernamen in Schlagzeile und
Anreißer bestimmt."""
from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

from .quellen import _get

BAECKER = r"bäcker|baecker|bäckerei|backstube|backhaus|backwaren|konditorei|brotfabrik|großbäckerei|backshop"
INSOLVENZ = r"insolven|pleite|zahlungsunfähig|schutzschirm|eigenverwaltung|sanierungsverfahren|konkurs"

LAENDER_ORTE = {
    "Hamburg": ["hamburg", "bergedorf", "altona", "wandsbek"],
    "Bremen": ["bremen", "bremerhaven"],
    "Niedersachsen": ["niedersachsen", "hannover", "braunschweig", "oldenburg", "osnabrück", "wolfsburg", "göttingen",
                      "hildesheim", "salzgitter", "wilhelmshaven", "lüneburg", "celle", "delmenhorst", "emden", "cuxhaven",
                      "stade", "buxtehude", "aurich", "nordhorn", "lingen", "cloppenburg", "vechta", "verden",
                      "uelzen", "goslar", "peine", "gifhorn", "hameln", "nienburg", "diepholz", "emsland",
                      "ostfriesland", "wolfenbüttel", "seevetal", "winsen", "soltau", "walsrode", "papenburg"],
    "Schleswig-Holstein": ["schleswig-holstein", "kiel", "lübeck", "flensburg", "neumünster", "norderstedt", "elmshorn",
                           "pinneberg", "itzehoe", "rendsburg", "husum", "bad segeberg", "ahrensburg",
                           "eckernförde", "schleswig", "sylt", "fehmarn", "ratzeburg", "eutin", "plön", "wedel",
                           "quickborn", "kaltenkirchen", "geesthacht", "reinbek", "dithmarschen", "nordfriesland"],
    "Mecklenburg-Vorpommern": ["mecklenburg", "vorpommern", "rostock", "schwerin", "neubrandenburg", "stralsund",
                               "greifswald", "wismar", "güstrow", "neustrelitz", "parchim", "ludwigslust",
                               "rügen", "usedom", "anklam", "pasewalk", "grevesmühlen", "ribnitz", "bad doberan",
                               "mecklenburger"],
}

ABFRAGEN = [
    "Bäckerei Insolvenz", "Bäckerei insolvent", "Bäcker Insolvenzantrag", "Backstube Insolvenz",
    "Bäckerei Insolvenz Hamburg", "Bäckerei Insolvenz Bremen", "Bäckerei Insolvenz Niedersachsen",
    "Bäckerei Insolvenz Schleswig-Holstein", "Bäckerei Insolvenz Mecklenburg-Vorpommern",
]


LAND_NAMEN = {"hamburg", "bremen", "niedersachsen", "schleswig-holstein", "mecklenburg", "vorpommern", "mecklenburger"}


def _ort(text: str) -> tuple[str | None, str | None]:
    """(Land, Ort) – Städte haben Vorrang vor Ländernamen."""
    t = text.lower()
    land_treffer = None
    for land, orte in LAENDER_ORTE.items():
        for o in orte:
            if re.search(rf"(?<![a-zäöüß]){re.escape(o)}(?![a-zäöüß])", t):
                if o in LAND_NAMEN:
                    land_treffer = land_treffer or land
                else:
                    return land, o.title()
    return land_treffer, None


def _region(text: str) -> str | None:
    return _ort(text)[0]


def firma(titel: str) -> str | None:
    m = re.search(r"((?:Bäckerei|Backstube|Backhaus|Konditorei|Bäcker|Großbäckerei|Backstuben)"
                  r"(?:\s+(?:und\s+Konditorei\s+)?[A-ZÄÖÜ][\w'’\-]+){1,3})", titel)
    if m:
        return re.sub(r"\s+(?:ist|meldet|stellt|muss|insolvent|Insolvenz|pleite|in)$", "", m.group(1)).strip()
    m = re.search(r"([A-ZÄÖÜ][\w\-]+(?:er)?\s+Backstuben|[A-ZÄÖÜ][\w\-]+\s+Brot\b)", titel)
    return m.group(1) if m else None


def _norm(t: str) -> str:
    t = re.sub(r"\s+-\s+[^-]+$", "", t)  # " - Quelle" am Ende (Google News)
    return re.sub(r"[^a-z0-9äöüß]", "", t.lower())[:90]


def parse_google_rss(xml: bytes) -> list[dict]:
    root = ET.fromstring(xml)
    out = []
    for item in root.iter("item"):
        f = {c.tag.split("}")[-1].lower(): (c.text or "").strip() for c in item}
        try:
            d = parsedate_to_datetime(f.get("pubdate", "")).date().isoformat()
        except (TypeError, ValueError):
            continue
        titel = f.get("title", "")
        quelle = f.get("source") or (titel.rsplit(" - ", 1)[1] if " - " in titel else "")
        out.append({"titel": re.sub(r"\s+-\s+[^-]+$", "", titel), "link": f.get("link", ""), "datum": d,
                    "quelle": quelle, "text": re.sub(r"<[^>]+>", " ", f.get("description", ""))[:300]})
    return out


def fetch_google(abfrage: str) -> list[dict]:
    url = (f"https://news.google.com/rss/search?q={quote(abfrage + ' when:365d')}&hl=de&gl=DE&ceid=DE:de")
    return parse_google_rss(_get(url, timeout=45, retries=2).content)


def fetch_gdelt() -> list[dict]:
    q = "(Bäckerei OR Backstube OR Bäcker) (Insolvenz OR insolvent OR Insolvenzantrag OR Insolvenzverfahren) sourcelang:german"
    r = _get("https://api.gdeltproject.org/api/v2/doc/doc",
             {"query": q, "mode": "artlist", "format": "json", "maxrecords": 250, "timespan": "3months", "sort": "datedesc"},
             timeout=60, retries=2)
    try:
        js = r.json()
    except ValueError:
        raise RuntimeError(f"GDELT: keine JSON-Antwort ({r.text[:120]})")
    out = []
    for a in js.get("articles", []):
        s = a.get("seendate", "")
        try:
            d = datetime.strptime(s[:8], "%Y%m%d").date().isoformat()
        except ValueError:
            continue
        out.append({"titel": a.get("title", ""), "link": a.get("url", ""), "datum": d,
                    "quelle": a.get("domain", ""), "text": ""})
    return out


def filtern(artikel: list[dict]) -> list[dict]:
    treffer = []
    for a in artikel:
        t = a["titel"]
        if not (re.search(BAECKER, t, re.I) and re.search(INSOLVENZ, t, re.I)):
            continue
        land, ort = _ort(t)
        if not land:
            land, ort2 = _ort(f"{t} {a.get('text', '')}")
            ort = ort or ort2
        treffer.append({**a, "region": land, "ort": ort, "firma": firma(t)})
    return treffer


def zusammenfuehren(bestand: list[dict], neu: list[dict], heute: date, max_tage: int = 730) -> list[dict]:
    """Neue Treffer in den Bestand übernehmen; Duplikate über Schlagzeile, je Firma
    und Monat nur die früheste Meldung als eigener Fall."""
    seen = {_norm(a["titel"]): a for a in bestand}
    for a in neu:
        k = _norm(a["titel"])
        if k in seen:
            if a["region"] and not seen[k].get("region"):
                seen[k]["region"] = a["region"]
            continue
        seen[k] = {**a, "erfasst": heute.isoformat()}
    alle = [a for a in seen.values() if (heute - date.fromisoformat(a["datum"])).days <= max_tage]
    alle.sort(key=lambda a: a["datum"], reverse=True)
    faelle, schluessel = [], {}
    for a in sorted(alle, key=lambda a: a["datum"]):
        f = (a.get("firma") or "").lower()
        key = (f, a["datum"][:7]) if f else None
        if key and key in schluessel:
            schluessel[key]["weitere_berichte"] = schluessel[key].get("weitere_berichte", 0) + 1
            a["duplikat"] = True
        elif key:
            schluessel[key] = a
            a["duplikat"] = False
        else:
            a["duplikat"] = False
    return alle


STOP = {"Bäckerei", "Backstube", "Backstuben", "Bäcker", "Konditorei", "Backhaus", "Großbäckerei", "Insolvenz", "Die", "Der", "Das"}


def _schluessel(name: str) -> str:
    teile = [w for w in re.split(r"[\s\-]+", name) if w and w not in STOP]
    return (teile[0] if teile else name).lower()


def faelle_bilden(artikel: list[dict]) -> list[dict]:
    """Berichte zu Fällen bündeln: gleicher Firmenname (auch nur im Text erwähnt)
    oder – ohne Namen – gleicher Ort innerhalb von 120 Tagen."""
    namen = {}
    for a in artikel:
        if a.get("firma"):
            namen.setdefault(_schluessel(a["firma"]), a["firma"])
    faelle = []
    for a in sorted(artikel, key=lambda a: a["datum"]):
        key = next((k for k in namen if re.search(rf"(?<![a-zäöüß]){re.escape(k)}", a["titel"].lower())), None)
        name = namen.get(key) if key else None
        fall = None
        for f in faelle:
            if key and f["key"] == key:
                fall = f
            elif not key and a.get("ort") and f["ort"] == a.get("ort") and \
                    (date.fromisoformat(a["datum"]) - date.fromisoformat(f["letzte"])).days <= 120:
                fall = f
            if fall:
                break
        if fall is None and key is None and a.get("ort"):
            # ein späterer Bericht mit Namen am selben Ort übernimmt den Fall
            pass
        if fall is None:
            fall = {"key": key or f"ort:{a.get('ort') or a['titel'][:40]}", "name": name, "ort": a.get("ort"),
                    "region": a.get("region"), "erste": a["datum"], "letzte": a["datum"], "berichte": 0,
                    "titel": a["titel"], "link": a["link"], "quelle": a["quelle"]}
            faelle.append(fall)
        fall["berichte"] += 1
        fall["letzte"] = a["datum"]
        fall["titel"], fall["link"], fall["quelle"] = a["titel"], a["link"], a["quelle"]
        fall["name"] = fall["name"] or name
        fall["ort"] = fall["ort"] or a.get("ort")
        fall["region"] = fall["region"] or a.get("region")
    # Ortsfälle ohne Namen mit einem Namensfall am selben Ort zusammenlegen
    benannt = {f["ort"]: f for f in faelle if f["name"] and f["ort"]}
    ergebnis = []
    for f in faelle:
        ziel = benannt.get(f["ort"]) if not f["name"] and f["ort"] else None
        if ziel and abs((date.fromisoformat(f["erste"]) - date.fromisoformat(ziel["erste"])).days) <= 180:
            ziel["berichte"] += f["berichte"]
            ziel["erste"] = min(ziel["erste"], f["erste"])
            if f["letzte"] > ziel["letzte"]:
                ziel["letzte"], ziel["titel"], ziel["link"], ziel["quelle"] = f["letzte"], f["titel"], f["link"], f["quelle"]
            continue
        ergebnis.append(f)
    return sorted(ergebnis, key=lambda f: f["letzte"], reverse=True)


def auswerten(alle: list[dict], heute: date) -> dict:
    eindeutig = [a for a in alle if not a.get("duplikat")]
    nord = faelle_bilden([a for a in eindeutig if a.get("region")])
    bund = faelle_bilden([a for a in eindeutig if not a.get("region")])

    def neu_seit(tage, xs):
        return [f for f in xs if (heute - date.fromisoformat(f["erste"])).days <= tage]
    je_land = {}
    for f in neu_seit(365, nord):
        je_land[f["region"]] = je_land.get(f["region"], 0) + 1
    return {
        "nord": nord[:30],
        "bundesweit": bund[:15],
        "nord_30": len(neu_seit(30, nord)), "nord_90": len(neu_seit(90, nord)), "nord_365": len(neu_seit(365, nord)),
        "bund_90": len(neu_seit(90, bund)) + len(neu_seit(90, nord)),
        "berichte": len(eindeutig),
        "je_land_365": je_land,
        "erster_eintrag": min((a["datum"] for a in alle), default=None),
    }


def holen(status) -> list[dict]:
    artikel = []
    n_ok = 0
    for q in ABFRAGEN:
        try:
            artikel += fetch_google(q)
            n_ok += 1
        except Exception as exc:
            print(f"⚠ Google News {q}: {exc}")
        time.sleep(1.5)
    if n_ok:
        status.ok("Nachrichten: Google News (RSS)", f"{n_ok}/{len(ABFRAGEN)} Abfragen, {len(artikel)} Artikel")
    else:
        status.fehler("Nachrichten: Google News (RSS)", "keine Abfrage erfolgreich")
    try:
        g = fetch_gdelt()
        artikel += g
        status.ok("Nachrichten: GDELT", f"{len(g)} Artikel (3 Monate)")
    except Exception as exc:
        if "429" in str(exc):
            status.ok("Nachrichten: GDELT", "derzeit ausgelastet – Google News reicht als Hauptquelle")
        else:
            status.fehler("Nachrichten: GDELT", exc)
    return artikel
