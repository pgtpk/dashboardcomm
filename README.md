# Agrar-Frühwarnsystem für die LEH-Beschaffung

Dashboard, das naturwissenschaftliche Ereignisse in den Anbauregionen täglich verfolgt
und daraus **Beschaffungshypothesen** für den deutschen Lebensmitteleinzelhandel ableitet.

**Kausalkette:** Ereignis (Wetter, Dürre, Frost, Katastrophe) → Wirkung auf die Pflanze in ihrer
verwundbaren Phase → Angebot (gewichtet nach Anteil an der Weltproduktion) → Weltmarkt
(schon eingepreist?) → Einkaufspreis LEH (mit typischer Verzögerung) → Maßnahmen und Exposure.

Pilot: **Kaffee** (liquider Terminmarkt, gut messbar) und **Olivenöl** (keine Börse, größerer
Informationsvorsprung).

> Die Hypothesen sind regelbasierte Arbeitshypothesen für die Beschaffung, keine Preisprognose
> und keine Handelsempfehlung. Größenordnungen sind Regelannahmen und müssen über Backtests
> und die Trefferbilanz kalibriert werden.

---

## Einrichtung (einmalig, ca. 5 Minuten)

1. **GitHub Pages aktivieren:** Repository → *Settings* → *Pages* → bei *Source* „**GitHub Actions**“ wählen.
   *Hinweis:* Pages aus einem **privaten** Repo braucht einen kostenpflichtigen GitHub-Plan (Pro/Team).
   Die Seite selbst ist dann öffentlich erreichbar (Ausnahme: GitHub Enterprise mit privaten Pages).
2. **Ersten Lauf starten:** *Actions* → „Täglicher Lauf“ → *Run workflow*.
   Der erste Lauf dauert ca. 20–25 Minuten, weil einmalig die Klimanormalen (ERA5, 2001–2025)
   für alle Regionen berechnet werden. Danach läuft er täglich um 05:17 Uhr (MEZ) in wenigen Minuten.
3. Danach ist das Dashboard unter `https://<benutzer>.github.io/dashboardcomm/` erreichbar.
   Bis zum ersten Lauf zeigt es **DEMO-Daten** (deutlich markiert).

Lokal ansehen: `python -m pipeline.run --demo` und dann `python -m http.server -d site 8000`.

## Aufbau

```
config/commodities/*.yaml       Commodity Cards: Regionen, Gewichte, Kalender, Regeln, Weitergabe, Maßnahmen
config/beschaffung_beispiel.yaml  FIKTIVE Kontrakte (Exposure-Berechnung)
pipeline/sources.py             Datenabruf (Open-Meteo, FRED/IMF, Yahoo, EZB, NOAA, GDACS)
pipeline/climatology.py         Klimanormale je Region (einmalig, Ergebnis in data/)
pipeline/signals.py             Regel-Engine → Signale, Angebotsrisiko, Ampel
pipeline/hypotheses.py          Markt-Check, Exposure, Hypothese, Trefferbilanz
pipeline/backtest.py            Historische Fälle (Frost 2021, Dürre 2014, Olivenöl 2022/23, Kontrollfall)
pipeline/lagebild.py            Headline, Kernbotschaften und Aussage-Titel
pipeline/run.py                 Täglicher Lauf → site/data/*.json
site/                           Statisches Dashboard (Leaflet, Chart.js)
data/                           Versionierte Klimanormale und Hypothesen-Log
```

### Logik in Kürze

- **Signal:** Eine Regel einer Commodity Card greift nur in den Monaten, in denen die Pflanze
  verwundbar ist (z. B. Frost Brasilien Mai–Sep, Hitze in der Olivenblüte Apr–Jun). Gemessen wird über
  ein Fenster aus Beobachtung plus 10-Tage-Prognose; Niederschlag in % der Klimanormale.
  Stufen: Beobachten / Warnung / Kritisch.
- **Angebotsrisiko:** Summe über Regionen von *Anteil an der Weltproduktion × Stufengewicht*
  (0,2 / 0,6 / 1,0). Ampel ab 2 / 6 / 12.
- **Marktreaktion:** Preisveränderung (4 Wochen bei Tagesdaten, 3 Monate bei Monatsdaten) gegen eine
  Schwelle je Rohstoff → „noch nicht / teilweise / weitgehend eingepreist“.
