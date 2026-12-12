"""Öffentliche Datenquellen ohne Registrierung.

- Eurostat (JSON-stat 2.0): Erzeugerpreise (sts_inpp_m) und die Lebensmittelpreis-
  kette (prc_fpmt_m) mit dem Verbraucherpreis für Brot
- EU Agri-food Data Portal: Wochenpreise Getreide, Butter, Eier; Zucker monatlich
- OpenStreetMap über Overpass: Bäckereien und Discounter in Norddeutschland
- Bundesgesetzblatt (RSS)

Jede Funktion wirft bei Fehlern; run.py protokolliert den Status je Quelle.
Auswahlentscheidungen (welche Reihe genommen wurde) werden mitgeschrieben,
damit sie im Dashboard und im Log nachvollziehbar sind."""
from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import date, datetime
from email.utils import parsedate_to_datetime

import requests

_s = requests.Session()
_s.headers.update({"User-Agent": "baeckerei-monitor/1.0 (oeffentliche Daten; github.com/pgtpk/dashboardcomm)",
                   "Accept": "application/json, */*"})


def _get(url, params=None, timeout=90, retries=3, method="GET", data=None):
    last = None
    for i in range(retries):
        try:
            r = _s.request(method, url, params=params, data=data, timeout=timeout)
            if r.status_code in (429, 502, 503, 504):
                last = RuntimeError(f"HTTP {r.status_code}")
                time.sleep(20 * (i + 1))
                continue
            r.raise_for_status()
            return r
        except requests.RequestException as exc:  # pragma: no cover
            last = exc
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def _monat(s: str) -> str | None:
    """'2019-01', '2019M01', '2019-01-01' → '2019-01'."""
    m = re.match(r"^(\d{4})[-M]?(\d{2})", s)
    return f"{m.group(1)}-{m.group(2)}" if m else None


# --------------------------------------------------------------------------
# Eurostat
# --------------------------------------------------------------------------
EUROSTAT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"

EUROSTAT_REIHEN = {
    "ppi_mehl":           {"ds": "sts_inpp_m", "filter": {"nace_r2": "C106"}, "name": "Erzeugerpreise Mahl- und Schälmühlen"},
    "ppi_nahrungsmittel": {"ds": "sts_inpp_m", "filter": {"nace_r2": "C10"},  "name": "Erzeugerpreise Nahrungsmittel"},
    "ppi_brot":           {"ds": "sts_inpp_m", "filter": {"nace_r2": "C1071"}, "name": "Erzeugerpreise Brot und Backwaren"},
    "ppi_strom":          {"ds": "sts_inpp_m", "filter": {"nace_r2": "D351"}, "name": "Erzeugerpreise Elektrizität"},
    "ppi_gas":            {"ds": "sts_inpp_m", "filter": {"nace_r2": "D352"}, "name": "Erzeugerpreise Gasversorgung"},
    "ppi_kraftstoff":     {"ds": "sts_inpp_m", "filter": {"nace_r2": "C192"}, "name": "Erzeugerpreise Mineralölerzeugnisse"},
    "vpi_brot":           {"ds": "prc_fpmt_m", "filter": {}, "muss": [r"bread|CP01113"], "dim_muss": {"indx": r"consumer|HICP"},
                           "name": "Verbraucherpreise Brot (HVPI)"},
}


