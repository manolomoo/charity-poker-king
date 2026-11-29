"""2008 金融海嘯大事紀頁（trend/crisis2008/）的資料檢查。不碰燈號規則 v3.0。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "trend" / "crisis2008"
EV = json.loads((DIR / "events.json").read_text(encoding="utf-8"))
MK = json.loads((DIR / "market.json").read_text(encoding="utf-8"))


def test_events_complete_and_phases_valid():
    ev = EV["events"]
    assert len(ev) == 108
    assert [e["id"] for e in ev] == list(range(1, 109))
    assert {e["phase"] for e in ev} <= set(EV["phases"])
    assert [e["date"] for e in ev] == sorted(e["date"] for e in ev)
    assert sum(e["main"] for e in ev) > 0


def test_market_series_are_aligned_and_sorted():
    us, tw = MK["us"], MK["tw"]
    for k in ("spx", "dji", "ixic"):
        assert len(us[k]) == len(us["dates"])
    assert len(tw["close"]) == len(tw["dates"])
    assert us["dates"] == sorted(set(us["dates"]))
    assert tw["dates"] == sorted(set(tw["dates"]))
    assert us["dates"][0] <= "2004-01-01" and us["dates"][-1] >= "2010-12-01"
    assert tw["dates"][0] <= "2004-01-01" and tw["dates"][-1] >= "2010-12-01"


def test_known_closes_match_event_text():
    d = {k: dict(zip(MK["us"]["dates"], MK["us"][k])) for k in ("spx", "dji")}
    assert d["spx"]["2007-10-09"] == 1565.15 and d["dji"]["2007-10-09"] == 14164.53
    assert d["spx"]["2008-11-20"] == 752.44
    assert d["spx"]["2009-03-09"] == 676.53 and d["dji"]["2009-03-09"] == 6547.05
    assert round(d["dji"]["2008-09-29"] - d["dji"]["2008-09-26"], 2) == -777.68


def test_event_mapping_lands_on_first_trading_day_on_or_after():
    for e in EV["events"]:
        for key, dates in (("atUs", MK["us"]["dates"]), ("atTw", MK["tw"]["dates"])):
            i = e[key]
            if i is None:
                assert e["id"] == 108  # 2020 年，只列清單
                continue
            assert dates[i] >= e["date"]
            assert i == 0 or dates[i - 1] < e["date"]


def test_only_the_2020_event_is_off_chart():
    off = [e["id"] for e in EV["events"] if e["atUs"] is None and e["atTw"] is None]
    assert off == [108]


def test_data_js_matches_json_and_page_uses_it():
    js = (DIR / "data.js").read_text(encoding="utf-8")
    assert js.startswith("window.CRISIS2008=") and js.rstrip().endswith(";")
    obj = json.loads(js[len("window.CRISIS2008="):].rstrip().rstrip(";"))
    assert obj["events"] == EV["events"] and obj["market"] == MK
    html = (DIR / "index.html").read_text(encoding="utf-8")
    assert './data.js' in html and "慈善撲克王｜" in html


def test_home_links_to_page():
    home = (ROOT / "home" / "index.html").read_text(encoding="utf-8")
    assert './trend/crisis2008/' in home
