"""MM 指數卡的收盤價、時間窗、缺值與優先順序，不依賴每日行情快取。"""
import json
from pathlib import Path
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import mm_stage as MM  # noqa: E402


def daily(prices, volume=100):
    return pd.DataFrame({
        "date": pd.bdate_range("2024-01-01", periods=len(prices)),
        "close": prices, "volume": volume,
        "high": 9999, "low": 1,
    })


def analyze(prices, volume=100):
    result = MM.analyze(daily(prices, volume), "Yahoo")
    json.dumps(result, allow_nan=False)
    return result


def test_rising_close_windows_and_slopes():
    m = analyze(range(1, 301))
    assert [m[f"ma{n}"] for n in (20, 50, 150, 200)] == [290.5, 275.5, 225.5, 200.5]
    assert m["ma150_slope_1m_pct"] == round(2000 / 205.5, 2)
    assert m["ma200_slope_1m_pct"] == round(2000 / 180.5, 2)
    assert m["ma200_slope_prev_month_pct"] == round(2000 / 160.5, 2)
    assert m["high_52w"] == 300 and m["low_52w"] == 49
    assert m["high_52w_date"] == m["asof"]
    assert m["template_score"] == 7 and m["stage"] == "Ⅱ 上升加速"
    assert m["segments"]["recent20"]["low_close"] == 281
    assert m["segments"]["prior20"]["high_close"] == 280


def test_template_inclusive_bounds_and_strict_ma_comparisons():
    m = analyze([100] * 251 + [130])
    assert m["template_checks"][5]["status"] == "通過"
    m = analyze([200] * 251 + [150])
    assert m["template_checks"][6]["status"] == "通過"
    flat = analyze([100] * 300)
    assert flat["template_score"] == 1
    assert flat["stage"] == "過渡中"
    assert flat["segments"]["days_below_ma200"] == flat["segments"]["days_above_ma200"] == 0


def test_stage_i_and_equal_slopes():
    m = analyze([100] * 260 + [90, 110] * 10 + [99, 101] * 10)
    assert m["stage"] == "Ⅰ 打底"
    assert m["ma200_slope_1m_pct"] == m["ma200_slope_prev_month_pct"] == 0


def test_stage_iii_can_use_only_first_day_of_prior_segment_and_iv_takes_priority():
    base = list(range(100, 362)) + [320] * 19
    df = daily(base + [340] * 19 + [200])
    m = MM.analyze(df, "Yahoo")
    assert m["segments"]["prior_stage_ii_dates"] == [str(df["date"].iloc[-40].date())]
    assert m["stage"] == "Ⅲ 高檔轉弱"
    crash = analyze(base + [20] * 19 + [10])
    assert crash["stage_checks"]["III"] and crash["stage_checks"]["IV"]
    assert crash["stage"] == "Ⅳ 下行衰退"


@pytest.mark.parametrize("below, expected", [(10, "過渡中"), (11, "Ⅳ 下行衰退")])
def test_stage_iv_requires_strict_majority(below, expected):
    m = analyze([100] * 250 + [90] * 30 + [110] * (20 - below) + [60] * below)
    assert m["segments"]["days_below_ma200"] == below
    assert m["stage"] == expected


def test_only_decisive_missing_history_blocks_classification():
    m = analyze(range(1, 221))
    assert m["template_score"] == 5 and m["stage"] == "資料不足"
    assert m["stage_checks"]["II"] is None and len(m["missing"]) == 2
    assert m["low_52w"] is None and m["ma200_slope_prev_month_pct"] is None
    assert all(row["status"] == "缺資料" for row in m["template_checks"][5:])
    assert analyze(range(500, 280, -1))["stage"] == "Ⅳ 下行衰退"
    # M200 不足，但 C 和 M50 已低於 M150，兩項都確定未過。
    short = analyze(range(300, 140, -1))
    assert short["template_checks"][0]["status"] == short["template_checks"][3]["status"] == "未過"
    assert analyze([])["stage"] == "資料不足"


def test_volume_uses_prior_twenty_excluding_today_and_does_not_count_flat_days():
    # 第 21 日比此前均量多 1，次日等於此前均量，最後一日放量但平收。
    vols = [80] + [100] * 19 + [100, 100] + [90] * 17 + [500]
    prices = [100] * 20 + [101] + [99] * 19
    m = analyze(prices, vols)
    assert (m["volume"]["U"], m["volume"]["D"], m["volume_status"]) == (1, 0, "偏承接")
    assert analyze(prices, 100)["volume_status"] == "中性"
    assert analyze(prices, [100] * 21 + [200] + [100] * 18)["volume_status"] == "偏賣壓"


@pytest.mark.parametrize("idx, value", [(-1, 0), (-40, 0), (-2, None), (-15, float("inf"))])
def test_incomplete_volume_does_not_change_stage(idx, value):
    vol = [100] * 300
    vol[idx] = value
    m = analyze(range(1, 301), vol)
    assert m["volume_status"] == "缺量" and m["volume"]["U"] is None
    assert m["stage_code"] == "II"
    if idx == -1:
        assert "當日缺量" in m["volume"]["note"]


def test_unknown_volume_source_and_single_index_error():
    df = daily(range(1, 301))
    assert MM.analyze(df, None)["volume_status"] == "缺量"
    bad = analyze([100] * 299 + [float("nan")])
    assert bad["stage"] == "資料不足" and bad["missing"]
    assert bad["ma200"] is None and len(bad["template_checks"]) == 7
    assert MM.analyze(df, "Yahoo")["stage_code"] == "II"


def test_published_mm_matches_index_dates_and_js():
    raw = (ROOT / "trend/data.json").read_text()
    assert (ROOT / "trend/data.js").read_text() == "window.SITE_DATA = " + raw.rstrip() + ";\n"
    data = json.loads(raw)["analysis"]
    for name, ix in data["indices"].items():
        m = ix["mm"]
        assert (m["asof"], m["close"]) == (ix["last"]["date"], ix["last"]["close"])
        checks = m["template_checks"]
        assert [row["number"] for row in checks] == list(range(1, 8))
        assert m["template_score"] == sum(row["status"] == "通過" for row in checks)
        assert m["stage"] == MM.STAGES[m["stage_code"]]
        if name == "TWII" and data["meta"]["tw_source"][name]["price_source"] == "TWSE":
            assert "證交所" in m["volume"]["source"] and "成交金額" in m["volume"]["source"]
