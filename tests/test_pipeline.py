from datetime import date, timedelta

from pipeline import config
from pipeline.climatology import build_from_days, doy_index
from pipeline.hypotheses import aktualisiere_log, erzeuge_hypothese, exposure, markt_kennzahlen
from pipeline.signals import bewerte_regel, bewerte_rohstoff
from pipeline.sources import parse_gdacs, parse_oni_state

HEUTE = date(2026, 7, 15)


def _tage(n_vor, n_nach, tmin=10.0, tmax=25.0, precip=2.0, start=HEUTE):
    return [{"date": start + timedelta(days=i), "tmin": tmin, "tmax": tmax, "precip": precip, "forecast": i > 0}
            for i in range(-n_vor, n_nach + 1)]


def _klima(precip=2.0):
    return {"precip": [precip] * 366, "tmin": [10.0] * 366, "tmax": [25.0] * 366}


def _karte(rid):
    return next(k for k in config.lade_karten() if k["id"] == rid)


def test_doy_index_schaltjahr():
    assert doy_index(date(2023, 3, 1)) == doy_index(date(2024, 3, 1)) == 60
    assert doy_index(date(2024, 2, 29)) == 59


def test_frost_beobachtet_kritisch():
    regel = next(r for r in _karte("kaffee")["regeln"] if r["id"] == "frost_arabica_br")
    tage = _tage(30, 10)
    tage[28]["tmin"] = -0.5  # vor zwei Tagen beobachtet
    erg = bewerte_regel(regel, tage, None, HEUTE)
    assert erg["stufe"] == 3 and erg["basis"] == "beobachtet"


def test_frost_nur_prognose():
    regel = next(r for r in _karte("kaffee")["regeln"] if r["id"] == "frost_arabica_br")
    tage = _tage(30, 10)
    tage[-3]["tmin"] = 1.0
    erg = bewerte_regel(regel, tage, None, HEUTE)
    assert erg["stufe"] == 2 and erg["basis"] == "Prognose"


def test_niederschlag_prozent_und_trockenzeit():
    regel = next(r for r in _karte("olivenoel")["regeln"] if r["id"] == "duerre_halbjahr")
    erg = bewerte_regel(regel, _tage(200, 10, precip=0.8), _klima(2.0), HEUTE)
    assert erg["wert"] == 40 and erg["stufe"] == 3
    erg2 = bewerte_regel(regel, _tage(200, 10, precip=0.0), _klima(0.1), HEUTE)
    assert erg2["wert"] is None and erg2["stufe"] == 0  # unter min_normal_mm


def test_ruhige_lage_keine_hypothese():
    karte = _karte("kaffee")
    wetter = {r["id"]: _tage(200, 10) for r in karte["regionen"]}
    bew = bewerte_rohstoff(karte, wetter, {r["id"]: _klima() for r in karte["regionen"]}, HEUTE)
    assert bew["ampel"] == 0
    assert erzeuge_hypothese(karte, bew, {"referenz_kennzahlen": None}, None, {"kontrakte": []}, HEUTE) is None


def test_frost_erzeugt_hypothese_mit_exposure():
    karte = _karte("kaffee")
    wetter = {r["id"]: _tage(200, 10) for r in karte["regionen"]}
    for rid in ("sul_de_minas", "mogiana", "cerrado"):
        wetter[rid][198]["tmin"] = -1.0
    bew = bewerte_rohstoff(karte, wetter, {}, HEUTE)
    assert bew["ampel"] == 3
    hyp = erzeuge_hypothese(karte, bew, {"referenz_kennzahlen": None}, {"phase": "neutral", "label": "x"},
                            config.lade_beschaffung(), HEUTE)
    assert hyp["haupt_regel"] == "frost_arabica_br"
    assert hyp["konfidenz"] == "hoch"
    assert hyp["exposure"]["menge_im_wirkfenster_t"] > 0
    assert any("Gespräch vorbereiten" in m for m in hyp["massnahmen"])


