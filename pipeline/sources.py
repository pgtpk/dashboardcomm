"""Datenquellen. Jede Funktion liefert einfache Python-Strukturen und wirft bei
Fehlern eine Exception; die Orchestrierung (run.py) fängt sie ab und meldet den
Status im Dashboard. Keine API-Keys nötig, außer optional für Open-Meteo
(kommerzielle Nutzung, siehe README)."""
from __future__ import annotations

import csv
import io
import os
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

import requests

UA = {"User-Agent": "agrar-fruehwarnsystem/1.0 (+https://github.com)"}
_session = requests.Session()
_session.headers.update(UA)

OPEN_METEO_KEY = os.environ.get("OPEN_METEO_API_KEY", "").strip()
DAILY_VARS = "temperature_2m_max,temperature_2m_min,precipitation_sum"


def _get(url: str, params: dict | None = None, timeout: int = 60, retries: int = 3) -> requests.Response:
    last = None
    for attempt in range(retries):
        try:
            r = _session.get(url, params=params, timeout=timeout)
            if r.status_code == 429:
                time.sleep(65)
                continue
            r.raise_for_status()
            return r
        except requests.RequestException as exc:  # pragma: no cover - Netzwerk
            last = exc
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Abruf fehlgeschlagen: {url} ({last})")


# --------------------------------------------------------------------------
# Wetter: Open-Meteo (ERA5-Reanalyse für die Vergangenheit, Modellmix als Prognose)
# --------------------------------------------------------------------------
def _om_url(kind: str) -> str:
    if OPEN_METEO_KEY:
        return {"forecast": "https://customer-api.open-meteo.com/v1/forecast",
                "archive": "https://customer-archive-api.open-meteo.com/v1/archive"}[kind]
    return {"forecast": "https://api.open-meteo.com/v1/forecast",
            "archive": "https://archive-api.open-meteo.com/v1/archive"}[kind]


def _om_params(extra: dict) -> dict:
    p = {"daily": DAILY_VARS, "timezone": "GMT"}
    p.update(extra)
    if OPEN_METEO_KEY:
        p["apikey"] = OPEN_METEO_KEY
    return p


def _om_daily(payload: dict, forecast_from: date | None = None) -> list[dict]:
    d = payload["daily"]
    out = []
    for i, t in enumerate(d["time"]):
        day = date.fromisoformat(t)
        out.append({
            "date": day,
            "tmax": d["temperature_2m_max"][i],
            "tmin": d["temperature_2m_min"][i],
            "precip": d["precipitation_sum"][i],
            "forecast": bool(forecast_from and day >= forecast_from),
        })
    return out


def fetch_weather(lat: float, lon: float, today: date, past_days: int, forecast_days: int = 16) -> list[dict]:
    """Tageswerte von today-past_days bis today+forecast_days. Ältere Tage aus
    dem Archiv, die letzten ~10 Tage und die Prognose aus der Forecast-API."""
    days: dict[date, dict] = {}
    if past_days > 10:
        start = today - timedelta(days=past_days)
        end = today - timedelta(days=6)
        r = _get(_om_url("archive"), _om_params({"latitude": lat, "longitude": lon,
                                                  "start_date": start.isoformat(), "end_date": end.isoformat()}))
        for row in _om_daily(r.json()):
            if row["tmin"] is not None:
                days[row["date"]] = row
    r = _get(_om_url("forecast"), _om_params({"latitude": lat, "longitude": lon,
                                               "past_days": 10, "forecast_days": min(forecast_days, 16)}))
    for row in _om_daily(r.json(), forecast_from=today + timedelta(days=1)):
        if row["tmin"] is not None:
            days[row["date"]] = row
    return [days[k] for k in sorted(days)]


def fetch_weather_archive(lat: float, lon: float, start: date, end: date) -> list[dict]:
    r = _get(_om_url("archive"), _om_params({"latitude": lat, "longitude": lon,
                                              "start_date": start.isoformat(), "end_date": end.isoformat()}), timeout=120)
    return [row for row in _om_daily(r.json()) if row["tmin"] is not None]


