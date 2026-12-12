# Bäckerei-Monitor Nord

Frühwarnsystem für Bäckereien in Hamburg, Bremen, Niedersachsen, Schleswig-Holstein und
Mecklenburg-Vorpommern – ausschließlich mit öffentlichen Daten. Es übersetzt Preis-,
Lohn- und Gesetzesänderungen in die Gewinn- und Verlustrechnung typischer Betriebe:
„Wie viel Cent fehlen pro Brötchen?“

Dashboard: `https://pgtpk.github.io/dashboardcomm/baeckerei/`

## Was es zeigt

| Baustein | Inhalt | Quelle |
|---|---|---|
| Kostenampel | Preisentwicklung je Kostenblock zum Vorjahr und Beitrag zum Preisbedarf | Eurostat (Erzeugerpreise), EU Agri-food Data Portal, Mindestlohn |
| Brötchenrechner | Preisbedarf je Betriebstyp in Prozent und Cent; eigene Preise eingebbar; Ausblick auf Januar | Muster-GuV (Annahmen) |
| Verlauf & Backtest | Preisbedarf gegen Verbraucherpreise für Brot seit 2021, Vorlauf in Monaten | Eurostat HVPI Brot |
| Frühindikatoren | Brotweizen und Roggen (Hamburg/Mannheim), Butter, Eier, Zucker | EU Agri-food Data Portal |
| Fristen | Geprüfte Termine mit Bedeutung für Bäckereien | `config/fristen.yaml` |
| Gesetzesradar | Neue Verkündungen im Bundesgesetzblatt mit Stichwortbezug (120 Tage) | recht.bund.de (RSS) |
| Standorte | Bäckereien je Land, größte Filialisten, Discounter-Dichte, Veränderungen ab dem zweiten Monat | OpenStreetMap (Overpass) |

## Betrieb

Workflow „Bäckerei-Monitor Nord“: montags automatisch, sonst über *Actions → Run workflow*.
Läuft auch bei jeder Änderung am Code oder an der Konfiguration. Ergebnisse liegen in
`site/baeckerei/data/`, der Standort-Abzug in `baeckerei/data/osm_snapshot.json`.

Lokal: `python -m baeckerei.run` (echte Daten) oder `python -m baeckerei.run --demo`.

## Annahmen anpassen

- `config/betriebstypen.yaml` – Kostenanteile, Brötchen- und Brotpreise je Betriebstyp
- `config/kostenbloecke.yaml` – Zuordnung Kostenblock → Indikator, Tarifannahme, Mindestlohnstufen
- `config/fristen.yaml` – Fristen (nur mit Quelle) und Stichwörter für den Gesetzesradar

## Grenzen

- Kosten sind bundesweite Indikatoren; regional sind Standorte, Fristen und Getreidemärkte.
- Keine Echtzeit-Absatzdaten; Erzeugerpreise kommen mit ein bis zwei Monaten Verzug.
- OpenStreetMap ist nicht vollständig; Änderungen können Kartierungsänderungen sein.
- Personal (Tarif) und Miete/Sonstiges sind Annahmen, bis Pilotbetriebe kalibrieren.

Lizenzen: Eurostat und Europäische Kommission – Weiterverwendung mit Quellenangabe;
OpenStreetMap – ODbL (© OpenStreetMap-Mitwirkende).