def parse_jsonstat(js: dict) -> list[dict]:
    """JSON-stat 2.0 → Liste von Reihen {codes, labels, werte: {monat: wert}}."""
    if "error" in js:
        raise RuntimeError(f"Eurostat: {js['error']}")
    ids, sizes, dims = js["id"], js["size"], js["dimension"]
    tdim = "time" if "time" in ids else ids[-1]
    cats = {}
    for d in ids:
        idx = dims[d]["category"]["index"]
        if isinstance(idx, list):
            idx = {c: i for i, c in enumerate(idx)}
        lab = dims[d]["category"].get("label", {})
        cats[d] = sorted(idx.items(), key=lambda kv: kv[1])
        cats[d] = [(c, lab.get(c, c)) for c, _ in cats[d]]
    strides = []
    acc = 1
    for s in reversed(sizes):
        strides.insert(0, acc)
        acc *= s
    vals = js.get("value", {})
    items = vals.items() if isinstance(vals, dict) else ((str(i), v) for i, v in enumerate(vals) if v is not None)
    reihen = defaultdict(dict)
    for k, v in items:
        if v is None:
            continue
        flat = int(k)
        pos = []
        for st in strides:
            pos.append(flat // st)
            flat %= st
        key, t = [], None
        for d, p in zip(ids, pos):
            if d == tdim:
                t = _monat(cats[d][p][0])
            else:
                key.append((d, cats[d][p][0], cats[d][p][1]))
        if t:
            reihen[tuple(key)][t] = float(v)
    return [{"codes": {d: c for d, c, _ in k}, "labels": {d: l for d, _, l in k}, "werte": dict(sorted(w.items()))}
            for k, w in reihen.items()]


def _punkte(r: dict, spec: dict) -> float:
    txt = " | ".join(f"{c} {l}" for c, l in zip(r["codes"].values(), r["labels"].values()))
    for rx in spec.get("muss", []):
        if not re.search(rx, txt, re.I):
            return -1
    for dim, rx in spec.get("dim_muss", {}).items():
        if dim in r["labels"] and not re.search(rx, f"{r['codes'][dim]} {r['labels'][dim]}", re.I):
            return -1
    p = len(r["werte"]) / 1000
    unit = f"{r['codes'].get('unit', '')} {r['labels'].get('unit', '')}"
    if re.search(r"=\s*100|^I\d\d", unit):
        p += 10
    if re.search(r"rate|change|PCH", unit, re.I):
        p -= 20
    if re.search(r"domestic|DOM", txt):
        p += 3
    if re.search(r"unadjusted|NSA", txt, re.I):
        p += 1
    if re.search(r"non-domestic|NDOM|non domestic", txt, re.I):
        p -= 6
    return p


def fetch_eurostat(reihe_id: str, seit: str = "2018-01") -> dict:
    spec = EUROSTAT_REIHEN[reihe_id]
    params = {"format": "JSON", "lang": "EN", "geo": "DE", "sinceTimePeriod": seit, **spec["filter"]}
    try:
        js = _get(EUROSTAT + spec["ds"], params).json()
        reihen = parse_jsonstat(js)
    except Exception:
        if not spec["filter"]:
            raise
        # Filtername unbekannt → nur nach Land filtern und selbst auswählen
        js = _get(EUROSTAT + spec["ds"], {"format": "JSON", "lang": "EN", "geo": "DE", "sinceTimePeriod": seit}).json()
        nace = spec["filter"].get("nace_r2")
        reihen = [r for r in parse_jsonstat(js) if not nace or nace in r["codes"].values()]
    best = max(reihen, key=lambda r: _punkte(r, spec), default=None)
    if not best or _punkte(best, spec) < 0:
        dims = defaultdict(set)
        for r in reihen:
            for d, c in r["codes"].items():
                dims[d].add(f"{c}={r['labels'][d][:40]}")
        probe = "; ".join(f"{d}: " + ", ".join(sorted(v)[:8]) for d, v in dims.items())
        treffer = sorted({l for r in reihen for l in r["labels"].values() if re.search(r"read|bak", l, re.I)})[:6]
        raise RuntimeError(f"Eurostat {spec['ds']}: keine passende Reihe ({len(reihen)} geprüft) · {probe} · Treffer: {treffer}")
    return {"id": reihe_id, "name": spec["name"], "quelle": f"Eurostat {spec['ds']}",
            "auswahl": best["labels"], "monat": best["werte"]}


# --------------------------------------------------------------------------
# EU Agri-food Data Portal
# --------------------------------------------------------------------------
AGRIFOOD = ["https://api.tech.ec.europa.eu/agrifood/api", "https://www.ec.europa.eu/agrifood/api"]


def _agri(pfad: str, params: dict | None = None):
    last = None
    for basis in AGRIFOOD:
        try:
            return _get(f"{basis}/{pfad}", params, retries=2).json()
        except Exception as exc:
            last = exc
    raise RuntimeError(f"Agri-food {pfad}: {last}")


def _preis(p) -> float | None:
    if p is None:
        return None
    if isinstance(p, (int, float)):
        return float(p)
    s = re.sub(r"[^\d,.\-]", "", str(p))
    if s.count(",") and not s.count("."):
        s = s.replace(",", ".")
    s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def _datum(s: str) -> date | None:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except (ValueError, TypeError):
            continue
    return None


def einheit(u: str) -> str:
    x = str(u or "").upper().replace(" ", "")
    if "100KG" in x:
        return "€/100 kg"
    if x in ("TONNES", "TONNE", "T", "€/T") or "TONN" in x:
        return "€/t"
    return u or ""


def _wochen_zu_monat(punkte: list[tuple[date, float]]) -> dict:
    m = defaultdict(list)
    for d, v in punkte:
        m[f"{d.year}-{d.month:02d}"].append(v)
    return {k: round(sum(v) / len(v), 2) for k, v in sorted(m.items())}


def _gruppieren(rows: list[dict], felder: list[str], bevorzugt: str | None = None) -> tuple[dict, list]:
    gruppen = defaultdict(list)
    for r in rows:
        d, p = _datum(r.get("beginDate") or r.get("endDate") or ""), _preis(r.get("price"))
        if d and p is not None:
            gruppen[tuple(str(r.get(f, "")) for f in felder)].append((d, p, r.get("unit", "")))
    if not gruppen:
        raise RuntimeError("keine Preise")

    neueste = max(max(d for d, _, _ in v) for v in gruppen.values())

    def score(k):
        s = len(gruppen[k])
        if (neueste - max(d for d, _, _ in gruppen[k])).days > 120:
            s -= 50_000
        if bevorzugt and any(re.search(bevorzugt, x, re.I) for x in k):
            s += 10_000
        return s
    best = max(gruppen, key=score)
    pts = sorted(gruppen[best])
    return {"auswahl": dict(zip(felder, best)), "einheit": einheit(pts[-1][2])}, [(d, p) for d, p, _ in pts]


def fetch_getreide(art: str, seit: date) -> dict:
    """art: 'weizen' oder 'roggen' – Wochenpreise Deutschland, bevorzugt Hamburg."""
    produkte = _agri("cereal/products")
    rx = {"weizen": r"(milling|bread|soft)\s*wheat|wheat.*(milling|bread)", "roggen": r"\brye\b"}[art]
    codes = []
    for p in produkte:
        code = p.get("productCode") if isinstance(p, dict) else p
        name = (p.get("productName") or p.get("name") or "") if isinstance(p, dict) else str(p)
        if re.search(rx, f"{code} {name}", re.I):
            codes.append(code)
    if not codes and art == "weizen":
        codes = ["BLTPAN", "BLT"]
    if not codes and art == "roggen":
        codes = ["SEG", "SEGPAN"]
    rows = _agri("cereal/prices", {"memberStateCodes": "DE", "productCodes": ",".join(codes),
                                    "beginDate": seit.strftime("%d/%m/%Y")})
    meta, pts = _gruppieren(rows, ["productName", "marketName", "stageName"], bevorzugt="Hamburg")
    return {"id": art, "name": {"weizen": "Brotweizen", "roggen": "Roggen"}[art], "quelle": "EU Agri-food Data Portal",
            **meta, "woche": [(d.isoformat(), p) for d, p in pts], "monat": _wochen_zu_monat(pts)}


def fetch_butter(seit: date) -> dict:
    rows = _agri("dairy/prices", {"memberStateCodes": "DE", "products": "BUTTER", "beginDate": seit.strftime("%d/%m/%Y")})
    meta, pts = _gruppieren(rows, ["product"])
    return {"id": "butter", "name": "Butter", "quelle": "EU Agri-food Data Portal", **meta,
            "woche": [(d.isoformat(), p) for d, p in pts], "monat": _wochen_zu_monat(pts)}


def fetch_eier(seit: date) -> dict:
    rows = _agri("poultry/egg/prices", {"memberStateCodes": "DE", "farmingMethods": "Barn",
                                         "beginDate": seit.strftime("%d/%m/%Y")})
    meta, pts = _gruppieren(rows, ["farmingMethod"], bevorzugt="Barn")
    return {"id": "eier", "name": "Eier (Bodenhaltung)", "quelle": "EU Agri-food Data Portal", **meta,
            "woche": [(d.isoformat(), p) for d, p in pts], "monat": _wochen_zu_monat(pts)}


def fetch_zucker(seit: date) -> dict:
    rows = _agri("sugar/prices", {"regions": "EU Average"})
    pts = defaultdict(list)
    for r in rows:
        ym, p = _monat(str(r.get("ym", "")).replace("/", "-")), _preis(r.get("price"))
        if ym and p is not None and ym >= seit.strftime("%Y-%m") and str(r.get("contractType", "")).lower() != "short":
            pts[ym].append(p)
    if not pts:
        raise RuntimeError("keine Zuckerpreise")
    return {"id": "zucker", "name": "Weißzucker (EU-Durchschnitt)", "quelle": "EU Agri-food Data Portal",
            "einheit": einheit(rows[-1].get("unit", "€/t")) if rows else "€/t",
            "monat": {k: round(sum(v) / len(v), 2) for k, v in sorted(pts.items())}}


# --------------------------------------------------------------------------
# OpenStreetMap (Overpass)
# --------------------------------------------------------------------------
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
LAENDER = {"DE-HH": "Hamburg", "DE-HB": "Bremen", "DE-NI": "Niedersachsen", "DE-SH": "Schleswig-Holstein",
           "DE-MV": "Mecklenburg-Vorpommern"}
DISCOUNTER = r"aldi|lidl|netto|penny|norma|kaufland"


def _overpass(q: str) -> dict:
    last = None
    for url in OVERPASS:
        try:
            return _get(url, method="POST", data={"data": q}, timeout=300, retries=2).json()
        except Exception as exc:
            last = exc
    raise RuntimeError(f"Overpass: {last}")


def fetch_osm_land(iso: str) -> dict:
    q = f"""[out:json][timeout:240];
area["ISO3166-2"="{iso}"][admin_level=4]->.a;
(node["shop"="bakery"](area.a);way["shop"="bakery"](area.a););
out center tags;
(node["shop"="supermarket"](area.a);way["shop"="supermarket"](area.a););
out center tags;"""
    js = _overpass(q)
    baecker, discounter, supermarkt = {}, 0, 0
    for el in js.get("elements", []):
        t = el.get("tags", {})
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        if t.get("shop") == "bakery" and lat:
            baecker[f"{el['type'][0]}{el['id']}"] = {
                "n": t.get("name", ""), "b": t.get("brand", ""), "o": t.get("addr:city", ""),
                "p": t.get("addr:postcode", ""), "lat": round(lat, 5), "lon": round(lon, 5)}
        elif t.get("shop") == "supermarket":
            supermarkt += 1
            if re.search(DISCOUNTER, f"{t.get('brand', '')} {t.get('name', '')}", re.I):
                discounter += 1
    return {"land": LAENDER[iso], "baeckereien": baecker, "supermaerkte": supermarkt, "discounter": discounter}


# --------------------------------------------------------------------------
# Bundesgesetzblatt (RSS)
# --------------------------------------------------------------------------
BGBL_RSS = "https://www.recht.bund.de/rss/feeds/rss_bgbl-1-2.xml?nn=211452"


def fetch_bgbl() -> list[dict]:
    r = _get(BGBL_RSS, timeout=60)
    root = ET.fromstring(r.content)
    out = []
    for item in root.iter("item"):
        f = {c.tag.split("}")[-1].lower(): (c.text or "").strip() for c in item}
        try:
            d = parsedate_to_datetime(f.get("pubdate", "")).date().isoformat()
        except (TypeError, ValueError):
            d = ""
        out.append({"titel": f.get("title", ""), "link": f.get("link", ""), "datum": d,
                    "text": re.sub(r"<[^>]+>", " ", f.get("description", ""))[:400]})
    return out