# --------------------------------------------------------------------------
# Marktpreise
# --------------------------------------------------------------------------
def fetch_fred(series_id: str) -> list[tuple[date, float]]:
    """Monatsreihe aus FRED (CSV-Download ohne API-Key)."""
    r = _get("https://fred.stlouisfed.org/graph/fredgraph.csv", {"id": series_id})
    rows = list(csv.reader(io.StringIO(r.text)))
    out = []
    for row in rows[1:]:
        try:
            out.append((date.fromisoformat(row[0]), float(row[1])))
        except (ValueError, IndexError):
            continue
    if not out:
        raise RuntimeError(f"FRED {series_id}: keine Daten")
    return out


def fetch_yahoo(symbol: str, rng: str = "2y") -> list[tuple[date, float]]:
    """Tagesschlusskurse eines Futures-Kontrakts. Inoffizielle Schnittstelle –
    kann ausfallen; das Dashboard fällt dann auf Monatswerte (FRED) zurück."""
    r = _get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
             {"range": rng, "interval": "1d"}, retries=2)
    res = r.json()["chart"]["result"][0]
    closes = res["indicators"]["quote"][0]["close"]
    out = []
    for ts, c in zip(res["timestamp"], closes):
        if c is not None:
            out.append((datetime.utcfromtimestamp(ts).date(), round(float(c), 2)))
    if len(out) < 30:
        raise RuntimeError(f"Yahoo {symbol}: zu wenige Daten")
    return out


def fetch_ecb_fx(currency: str, start: date) -> list[tuple[date, float]]:
    """Referenzkurs der EZB: Einheiten `currency` je 1 EUR."""
    r = _get(f"https://data-api.ecb.europa.eu/service/data/EXR/D.{currency}.EUR.SP00.A",
             {"format": "csvdata", "startPeriod": start.isoformat()})
    reader = csv.DictReader(io.StringIO(r.text))
    out = []
    for row in reader:
        try:
            out.append((date.fromisoformat(row["TIME_PERIOD"]), float(row["OBS_VALUE"])))
        except (ValueError, KeyError):
            continue
    if not out:
        raise RuntimeError(f"EZB {currency}: keine Daten")
    return out


# --------------------------------------------------------------------------
# Kontext: ENSO und Katastrophenmeldungen
# --------------------------------------------------------------------------
def fetch_oni() -> dict:
    """Oceanic Niño Index der NOAA (gleitende 3-Monats-Anomalie)."""
    r = _get("https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt")
    rows = [ln.split() for ln in r.text.strip().splitlines()[1:] if ln.strip()]
    rows = [x for x in rows if len(x) == 4]
    hist = [{"saison": x[0], "jahr": int(x[1]), "anomalie": float(x[3])} for x in rows[-12:]]
    return parse_oni_state(hist)


def parse_oni_state(hist: list[dict]) -> dict:
    last = hist[-1]
    v = last["anomalie"]
    phase = "el_nino" if v >= 0.5 else "la_nina" if v <= -0.5 else "neutral"
    label = {"el_nino": "El Niño", "la_nina": "La Niña", "neutral": "ENSO-neutral"}[phase]
    return {"phase": phase, "label": label, "anomalie": v, "saison": f"{last['saison']} {last['jahr']}", "verlauf": hist}


def fetch_gdacs() -> list[dict]:
    """Aktuelle Ereignisse (Dürre, Zyklon, Flut, Waldbrand, Vulkan) aus GDACS."""
    r = _get("https://www.gdacs.org/xml/rss.xml")
    return parse_gdacs(r.text)


def parse_gdacs(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    events = []
    for item in root.iter("item"):
        rec = {"titel": None, "link": None, "typ": None, "stufe": None, "lat": None, "lon": None, "datum": None}
        for child in item:
            tag = child.tag.split("}")[-1].lower()
            text = (child.text or "").strip()
            if tag == "title":
                rec["titel"] = text
            elif tag == "link":
                rec["link"] = text
            elif tag == "eventtype":
                rec["typ"] = text
            elif tag == "alertlevel":
                rec["stufe"] = text
            elif tag == "pubdate":
                rec["datum"] = text
            elif tag == "point":
                for g in child:
                    gt = g.tag.split("}")[-1].lower()
                    if gt == "lat":
                        rec["lat"] = float(g.text)
                    elif gt == "long":
                        rec["lon"] = float(g.text)
        if rec["lat"] is not None and rec["typ"] in {"DR", "TC", "FL", "WF", "VO", "EQ"}:
            events.append(rec)
    return events