def test_markt_und_log_auswertung():
    tage = [(date(2026, 1, 1) + timedelta(days=i), 100.0 + i * 0.1) for i in range(300)]
    kz = markt_kennzahlen({"tag": tage}, date(2026, 4, 1))
    assert kz["aufloesung"] == "Tag" and kz["veraenderung_kurz"] > 0
    markt = {"kaffee": {"referenz_kennzahlen": kz, "referenz_reihe": {"tag": tage}}}
    h = {"rohstoff": "kaffee", "haupt_regel": "frost_arabica_br", "titel": "t", "stufe": 2,
         "konfidenz": "mittel", "richtung": "steigend", "eingepreist": {"status": "offen"}}
    log = aktualisiere_log([], [h], markt, date(2026, 4, 1))
    log = aktualisiere_log(log, [h], markt, date(2026, 4, 10))
    assert len(log) == 1 and log[0]["tage_aktiv"] == 10
    log = aktualisiere_log(log, [], markt, date(2026, 7, 15))
    assert log[0]["status"] == "bestätigt" and "90" in log[0]["auswertung"]


def test_exposure_wirkfenster():
    karte = _karte("olivenoel")
    b = {"kontrakte": [{"id": "A", "rohstoff": "olivenoel", "menge_t_jahr": 100, "preis_fix_bis": "2026-09-30"},
                       {"id": "B", "rohstoff": "olivenoel", "menge_t_jahr": 300, "preis_fix_bis": "2028-01-31"}]}
    e = exposure(karte, b, HEUTE)
    assert [k["id"] for k in e["kontrakte"]] == ["A"] and e["anteil_pct"] == 25


def test_klimanormale_glaettung():
    tage = [{"date": date(2020, 1, 1) + timedelta(days=i), "precip": 3.0, "tmin": 5, "tmax": 15} for i in range(366)]
    k = build_from_days(tage)
    assert len(k["precip"]) == 366 and abs(k["precip"][100] - 3.0) < 1e-6


def test_parser():
    xml = """<rss xmlns:gdacs="http://www.gdacs.org" xmlns:geo="http://www.w3.org/2003/01/geo/wgs84_pos#"><channel>
    <item><title>Drought</title><link>x</link><gdacs:eventtype>DR</gdacs:eventtype><gdacs:alertlevel>Orange</gdacs:alertlevel>
    <geo:Point><geo:lat>-20.1</geo:lat><geo:long>-45.2</geo:long></geo:Point></item></channel></rss>"""
    ev = parse_gdacs(xml)
    assert ev[0]["typ"] == "DR" and ev[0]["lat"] == -20.1
    st = parse_oni_state([{"saison": "SON", "jahr": 2026, "anomalie": -0.7}])
    assert st["phase"] == "la_nina"


def test_demo_lauf(tmp_path, monkeypatch):
    from pipeline import run
    monkeypatch.setattr(config, "SITE_DATA_DIR", tmp_path / "site")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    assert run.main(["--demo", "--datum", "2026-12-12"]) == 0
    assert (tmp_path / "site" / "lage.json").exists()


def test_oeffentlicher_modus_ohne_tageskurse_und_mit_lagebild(tmp_path, monkeypatch):
    import json
    from pipeline import run
    monkeypatch.setattr(config, "SITE_DATA_DIR", tmp_path / "site")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "VEROEFFENTLICHUNG", "oeffentlich")
    assert run.main(["--demo", "--datum", "2026-12-12"]) == 0
    preise = json.loads((tmp_path / "site" / "preise.json").read_text())
    assert all(r["tag"] is None for k in preise.values() for r in k.values())
    lage = json.loads((tmp_path / "site" / "lage.json").read_text())
    lb = lage["lagebild"]
    assert lb["headline"] and len(lb["kernbotschaften"]) >= 2
    assert set(lb["rohstoffe"]) == {"kaffee", "olivenoel"}


def test_echte_beschaffung_wird_oeffentlich_ignoriert(tmp_path, monkeypatch):
    echt = tmp_path / "beschaffung.yaml"
    echt.write_text("kontrakte: [{id: GEHEIM, rohstoff: kaffee, menge_t_jahr: 1, preis_fix_bis: '2027-01-01'}]\n")
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    (tmp_path / "beschaffung_beispiel.yaml").write_text("beispieldaten: true\nkontrakte: []\n")
    monkeypatch.setattr(config, "VEROEFFENTLICHUNG", "oeffentlich")
    assert config.lade_beschaffung()["beispieldaten"] is True
    monkeypatch.setattr(config, "VEROEFFENTLICHUNG", "intern")
    assert config.lade_beschaffung()["kontrakte"][0]["id"] == "GEHEIM"
