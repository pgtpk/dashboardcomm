from datetime import date

from baeckerei import fristen, index as ix, radar
from baeckerei.quellen import _preis, parse_jsonstat


def test_preisbedarf_und_beitraege():
    anteile = {"mehl": 10, "personal": 40, "rest": 40}
    reihen = {"mehl": {"2025-01": 100, "2026-01": 120}, "personal": {"2025-01": 10, "2026-01": 11}, "rest": {"2025-01": 1, "2026-01": 1}}
    pb = ix.preisbedarf(anteile, reihen, "2025-01", "2026-01")
    # (10*1.2 + 40*1.1 + 40*1)/90 - 1 = 96/90 - 1
    assert abs(pb["prozent"] - round(100 * (96 / 90 - 1), 2)) < 1e-9
    assert pb["beitraege"]["mehl"] == round(100 * 10 * 0.2 / 90, 2)
    assert pb["abdeckung_pct"] == 100


def test_fehlender_block_wird_ausgewiesen():
    pb = ix.preisbedarf({"a": 50, "b": 40}, {"a": {"2025-01": 1, "2026-01": 2}}, "2025-01", "2026-01")
    assert pb["fehlend"] == ["b"] and pb["abdeckung_pct"] == 56


def test_mindestlohn_stufen_und_vorlauf():
    liste = ix.monate("2026-11", "2027-02")
    r = ix.mindestlohn_reihe([{"ab": "2026-01", "eur": 13.9}, {"ab": "2027-01", "eur": 14.6}], liste)
    assert r["2026-12"] == 13.9 and r["2027-01"] == 14.6
    v = ix.vorlauf([{"monat": "2021-10", "preisbedarf": 6}], {"2022-08": 5.5, "2022-07": 4}, 5, "2021-01")
    assert v["vorlauf_monate"] == 10


def test_jsonstat_parser():
    js = {"id": ["unit", "geo", "time"], "size": [1, 1, 3],
          "dimension": {"unit": {"category": {"index": {"I21": 0}, "label": {"I21": "Index, 2021=100"}}},
                        "geo": {"category": {"index": {"DE": 0}, "label": {"DE": "Germany"}}},
                        "time": {"category": {"index": {"2024-01": 0, "2024-02": 1, "2024-03": 2}}}},
          "value": {"0": 101.0, "2": 103.5}}
    r = parse_jsonstat(js)
    assert r[0]["werte"] == {"2024-01": 101.0, "2024-03": 103.5}
    assert r[0]["labels"]["unit"].startswith("Index")


def test_preis_parser():
    assert _preis("€185.00") == 185.0 and _preis("1,5") == 1.5 and _preis(None) is None


def test_radar_vergleich():
    jetzt = {"Hamburg": {"baeckereien": {"n1": {"n": "Junge", "b": "Junge", "lat": 1, "lon": 1},
                                          "n3": {"n": "Neu", "b": "", "lat": 1, "lon": 1}}, "discounter": 1, "supermaerkte": 2}}
    vorher = {"datum": "2026-11-01", "laender": {"Hamburg": {"n1": {"n": "Junge", "lat": 1, "lon": 1}, "n2": {"n": "Alt", "lat": 1, "lon": 1}}}}
    r = radar.auswerten(jetzt, vorher)
    assert r["neu_anzahl"] == 1 and r["weg_anzahl"] == 1 and r["summe"] == 2


def test_fristen_und_gesetzesradar():
    k = fristen.kalender([{"datum": "2027-01-01", "thema": "x"}, {"datum": "2020-01-01", "thema": "alt"}], date(2026, 12, 12))
    assert [f["thema"] for f in k] == ["x"] and k[0]["tage"] == 20
    g = fristen.gesetzesradar([{"titel": "Verordnung zum Mindestlohn", "text": ""}, {"titel": "Zollgesetz", "text": ""}], ["Mindestlohn"])
    assert len(g) == 1


def test_demo_lauf(tmp_path, monkeypatch):
    from baeckerei import run
    monkeypatch.setattr(run, "SITE", tmp_path)
    monkeypatch.setattr(run, "DATA", tmp_path)
    assert run.main(["--demo", "--datum", "2026-12-12"]) == 0
    assert (tmp_path / "lage.json").exists()


def test_insolvenzradar():
    from baeckerei import insolvenzen as ins
    art = [{"titel": "Mecklenburger Backstuben stellen Insolvenzantrag", "link": "a", "datum": "2026-05-02", "quelle": "NDR", "text": ""},
           {"titel": "Bäckerei Müller aus Lübeck ist insolvent", "link": "b", "datum": "2026-11-20", "quelle": "LN", "text": ""},
           {"titel": "Bäckerei Müller aus Lübeck ist insolvent - LN", "link": "c", "datum": "2026-11-21", "quelle": "LN", "text": ""},
           {"titel": "Insolvenz bei Autozulieferer in Kiel", "link": "d", "datum": "2026-11-20", "quelle": "KN", "text": ""},
           {"titel": "Großbäckerei in Bayern meldet Insolvenz", "link": "e", "datum": "2026-10-01", "quelle": "BR", "text": ""}]
    t = ins.filtern(art)
    assert len(t) == 4  # Autozulieferer fällt raus
    alle = ins.zusammenfuehren([], t, date(2026, 12, 13))
    a = ins.auswerten(alle, date(2026, 12, 13))
    assert a["nord_365"] == 2 and a["je_land_365"] == {"Mecklenburg-Vorpommern": 1, "Schleswig-Holstein": 1}
    assert {f["name"] for f in a["nord"]} == {"Mecklenburger Backstuben", "Bäckerei Müller"}
    assert ins.firma("Bäckerei Müller aus Lübeck ist insolvent") == "Bäckerei Müller"
    assert len(a["bundesweit"]) == 1
