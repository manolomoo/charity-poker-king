"""第 8 項 HMV 量 Z（規則 v3.1）：純計算、週K／日K 列、QLD 日K 列的 7 天維持。不碰網路。

QLD／TQQQ／SOXL 週K＝COBB（原檢查表）；00631L 週K 與 QLD 日K＝COBB Threads 貼文（https://www.threads.com/share/BAcf_w5ryc）。QLD 日K 的 4σ／2.5σ 門檻為本站自訂，尚未回測，僅供參考。
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import run as R  # noqa: E402
import signals_v2 as V  # noqa: E402
from common import NY, RED, TPE, UNK, WHT, YEL  # noqa: E402
from hold import apply_three_day_hold  # noqa: E402

P8 = R.P("8")
N = P8["length"]
SRC = ["https://finance.yahoo.com/quote/X/history"]
ASOF = dt.date(2026, 12, 1)


def _vol(n, start="2015-01-09", freq="W-FRI", seed=0):
    """合成成交量（對數常態，全為正）。"""
    rng = np.random.default_rng(seed)
    return pd.Series(rng.lognormal(16, 0.3, n), index=pd.date_range(start, periods=n, freq=freq))


def _set_z(v, i, target, n=N):
    """改第 i 根，讓它在自己的 n 根視窗（含自己、母體標準差）裡的 Z 剛好是 target。
    其餘 n−1 根平均 μ、母體標準差 s：x = μ + t·s，t = Z·√(n ÷ (n − 1 − Z²))。"""
    prev = v.iloc[i - n + 1:i].to_numpy(dtype=float)
    out = v.copy()
    out.iloc[i] = prev.mean() + target * np.sqrt(n / (n - 1 - target ** 2)) * prev.std()
    return out


def _tw_daily(start="2014-10-31", end="2026-11-27", seed=3):
    idx = pd.bdate_range(start, end)
    rng = np.random.default_rng(seed)
    return pd.Series(rng.lognormal(18, 0.3, len(idx)), index=idx)


# ---------- 純計算 ----------

def test_hmv_series_matches_hand_computation():
    v = _vol(260)
    m, sd, z = V.hmv_series(v, N)
    last = v.iloc[-N:].to_numpy()
    assert np.isclose(m.iloc[-1], np.mean(last), rtol=1e-12)
    assert np.isclose(sd.iloc[-1], np.std(last, ddof=0), rtol=1e-9)
    assert not np.isclose(sd.iloc[-1], np.std(last, ddof=1), rtol=1e-9)  # 母體標準差，不是樣本
    assert np.isclose(z.iloc[-1], (last[-1] - np.mean(last)) / np.std(last), rtol=1e-9)
    assert z.iloc[:N - 1].isna().all() and z.iloc[N - 1:].notna().all()


def test_hmv_status_thresholds_from_rules():
    assert (P8["extra_high"], P8["high"]) == (4.0, 2.5)
    assert V.hmv_status(4.0, P8) == RED and V.hmv_status(3.99, P8) == YEL
    assert V.hmv_status(2.5, P8) == YEL and V.hmv_status(2.49, P8) == WHT
    assert V.hmv_status(float("nan"), P8) == WHT


# ---------- 週K 列 ----------

def test_weekly_row_199_bars_is_unknown_without_numbers():
    r = V.hmv_weekly_row(R.row, "QLD", _vol(N - 1), P8, SRC)
    assert r["status"] == UNK
    assert "extra" not in r
    assert r["value"].startswith(f"已完成週僅 {N - 1} 根")
    assert "σ" not in r["value"] and "Z" not in r["value"]
    assert not re.search(r"\d+\.\d+", r["value"])


def test_weekly_row_drops_zero_weeks():
    w = _vol(N)
    w.iloc[50] = 0.0  # 整週為 0 → 排除，只剩 199 根
    assert V.hmv_weekly_row(R.row, "QLD", w, P8, SRC)["status"] == UNK
    w = _vol(N + 1)
    w.iloc[50] = 0.0
    r = V.hmv_weekly_row(R.row, "QLD", w, P8, SRC)
    assert r["status"] != UNK and r["extra"]["weeks"] == N


@pytest.mark.parametrize("target, status, zone", [
    (4.5, RED, "Extra High"),
    (3.0, YEL, "High"),
    (1.5, WHT, "Elevated"),
    (0.2, WHT, "Normal"),
    (-1.0, WHT, "Low"),
])
def test_weekly_row_status_and_zone(target, status, zone):
    w = _set_z(_vol(260), 259, target)
    r = V.hmv_weekly_row(R.row, "TQQQ", w, P8, SRC)
    ex = r["extra"]
    assert abs(ex["z"] - target) < 1e-9
    assert r["status"] == status and ex["zone"] == zone
    assert f"Z = {target:+.2f}σ（{zone}）" in r["value"]
    assert r["value"].startswith(f"上週（{w.index[-1].strftime('%m/%d')} 當週）量 ")
    assert r["threshold"] == "週量 Z ≥ 4.0σ（Extra High）；接近：≥ 2.5σ（High）"
    assert r["data_date"] == f"週線截至 {w.index[-1].strftime('%Y-%m-%d')}（已完成週）"
    assert ex["obs_date"] == w.index[-1].strftime("%Y-%m-%d") and ex["weeks"] == 260
    assert (ex["obs_date"] in ex["red_dates"]) == (status == RED)
    assert "hold_kind" not in ex  # 週K 列照第 8 項的週線維持


def test_weekly_row_plain_note_is_unchanged():
    """COBB 三列不帶 00631L 的額外說明，註記維持原本格式。"""
    r = V.hmv_weekly_row(R.row, "SOXL", _vol(260), P8, SRC, pd.Series(dtype=float))
    assert r["note"] == "量為 Yahoo 拆股調整後股數（拆股前的量已按比例換算）。200 週視窗內無拆／合股。共 260 根已完成週。"


# ---------- 00631L 週K ----------

def test_00631l_note_lists_split_zero_days_and_unadjusted_history():
    dv = _tw_daily()
    zeros = ["2026-03-25", "2026-03-26", "2026-03-27", "2026-03-30", "2026-10-23"]
    for d in zeros + ["2016-01-04"]:  # 2016-01-04 在 200 週視窗外，不列
        dv.loc[pd.Timestamp(d)] = 0.0
    spl = pd.Series([22.0], index=pd.DatetimeIndex(["2026-03-25"]).tz_localize("Asia/Taipei"))
    tk, target = V.T_00631L
    r = V.hmv_weekly_row(R.row, target, dv.resample("W-FRI").sum(), P8, [R.yf_src(tk)], spl,
                         daily_volume=dv, unadjusted=V.UNADJ_00631L, note_head=V.NOTE_00631L)
    note = r["note"]
    assert r["target"] == "00631L（元大台灣50正2）"
    assert r["sources"] == ["https://finance.yahoo.com/quote/00631L.TW/history"]
    assert "200 週視窗內有拆／合股：{'2026-03-25': 22.0}" in note
    assert "200 週視窗內 Yahoo 有 5 個零量交易日：" + "、".join(zeros) in note
    assert "2016-01-04" not in note
    assert "Yahoo 2015-01-05 之前的列沒有做拆股調整" in note and "不影響目前的 Z" in note
    assert "https://www.threads.com/share/BAcf_w5ryc" in note and "cobbmemo_invest" in note
    assert "00631L" in note and "不是 COBB" not in note
    assert spl.index.tz is not None  # 不改呼叫端的 splits
    assert "hold_kind" not in r["extra"]


def test_split_and_zero_days_outside_window_not_flagged():
    dv = _tw_daily()
    dv.loc[pd.Timestamp("2016-01-04")] = 0.0
    spl = pd.Series([22.0], index=pd.DatetimeIndex(["2016-05-02"]))
    r = V.hmv_weekly_row(R.row, "X", dv.resample("W-FRI").sum(), P8, SRC, spl, daily_volume=dv)
    assert "200 週視窗內無拆／合股。" in r["note"]
    assert "200 週視窗內沒有零量交易日。" in r["note"]


@pytest.mark.parametrize("weeks, affected", [(209, True), (210, False)])
def test_unadjusted_note_says_whether_current_window_is_affected(weeks, affected):
    w = _vol(weeks, start="2014-10-31")  # 2014-10-31～2015-01-02 共 10 根在 2015-01-05 之前
    r = V.hmv_weekly_row(R.row, "X", w, P8, SRC, unadjusted=V.UNADJ_00631L)
    assert "Yahoo 2015-01-05 之前的列沒有做拆股調整（價約 20 而非約 0.9、量沒有 ×22）" in r["note"]
    assert ("⚠️目前 200 週視窗含到這段" in r["note"]) == affected
    if not affected:
        assert f"只影響約到 {w.index[208].strftime('%Y-%m-%d')} 當週為止的舊 Z" in r["note"]


# ---------- QLD 日K ----------

def _daily_with_spike(days_before_end=3, n=320):
    v = _vol(n, start="2025-01-02", freq="B", seed=1)
    v.iloc[5] = 0.0  # 零量日（在後面所有視窗之外）
    spike = n - 1 - days_before_end
    v = _set_z(v, spike, 6.0)
    v = _set_z(v, n - 1, 0.5)  # 最新一天回到正常
    return v, spike


def test_daily_row_extra_hold_kind_red_dates_and_obs_date():
    v, spike = _daily_with_spike()
    r = V.hmv_daily_row(R.row, "QLD（日K）", v, P8, [R.yf_src("QLD")])
    ex = r["extra"]
    spike_d = v.index[spike].strftime("%Y-%m-%d")
    assert ex["hold_kind"] == "daily"
    assert ex["obs_date"] == v.index[-1].strftime("%Y-%m-%d")
    assert spike_d in ex["red_dates"]
    assert abs(ex["z"] - 0.5) < 1e-9 and r["status"] == WHT and ex["zone"] == "Normal"
    assert ex["z_max20_date"] == spike_d and abs(ex["z_max20"] - 6.0) < 1e-9
    assert ex["days"] == len(v) - 1  # 零量日排除
    assert [d for d, _ in ex["last5"]] == [i.strftime("%Y-%m-%d") for i in v.index[-5:]]
    for k in ("zone", "sma200", "sd200"):
        assert k in ex
    assert r["target"] == "QLD（日K）" and r["sources"] == ["https://finance.yahoo.com/quote/QLD/history"]
    assert f"最新交易日（{v.index[-1].strftime('%m/%d')}）量 " in r["value"]
    assert f"近 20 個交易日最高 Z +6.00σ（{v.index[spike].strftime('%m/%d')}，Extra High）" in r["value"]
    assert "200 日均量" in r["value"]
    assert "自訂" in r["threshold"] and "尚未回測" in r["threshold"] and "僅供參考" in r["threshold"]
    assert "https://www.threads.com/share/BAcf_w5ryc" in r["note"] and "cobbmemo_invest" in r["note"]
    assert "僅供參考" in r["note"] and "尚未回測" in r["note"] and "不是 COBB" not in r["note"]


def test_daily_row_built_from_data_is_held_red_for_7_days():
    v, spike = _daily_with_spike(days_before_end=3)
    r = V.hmv_daily_row(R.row, "QLD（日K）", v, P8, SRC)
    assert r["status"] == WHT  # 最新一天本身沒觸發
    rows = [r]
    apply_three_day_hold(rows, v.index[-1].date())
    trig = v.index[spike].date()
    hold = rows[0]["extra"]["hold"]
    assert rows[0]["status"] == RED and hold["mode"] == "daily"
    assert hold["last_trigger"] == trig.isoformat()
    assert hold["valid_through"] == (trig + dt.timedelta(days=6)).isoformat()


def test_daily_row_under_200_days_is_unknown_and_never_held():
    v = _vol(N, start="2025-01-02", freq="B")
    v.iloc[3] = 0.0  # 零量日排除後只剩 199 天
    r = V.hmv_daily_row(R.row, "QLD（日K）", v, P8, SRC)
    assert r["status"] == UNK
    assert r["extra"] == {"hold_kind": "daily", "red_dates": [], "days": N - 1}
    assert "σ" not in r["value"] and not re.search(r"\d+\.\d+", r["value"])
    apply_three_day_hold([r], ASOF)  # 沒有 red_dates 就不會拿整項的歷史紅燈來補
    assert r["status"] == UNK


# ---------- hold.py ----------

def _row8(target, status, red, obs, hold_kind=None):
    extra = {"obs_date": obs, "red_dates": red}
    if hold_kind:
        extra["hold_kind"] = hold_kind
    return {"signal": "8", "target": target, "value": "Z = +1.00σ", "threshold": "Z ≥ 4.0σ", "status": status,
            "status_label": "未觸發", "data_date": obs, "note": "", "extra": extra}


@pytest.mark.parametrize("days_ago, held", [(5, True), (6, True), (7, False), (8, False)])
def test_hold_kind_daily_uses_7_calendar_days(days_ago, held):
    trig = ASOF - dt.timedelta(days=days_ago)
    rows = [_row8("QLD（日K）", WHT, [trig.isoformat()], (ASOF - dt.timedelta(days=1)).isoformat(), "daily")]
    apply_three_day_hold(rows, ASOF)
    r = rows[0]
    info = r["extra"]["last_trigger_info"]
    assert info["mode"] == "daily" and info["date"] == trig.isoformat() and info["within_hold"] is held
    if held:
        end = trig + dt.timedelta(days=6)
        assert r["status"] == RED
        assert r["extra"]["hold"]["mode"] == "daily" and r["extra"]["hold"]["held"] is True
        assert r["extra"]["hold"]["valid_through"] == end.isoformat()
        assert r["value"].startswith(f"最後觸發日：{trig.isoformat()}（7 天內有效，至 {end.isoformat()}）｜目前數值：")
    else:
        assert r["status"] == WHT and "hold" not in r["extra"]


def test_weekly_item8_row_without_hold_kind_keeps_weekly_behavior():
    rows = [_row8("SOXL", WHT, [(ASOF - dt.timedelta(days=1)).isoformat()], "2026-11-27")]
    apply_three_day_hold(rows, ASOF)
    assert rows[0]["status"] == WHT and "hold" not in rows[0]["extra"]
    assert rows[0]["extra"]["last_trigger_info"]["mode"] == "weekly"
    rows = [_row8("SOXL", RED, ["2026-11-27"], "2026-11-27")]
    apply_three_day_hold(rows, ASOF)
    assert rows[0]["status"] == RED and rows[0]["extra"]["hold"]["mode"] == "weekly"


# ---------- sig8_v2 接線（假的 yfinance，不碰網路）----------

def test_sig8_v2_row_order_sources_calendars_and_per_row_failure(monkeypatch):
    calls = []
    data = {tk: pd.DataFrame({"Close": 1.0, "Volume": _vol(1500, start="2009-01-02", freq="B", seed=i)})
            for i, tk in enumerate(("QLD", "TQQQ", "SOXL", "00631L.TW"))}

    def completed_daily(tk, tz, hm):
        calls.append((tk, tz, hm))
        if tk == "TQQQ":
            raise RuntimeError("boom")
        return data[tk]

    def weekly(d, tz):
        return d.resample("W-FRI").agg({"Close": "last", "Volume": "sum"}).dropna(subset=["Close"])

    class Ticker:
        def __init__(self, tk):
            self.splits = pd.Series(dtype=float)

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=Ticker))
    rows = V.sig8_v2(R.row, completed_daily, weekly, R.yf_src, R.P)
    assert [r["target"] for r in rows] == ["QLD", "TQQQ", "SOXL", "00631L（元大台灣50正2）", "QLD（日K）"]
    assert [r["sources"] for r in rows] == [[R.yf_src(t)] for t in ("QLD", "TQQQ", "SOXL", "00631L.TW", "QLD")]
    assert rows[1]["status"] == UNK and rows[1]["value"] is None and "boom" in rows[1]["note"]
    assert all(r["status"] != UNK and r["value"] for i, r in enumerate(rows) if i != 1)
    assert ("00631L.TW", TPE, (14, 30)) in calls and ("QLD", NY, (16, 15)) in calls
    assert rows[4]["extra"]["hold_kind"] == "daily"
    assert all("hold_kind" not in r.get("extra", {}) for r in rows[:4])


def test_rules_v31_item8_config():
    rules = json.loads((ROOT / "rules.json").read_text(encoding="utf-8"))
    s8 = rules["signals"]["8"]
    assert rules["version"] == "v3.1" and rules["changelog"][-1]["version"] == "v3.1"
    assert s8["targets"] == ["QLD", "TQQQ", "SOXL", "00631L", "QLD（日K）"]
    assert s8["params"] == {"length": 200, "extra_high": 4.0, "high": 2.5, "elevated": 1.0, "low": -0.5}
    assert s8["aggregation"] == "any"
    assert "https://www.threads.com/share/BAcf_w5ryc" in s8["origin"] and "cobbmemo_invest" in s8["origin"]
    assert "本站自訂" in s8["origin"] and "尚未回測" in s8["origin"] and "僅供參考" in s8["origin"]
    assert "不是 COBB" not in s8["origin"]
    assert rules["presentation"]["source_tags"]["8"] == "COBB＋自訂（QLD 日K 門檻）"
    assert rules["presentation"]["hold_labels"]["8"] == "亮燈維持：週K 到下一根週K；QLD 日K 7 天"


# ---------- 審查後補（σ＝0、失敗列不吃整項歷史、00631L 視窗邊界、台北週K）----------

def test_constant_volume_is_unknown_not_white():
    w = pd.Series(1e6, index=pd.date_range("2015-01-09", periods=N + 5, freq="W-FRI"))
    r = V.hmv_weekly_row(R.row, "X", w, P8, SRC, unk_extra=dict(red_dates=[]))
    assert r["status"] == UNK and "nan" not in (r["value"] or "").lower()
    d = pd.Series(1e6, index=pd.bdate_range("2020-01-01", periods=N + 5))
    r2 = V.hmv_daily_row(R.row, "QLD（日K）", d, P8, SRC)
    assert r2["status"] == UNK and r2["extra"]["hold_kind"] == "daily" and r2["extra"]["red_dates"] == []


def test_failed_new_rows_do_not_inherit_item8_history(monkeypatch):
    def completed_daily(tk, tz, hm):
        raise RuntimeError("down")

    class Ticker:
        def __init__(self, tk):
            self.splits = pd.Series(dtype=float)

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=Ticker))
    monkeypatch.setattr("hold._history_red_dates", lambda s: ["2026-11-30"])
    rows = V.sig8_v2(R.row, completed_daily, lambda d, tz: d, R.yf_src, R.P)
    apply_three_day_hold(rows, ASOF)
    by = {r["target"]: r for r in rows}
    for t in ("00631L（元大台灣50正2）", "QLD（日K）"):
        assert by[t]["status"] == UNK
        assert by[t]["extra"]["trigger_dates"] == []
    assert by["QLD（日K）"]["extra"]["last_trigger_info"]["mode"] == "daily"


def test_00631l_split_midweek_in_oldest_week_is_noted():
    w = _vol(N, start="2026-03-27", freq="W-FRI")       # 最舊那週的週五＝2026-03-27
    spl = pd.Series([22.0], index=pd.DatetimeIndex(["2026-03-25"]))  # 同一週的週三
    dv = pd.Series(1.0, index=pd.bdate_range("2026-03-21", w.index[-1]))
    r = V.hmv_weekly_row(R.row, "00631L（元大台灣50正2）", w, P8, SRC, spl, daily_volume=dv)
    assert "2026-03-25" in r["note"] and "⚠️200 週視窗內有拆" in r["note"]


def test_00631l_weekly_uses_taipei_today(monkeypatch):
    """weekly(d, TPE) 以台北今天判斷週五是否已完成（不是美東）。"""
    class FakeDT(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return dt.datetime(2026, 11, 28, 0, 30, tzinfo=TPE).astimezone(tz)  # 台北週六 00:30＝美東週五 11:30
    monkeypatch.setattr(R.dt, "datetime", FakeDT)
    idx = pd.bdate_range("2026-11-16", "2026-11-27")
    d = pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.0, "Volume": 1.0}, index=idx)
    assert R.weekly(d, TPE).index[-1] == pd.Timestamp("2026-11-27")
    assert R.weekly(d, NY).index[-1] == pd.Timestamp("2026-11-20")
