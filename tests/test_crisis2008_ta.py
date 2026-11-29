"""2008 技術分析離場訊號頁（trend/crisis2008-ta/）的資料檢查。不碰燈號規則 v3.0。"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "trend" / "crisis2008-ta"
MK = json.loads((ROOT / "trend" / "crisis2008" / "market.json").read_text(encoding="utf-8"))

import sys
sys.path.insert(0, str(ROOT / "scripts"))
from build_crisis2008_ta import build, frames, cycle_peak_bottom, pct, r2  # noqa: E402


PAYLOAD = build(MK)


def test_peaks_and_bottoms_match_known_closes():
    spx, tw = frames(MK)
    sp, pk, sb, bot = cycle_peak_bottom(spx)
    assert str(sp.date()) == "2007-10-09" and r2(pk) == 1565.15
    assert str(sb.date()) == "2009-03-09" and r2(bot) == 676.53
    tp, tpk, tb, tbot = cycle_peak_bottom(tw)
    assert str(tp.date()) == "2007-10-29" and r2(tpk) == 9809.88
    assert str(tb.date()) == "2008-11-20" and r2(tbot) == 4089.93
    # 常見誤記：加權高點不是 10/30
    assert r2(float(tw.loc["2007-10-30", "close"])) == 9757.93
    assert PAYLOAD["spx"]["peakToBottom"] == r2(pct(676.53, 1565.15))
    assert PAYLOAD["twii"]["peakToBottom"] == r2(pct(4089.93, 9809.88))


def test_signal_dates_and_closes():
    def grab(block, sid):
        return next(s for s in block["signals"] if s["id"] == sid)

    s = grab(PAYLOAD["spx"], "sma200_first")
    assert s["date"] == "2007-11-07" and s["close"] == 1475.62
    assert s["sma200"] == 1483.12 and s["vsPeak"] == -5.72 and s["thenToBottom"] == -54.15
    assert s["whipsaw"] is True and s["reclaim"]["firstDate"] == "2007-12-05"

    s = grab(PAYLOAD["spx"], "sma200_2day")
    assert s["date"] == "2007-11-08" and s["close"] == 1474.77 and s["chart"] is False

    s = grab(PAYLOAD["spx"], "sma200_3pct")
    assert s["date"] == "2007-11-19" and s["close"] == 1433.27 and s["whipsaw"] is True

    s = grab(PAYLOAD["spx"], "death_cross")
    assert s["date"] == "2007-12-21" and s["close"] == 1484.46
    assert PAYLOAD["spx"]["goldenCrosses"][0] == "2009-06-23"

    s = grab(PAYLOAD["spx"], "prior_low_aug")
    assert s["date"] == "2008-01-08" and s["close"] == 1390.19 and s["level"] == 1406.7
    s = grab(PAYLOAD["spx"], "prior_low_mar")
    assert s["date"] == "2008-07-02" and s["close"] == 1261.52 and s["level"] == 1273.37

    s = grab(PAYLOAD["twii"], "sma200_first")
    assert s["date"] == "2007-11-21" and s["close"] == 8484.11 and s["whipsaw"] is True
    s = grab(PAYLOAD["twii"], "sma200_3pct")
    assert s["date"] == "2007-11-23" and s["close"] == 8342.2
    s = grab(PAYLOAD["twii"], "death_cross")
    assert s["date"] == "2008-01-02" and s["close"] == 8323.05
    s = grab(PAYLOAD["twii"], "death_cross_2")
    assert s["date"] == "2008-06-30" and s["close"] == 7523.54 and s["whipsaw"] is False
    s = grab(PAYLOAD["twii"], "prior_low_aug")
    assert s["date"] == "2007-12-17" and s["close"] == 7830.85
    s = grab(PAYLOAD["twii"], "prior_low_jan")
    assert s["date"] == "2008-07-01" and s["close"] == 7407.98 and s["whipsaw"] is False
    assert PAYLOAD["twii"]["sma200TurnDown"] == "2008-01-22"
    assert PAYLOAD["spx"]["sma200TurnDown"] == "2007-11-19"


def test_sma_matches_rolling_mean_on_known_day():
    spx, _ = frames(MK)
    row = spx.loc["2007-11-07"]
    assert r2(row["sma200"]) == 1483.12
    assert abs(row["sma200"] - spx.loc[: "2007-11-07", "close"].iloc[-200:].mean()) < 1e-9


def test_data_js_matches_build_and_page_uses_it():
    js = (DIR / "data.js").read_text(encoding="utf-8")
    assert js.startswith("window.CRISIS2008_TA=") and js.rstrip().endswith(";")
    obj = json.loads(js[len("window.CRISIS2008_TA="):].rstrip().rstrip(";"))
    built = build(MK)
    assert obj["spx"]["signals"] == built["spx"]["signals"]
    assert obj["twii"]["signals"] == built["twii"]["signals"]
    assert obj["spx"]["series"]["dates"][0] <= "2006-01-04"
    assert "2007-10-09" in obj["spx"]["series"]["dates"]
    html = (DIR / "index.html").read_text(encoding="utf-8")
    assert "./data.js" in html and "慈善撲克王｜" in html
    assert "非投資建議" in html
    assert "Edwards" in html
    assert "事後回看" in html


def test_home_and_timeline_cross_links():
    home = (ROOT / "home" / "index.html").read_text(encoding="utf-8")
    assert "./trend/crisis2008-ta/" in home
    assert "2008 離場訊號回看" in home
    crisis = (ROOT / "trend" / "crisis2008" / "index.html").read_text(encoding="utf-8")
    assert "../crisis2008-ta/" in crisis
    page = (DIR / "index.html").read_text(encoding="utf-8")
    assert "../crisis2008/" in page


def test_no_fabricated_roundtrip_percentages():
    for key in ("spx", "twii"):
        b = PAYLOAD[key]
        for s in b["signals"]:
            assert s["vsPeak"] == r2(pct(s["close"], b["peak"]))
            assert s["thenToBottom"] == r2(pct(b["bottom"], s["close"]))