- **Konfidenz:** steigt mit kritischer Stufe, Bestätigung durch Messwerte, mehreren Regionen und
  passendem ENSO-Zustand; sinkt bei reinem Prognose-Signal oder Datenlücken.
- **Exposure & Maßnahmen:** Kontrakte, deren Preisbindung im Wirkfenster endet, werden mit Menge und
  Datum gelistet; dazu Maßnahmen je Ampelstufe aus der Commodity Card.
- **Trefferbilanz:** Jede Hypothese wird mit Referenzpreis protokolliert und nach 30/90/180 Tagen
  ausgewertet (bestätigt ≥ +3 % nach 90 Tagen, widerlegt ≤ −3 %).

## Öffentlicher und interner Betrieb

Das Repo ist öffentlich. Der Workflow läuft deshalb fest im Modus `VEROEFFENTLICHUNG=oeffentlich`:

- **Keine echten Beschaffungsdaten:** Eine vorhandene `config/beschaffung.yaml` wird ignoriert;
  Exposure und Fristen zeigen immer die fiktiven Beispieldaten.
- **Keine Futures-Tageskurse:** Die ICE-Tageskurse fließen nur in die Bewertung „schon eingepreist?“ ein.
  Veröffentlicht werden ausschließlich IMF-Monatswerte; auch die Trefferbilanz rechnet mit ihnen.

Für den Einsatz mit echten Kontrakten den Code in einer **privaten Kopie** mit
`VEROEFFENTLICHUNG=intern` betreiben und das Dashboard nur geschützt hosten (Intranet, Login).
Struktur der Kontraktdatei wie `config/beschaffung_beispiel.yaml`, ohne `beispieldaten: true`.

## Aufbau des Dashboards

Gegliedert wie eine Beratungsvorlage: **Lagebild** (Headline, Kernbotschaften, nächste Fristen) →
**Risikoübersicht** über alle Rohstoffe → **Detailanalyse** je Rohstoff (Kausalkette, Karte, Preis,
Regionen, Kalender, Exposure) → **Lernschleife** (Trefferbilanz, Backtest) → **Anhang**.
Jede Abbildung trägt einen Aussage-Titel, der täglich aus den Daten abgeleitet wird
(`pipeline/lagebild.py`).

## Datenquellen und Lizenzen

| Quelle | Inhalt | Hinweis |
|---|---|---|
| [Open-Meteo](https://open-meteo.com/) | ERA5-Archiv, Wetterprognose | Kostenlos nur **nicht-kommerziell** (CC BY 4.0). Für Beratungs-/Kundeneinsatz ein Abo abschließen und den Key als Secret `OPEN_METEO_API_KEY` hinterlegen – der Code nutzt ihn automatisch. |
| [FRED](https://fred.stlouisfed.org/) / IMF | Monatspreise Arabica, Robusta, Olivenöl | ca. 1 Monat Verzug |
| Yahoo Finance | Tagesschluss ICE-Futures (KC, RC) | inoffizielle Schnittstelle, nur intern für „eingepreist?“ genutzt und nicht veröffentlicht; bei Ausfall Rückfall auf Monatswerte. Für den Produktiveinsatz einen lizenzierten Datenanbieter nutzen. |
| [EZB](https://data.ecb.europa.eu/) | Referenzkurse EUR/USD, EUR/BRL | |
| [NOAA CPC](https://www.cpc.ncep.noaa.gov/) | ENSO (Oceanic Niño Index) | |
| [GDACS](https://www.gdacs.org/) | Katastrophenmeldungen (Dürre, Zyklone, Fluten, Brände) | Anzeige im Umkreis von 400 km |

## Erweitern

- **Neuer Rohstoff:** YAML in `config/commodities/` nach Vorbild anlegen (z. B. Kakao, Orangensaft).
  Klimanormale ergänzt der nächste Lauf automatisch.
- **Schwellen nachschärfen:** Werte in den Commodity Cards anpassen; Backtest neu rechnen mit
  `python -m pipeline.backtest`.
- **Ausbaustufen:** Satelliten-Vegetationsindex (Sentinel-2/MODIS NDVI), Bodenfeuchte (SMAP),
  Poolred-Erzeugerpreise für Olivenöl, Destatis-Einfuhrpreise, ein Agent (Claude API), der
  Hypothesen gegen Nachrichtenlage und Ernteberichte prüft (Red-Team) und Texte schärft.

## Tests

```bash
pip install -r requirements.txt pytest
python -m pytest -q
```
