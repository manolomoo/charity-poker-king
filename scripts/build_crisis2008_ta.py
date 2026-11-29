#!/usr/bin/env python3
"""2008 技術分析離場訊號頁（trend/crisis2008-ta/）的資料產生器。一次性，不在排程裡跑。

從既有 trend/crisis2008/market.json 讀入真實日收盤（不重抓、不補值），
計算 50／200 日均線與各項離場訊號，寫出 trend/crisis2008-ta/data.js、signals.json。

定義（全部用收盤價）：
- 週期高點：2006-01-01～2008-06-30 的最高收盤；低點：高點之後到 2009-12-31 的最低收盤。
- 均線：含當日在內、最近 N 個收盤的簡單移動平均（pandas rolling）。
- 首次跌破 200 日均線：高點之後（不含高點當日）第一個收盤 < 200 日均線。
- 連續兩日過濾：高點後第一次「當日與前一日收盤都在 200 日均線下」的第二天。
- 3% 過濾：高點後第一個收盤 < 200 日均線 × 0.97（Edwards & Magee 式穿透）。
- 死亡交叉：50 日均線由上往下穿越 200 日均線的第一天（當日 sma50 < sma200，前一日 sma50 >= sma200）。
- 前低：±15 個交易日窗口的擺動低點；跌破＝該低點出現之後，第一個收盤低於該低點。
- 頭肩頂／雙重頂頸線：由上述擺動高低點客觀標出，但型態辨識本身有主觀成分。
- 拉回：訊號日之後、低點之前，收盤曾回到被跌破的水準（均線訊號看是否站回當日的 200 日均線；前低／頸線看是否站回該價位）。
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MARKET = ROOT / "trend" / "crisis2008" / "market.json"
OUT = ROOT / "trend" / "crisis2008-ta"

SWING = 15  # trading days each side for swing high/low


def pct(a: float, b: float) -> float:
    return (a / b - 1.0) * 100.0


def r2(x: float) -> float:
    return round(float(x) + 1e-12, 2)


def load_market(path: Path | None = None) -> dict:
    return json.loads((path or MARKET).read_text(encoding="utf-8"))


def to_frame(dates, closes) -> pd.DataFrame:
    df = pd.DataFrame({"date": pd.to_datetime(dates), "close": closes})
    df = df.sort_values("date").set_index("date")
    df["sma50"] = df["close"].rolling(50, min_periods=50).mean()
    df["sma200"] = df["close"].rolling(200, min_periods=200).mean()
    return df


def frames(market: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    us, tw = market["us"], market["tw"]
    return to_frame(us["dates"], us["spx"]), to_frame(tw["dates"], tw["close"])


def cycle_peak_bottom(df: pd.DataFrame) -> tuple[pd.Timestamp, float, pd.Timestamp, float]:
    peak_dt = df.loc["2006-01-01":"2008-06-30", "close"].idxmax()
    peak = float(df.loc[peak_dt, "close"])
    after = df.loc[peak_dt:"2009-12-31"]
    bot_dt = after["close"].idxmin()
    bot = float(df.loc[bot_dt, "close"])
    return peak_dt, peak, bot_dt, bot


def swing_extrema(df: pd.DataFrame, start, end, kind: str) -> list[tuple[pd.Timestamp, float]]:
    w = df.loc[start:end, ["close"]].copy()
    win = SWING * 2 + 1
    if kind == "low":
        roll = w["close"].rolling(win, center=True, min_periods=SWING + 1).min()
    else:
        roll = w["close"].rolling(win, center=True, min_periods=SWING + 1).max()
    hits = w[w["close"] == roll]
    return [(t, float(r["close"])) for t, r in hits.iterrows()]


def first_close_below(df: pd.DataFrame, after, level, until=None) -> pd.Timestamp | None:
    post = df.loc[df.index > pd.Timestamp(after)]
    if until is not None:
        post = post.loc[:pd.Timestamp(until)]
    if isinstance(level, pd.Series):
        hit = post[post["close"] < level.reindex(post.index)]
    else:
        hit = post[post["close"] < float(level)]
    return None if hit.empty else hit.index[0]


def reclaim_of(df: pd.DataFrame, after, until, level, live_sma=False) -> dict | None:
    later = df.loc[(df.index > pd.Timestamp(after)) & (df.index <= pd.Timestamp(until))]
    if later.empty:
        return None
    if live_sma:
        mask = later["close"] >= later["sma200"]
    elif isinstance(level, pd.Series):
        mask = later["close"] >= level.reindex(later.index)
    else:
        mask = later["close"] >= float(level)
    rec = later[mask]
    if rec.empty:
        return None
    imax = rec["close"].idxmax()
    return {
        "firstDate": rec.index[0].strftime("%Y-%m-%d"),
        "firstClose": r2(rec.iloc[0]["close"]),
        "maxDate": imax.strftime("%Y-%m-%d"),
        "maxClose": r2(rec.loc[imax, "close"]),
        "lastDate": rec.index[-1].strftime("%Y-%m-%d"),
        "lastClose": r2(rec.iloc[-1]["close"]),
    }


def signal(
    df: pd.DataFrame,
    *,
    sid: str,
    label: str,
    date,
    peak: float,
    bot: float,
    bot_dt,
    level=None,
    level_name: str = "",
    live_sma: bool = False,
    chart: bool = True,
    note: str = "",
) -> dict:
    t = pd.Timestamp(date)
    c = float(df.loc[t, "close"])
    sma50 = float(df.loc[t, "sma50"]) if pd.notna(df.loc[t, "sma50"]) else None
    sma200 = float(df.loc[t, "sma200"]) if pd.notna(df.loc[t, "sma200"]) else None
    if level is None and live_sma:
        lvl = sma200
    else:
        lvl = None if level is None else float(level)
    rec = reclaim_of(df, t, bot_dt, sma200 if live_sma else (lvl if lvl is not None else c), live_sma=live_sma)
    # also whether close itself was reclaimed
    rec_close = reclaim_of(df, t, bot_dt, c, live_sma=False)
    out = {
        "id": sid,
        "label": label,
        "date": t.strftime("%Y-%m-%d"),
        "close": r2(c),
        "sma50": r2(sma50) if sma50 is not None else None,
        "sma200": r2(sma200) if sma200 is not None else None,
        "level": r2(lvl) if lvl is not None else None,
        "levelName": level_name,
        "vsPeak": r2(pct(c, peak)),
        "thenToBottom": r2(pct(bot, c)),
        "vsLevel": r2(pct(c, lvl)) if lvl else None,
        "whipsaw": rec is not None,
        "reclaim": rec,
        "reclaimClose": rec_close,
        "chart": chart,
        "note": note,
    }
    return out


def ma_crosses(df: pd.DataFrame, start, end) -> tuple[list, list]:
    c = df.loc[start:end].copy()
    c["dead"] = c["sma50"] < c["sma200"]
    prev = c["dead"].shift(1)
    death = c.index[(c["dead"]) & (prev == False)].tolist()  # noqa: E712
    gold = c.index[(~c["dead"]) & (prev == True)].tolist()  # noqa: E712
    return death, gold


def close_vs_sma200_crosses(df: pd.DataFrame, start, end) -> tuple[list, list]:
    x = df.loc[start:end].copy()
    x["below"] = x["close"] < x["sma200"]
    prev = x["below"].shift(1)
    down = x.index[(x["below"]) & (prev == False)].tolist()  # noqa: E712
    up = x.index[(~x["below"]) & (prev == True)].tolist()  # noqa: E712
    return down, up


def first_sma200_downturn(df: pd.DataFrame, after) -> pd.Timestamp | None:
    s = df.loc[after:].copy()
    down = s["sma200"] < s["sma200"].shift(1)
    hit = s[down == True]  # noqa: E712
    return None if hit.empty else hit.index[0]


def build_spx(df: pd.DataFrame) -> dict:
    peak_dt, peak, bot_dt, bot = cycle_peak_bottom(df)
    assert peak_dt.strftime("%Y-%m-%d") == "2007-10-09" and r2(peak) == 1565.15
    assert bot_dt.strftime("%Y-%m-%d") == "2009-03-09" and r2(bot) == 676.53

    post = df.loc[peak_dt:].iloc[1:]
    first = post.index[post["close"] < post["sma200"]][0]
    two = df.loc[peak_dt:].copy()
    two_day = two.index[(two["close"] < two["sma200"]) & (two["close"].shift(1) < two["sma200"].shift(1))][0]
    # the mask on the same row using shift(1) of close vs sma200 of previous day:
    two["below"] = two["close"] < two["sma200"]
    two_day = two.index[two["below"] & two["below"].shift(1)][0]
    three = post.index[post["close"] < post["sma200"] * 0.97][0]
    turn = first_sma200_downturn(df, peak_dt)
    deaths, golds = ma_crosses(df, "2006-12-01", "2009-12-31")
    death = deaths[0]
    gold_after = [t for t in golds if t > death]
    downs, ups = close_vs_sma200_crosses(df, "2007-01-01", bot_dt)

    lows = swing_extrema(df, "2007-01-01", bot_dt + pd.Timedelta(days=40), "low")
    highs = swing_extrema(df, "2007-01-01", bot_dt, "high")
    low_map = {t.strftime("%Y-%m-%d"): v for t, v in lows}
    high_map = {t.strftime("%Y-%m-%d"): v for t, v in highs}
    assert abs(low_map["2007-08-15"] - 1406.70) < 1e-9
    assert abs(low_map["2008-03-10"] - 1273.37) < 1e-9
    assert abs(high_map["2007-07-19"] - 1553.08) < 1e-9
    assert abs(high_map["2007-12-10"] - 1515.96) < 1e-9

    aug_low, mar_low = 1406.70, 1273.37
    brk_aug = first_close_below(df, "2007-12-10", aug_low)  # after right shoulder
    brk_mar = first_close_below(df, "2008-03-10", mar_low)

    pre_peak_downs = [t.strftime("%Y-%m-%d") for t in downs if t < peak_dt]
    post_peak_ups = [t.strftime("%Y-%m-%d") for t in ups if t > first]
    post_peak_downs = [t.strftime("%Y-%m-%d") for t in downs if t >= first]

    signals = [
        signal(df, sid="peak", label="週期高點", date=peak_dt, peak=peak, bot=bot, bot_dt=bot_dt,
               chart=True, note="2006 至 2008 年上半年最高收盤。"),
        signal(df, sid="sma200_first", label="首次收盤跌破 200 日均線", date=first, peak=peak, bot=bot, bot_dt=bot_dt,
               live_sma=True, level_name="200 日均線", chart=True,
               note="高點後第一個收盤低於 200 日均線。之後 12/05、12/12、12/24–26 曾站回均線。"),
        signal(df, sid="sma200_2day", label="連續兩日收在 200 日均線下", date=two_day, peak=peak, bot=bot, bot_dt=bot_dt,
               live_sma=True, level_name="200 日均線", chart=False,
               note="過濾用：連續兩天收盤都在均線下的第二天。與首次跌破只差一天，同樣有拉回。"),
        signal(df, sid="sma200_3pct", label="收盤低於 200 日均線 3%", date=three, peak=peak, bot=bot, bot_dt=bot_dt,
               live_sma=True, level_name="200 日均線 × 0.97", chart=True,
               note="Edwards & Magee 式 3% 穿透過濾。這一天 200 日均線也由升轉降"
                    + (f"（{turn.strftime('%Y/%m/%d')}）" if turn is not None and turn == three else "")
                    + "。之後仍站回均線，12/10 反彈到 1,515.96。"),
        signal(df, sid="death_cross", label="死亡交叉（50 日下穿 200 日）", date=death, peak=peak, bot=bot, bot_dt=bot_dt,
               live_sma=True, level_name="200 日均線", chart=True,
               note="低點前沒有黃金交叉（下一次在 2009/6/23），但 12/24–26 收盤曾回到 200 日均線之上。"),
        signal(df, sid="prior_low_aug", label="跌破 2007/8/15 前低／頭肩頂頸線", date=brk_aug, peak=peak, bot=bot, bot_dt=bot_dt,
               level=aug_low, level_name="前低 1,406.70", chart=True,
               note="8/15 擺動低點 1,406.70，與 11/26 低點 1,407.22 幾乎同高，作為淺頭肩頂（左肩 7/19 收 1,553.08、頭 10/09、右肩 12/10 收 1,515.96）的頸線。型態判斷有主觀成分；頭只比左肩高 0.77%，也可看成雙重頂。5/19 反彈到 1,426.63，越過頸線。"),
        signal(df, sid="prior_low_mar", label="跌破 2008/3/10 前低", date=brk_mar, peak=peak, bot=bot, bot_dt=bot_dt,
               level=mar_low, level_name="前低 1,273.37", chart=True,
               note="3/10 擺動低點 1,273.37（2008 年初低點之一；1/22 低點是 1,310.50）。8/11 反彈到 1,305.32，曾回到此前低之上。"),
        signal(df, sid="bottom", label="週期低點", date=bot_dt, peak=peak, bot=bot, bot_dt=bot_dt,
               chart=True, note="高點之後到 2009 年底的最低收盤。"),
    ]

    return {
        "id": "spx",
        "name": "標普 500",
        "short": "標普",
        "peakDate": peak_dt.strftime("%Y-%m-%d"),
        "peak": r2(peak),
        "bottomDate": bot_dt.strftime("%Y-%m-%d"),
        "bottom": r2(bot),
        "peakToBottom": r2(pct(bot, peak)),
        "signals": signals,
        "swingLows": [{"date": t.strftime("%Y-%m-%d"), "close": r2(v)} for t, v in lows],
        "swingHighs": [{"date": t.strftime("%Y-%m-%d"), "close": r2(v)} for t, v in highs],
        "prePeakSma200Breaks": pre_peak_downs,
        "sma200CrossBelow": post_peak_downs,
        "sma200CrossAbove": post_peak_ups,
        "deathCrosses": [t.strftime("%Y-%m-%d") for t in deaths],
        "goldenCrosses": [t.strftime("%Y-%m-%d") for t in golds],
        "sma200TurnDown": turn.strftime("%Y-%m-%d") if turn is not None else None,
        "lastCloseAboveSma200": "2007-12-26",
        "pattern": {
            "name": "淺頭肩頂或雙重頂（主觀）",
            "leftShoulder": {"date": "2007-07-19", "close": 1553.08},
            "head": {"date": "2007-10-09", "close": 1565.15},
            "rightShoulder": {"date": "2007-12-10", "close": 1515.96},
            "leftTrough": {"date": "2007-08-15", "close": 1406.70},
            "rightTrough": {"date": "2007-11-26", "close": 1407.22},
            "neckline": 1406.70,
            "breakDate": brk_aug.strftime("%Y-%m-%d"),
            "note": "型態辨識有主觀成分。頭只比左肩高 0.77%。頸線幾乎水平。量度目標約 1,248（頭到頸線垂直距離從頸線往下量），不是保證。",
        },
    }


def build_twii(df: pd.DataFrame) -> dict:
    peak_dt, peak, bot_dt, bot = cycle_peak_bottom(df)
    assert peak_dt.strftime("%Y-%m-%d") == "2007-10-29" and r2(peak) == 9809.88, (peak_dt, peak)
    assert bot_dt.strftime("%Y-%m-%d") == "2008-11-20" and r2(bot) == 4089.93

    post = df.loc[peak_dt:].iloc[1:]
    first = post.index[post["close"] < post["sma200"]][0]
    two = df.loc[peak_dt:].copy()
    two["below"] = two["close"] < two["sma200"]
    two_day = two.index[two["below"] & two["below"].shift(1)][0]
    three = post.index[post["close"] < post["sma200"] * 0.97][0]
    turn = first_sma200_downturn(df, peak_dt)
    deaths, golds = ma_crosses(df, "2006-12-01", "2009-12-31")
    death1, death2 = deaths[0], deaths[1]
    downs, ups = close_vs_sma200_crosses(df, "2007-01-01", bot_dt)

    lows = swing_extrema(df, "2007-01-01", bot_dt + pd.Timedelta(days=40), "low")
    highs = swing_extrema(df, "2007-01-01", bot_dt, "high")
    low_map = {t.strftime("%Y-%m-%d"): v for t, v in lows}
    high_map = {t.strftime("%Y-%m-%d"): v for t, v in highs}
    assert abs(low_map["2007-08-17"] - 8090.29) < 1e-9
    assert abs(low_map["2008-01-23"] - 7408.40) < 1e-9
    assert abs(high_map["2007-07-24"] - 9744.06) < 1e-9
    assert abs(high_map["2008-05-19"] - 9295.20) < 1e-9

    aug_low, jan_low = 8090.29, 7408.40
    brk_aug = first_close_below(df, peak_dt, aug_low)
    brk_jan = first_close_below(df, "2008-01-23", jan_low)

    pre_peak_downs = [t.strftime("%Y-%m-%d") for t in downs if t < peak_dt]
    post_peak_ups = [t.strftime("%Y-%m-%d") for t in ups if t > first]
    post_peak_downs = [t.strftime("%Y-%m-%d") for t in downs if t >= first]

    signals = [
        signal(df, sid="peak", label="週期高點", date=peak_dt, peak=peak, bot=bot, bot_dt=bot_dt,
               chart=True, note="高點是 10/29 收 9,809.88，不是 10/30（當日收 9,757.93）。"),
        signal(df, sid="sma200_first", label="首次收盤跌破 200 日均線", date=first, peak=peak, bot=bot, bot_dt=bot_dt,
               live_sma=True, level_name="200 日均線", chart=True,
               note="高點後第一個收盤低於 200 日均線。之後多次站回，2008/5/19 反彈到 9,295.20；最後一次站上均線是 6/06（收 8,745.35）。"),
        signal(df, sid="sma200_2day", label="連續兩日收在 200 日均線下", date=two_day, peak=peak, bot=bot, bot_dt=bot_dt,
               live_sma=True, level_name="200 日均線", chart=False,
               note="過濾用：連續兩天收盤都在均線下的第二天。同樣有拉回。"),
        signal(df, sid="sma200_3pct", label="收盤低於 200 日均線 3%", date=three, peak=peak, bot=bot, bot_dt=bot_dt,
               live_sma=True, level_name="200 日均線 × 0.97", chart=True,
               note="Edwards & Magee 式 3% 穿透過濾。之後仍大幅拉回。200 日均線轉降較晚，在 2008/1/22。"),
        signal(df, sid="prior_low_aug", label="跌破 2007/8/17 前低／雙重頂頸線", date=brk_aug, peak=peak, bot=bot, bot_dt=bot_dt,
               level=aug_low, level_name="前低 8,090.29", chart=True,
               note="7/24 收 9,744.06 與 10/29 高點只差 0.67%，看成雙重頂較自然；頸線用 8/17 擺動低點 8,090.29。年底右肩不清楚。5/19 反彈到 9,295.20，大幅越過頸線。"),
        signal(df, sid="death_cross", label="第一次死亡交叉", date=death1, peak=peak, bot=bot, bot_dt=bot_dt,
               live_sma=True, level_name="200 日均線", chart=True,
               note="之後 2008/5/14 出現黃金交叉（收 9,018.42），屬於明確拉回。"),
        signal(df, sid="death_cross_2", label="第二次死亡交叉", date=death2, peak=peak, bot=bot, bot_dt=bot_dt,
               live_sma=True, level_name="200 日均線", chart=True,
               note="低點前沒有再站回 200 日均線，也沒有黃金交叉（下一次在 2009/5/07）。"),
        signal(df, sid="prior_low_jan", label="跌破 2008/1/23 前低", date=brk_jan, peak=peak, bot=bot, bot_dt=bot_dt,
               level=jan_low, level_name="前低 7,408.40", chart=True,
               note="7/01 收 7,407.98，只比前低低 0.42 點，非常薄；次日 7/02 收 7,353.86 比較明確。若把 5/19（9,295.20）當成大型頭肩頂右肩、頸線畫在此低點，跌破日就是這一天。低點前沒有回到 7,408.40（之後反彈高點 8/14 收 7,326.07）。型態判斷有主觀成分。"),
        signal(df, sid="bottom", label="週期低點", date=bot_dt, peak=peak, bot=bot, bot_dt=bot_dt,
               chart=True, note="加權低點在 2008/11/20，比標普 2009/3/09 的低點早。2009/3/09 加權收 4,628.24。"),
    ]

    return {
        "id": "twii",
        "name": "台股加權",
        "short": "加權",
        "peakDate": peak_dt.strftime("%Y-%m-%d"),
        "peak": r2(peak),
        "bottomDate": bot_dt.strftime("%Y-%m-%d"),
        "bottom": r2(bot),
        "peakToBottom": r2(pct(bot, peak)),
        "signals": signals,
        "swingLows": [{"date": t.strftime("%Y-%m-%d"), "close": r2(v)} for t, v in lows],
        "swingHighs": [{"date": t.strftime("%Y-%m-%d"), "close": r2(v)} for t, v in highs],
        "prePeakSma200Breaks": pre_peak_downs,
        "sma200CrossBelow": post_peak_downs,
        "sma200CrossAbove": post_peak_ups,
        "deathCrosses": [t.strftime("%Y-%m-%d") for t in deaths],
        "goldenCrosses": [t.strftime("%Y-%m-%d") for t in golds],
        "sma200TurnDown": turn.strftime("%Y-%m-%d") if turn is not None else None,
        "lastCloseAboveSma200": "2008-06-06",
        "pattern": {
            "name": "雙重頂；大型頭肩頂為備選（主觀）",
            "leftShoulder": {"date": "2007-07-24", "close": 9744.06},
            "head": {"date": "2007-10-29", "close": 9809.88},
            "rightShoulder": {"date": "2008-05-19", "close": 9295.20},
            "leftTrough": {"date": "2007-08-17", "close": 8090.29},
            "rightTrough": {"date": "2008-01-23", "close": 7408.40},
            "necklineEarly": 8090.29,
            "necklineLate": 7408.40,
            "breakDateEarly": brk_aug.strftime("%Y-%m-%d"),
            "breakDateLate": brk_jan.strftime("%Y-%m-%d"),
            "note": "7 月與 10 月高點接近，雙重頂頸線 8,090.29 在 12/17 跌破，其後大幅拉回。大型頭肩頂把 5/19 當右肩、頸線畫在 1/23 低點 7,408.40，7/01 跌破且低點前沒回到頸線。型態辨識有主觀成分。",
        },
    }


def series_payload(df: pd.DataFrame, start="2006-01-01", end="2010-06-30") -> dict:
    w = df.loc[start:end]
    dates, close, s50, s200 = [], [], [], []
    for t, r in w.iterrows():
        dates.append(t.strftime("%Y-%m-%d"))
        close.append(r2(r["close"]))
        s50.append(None if pd.isna(r["sma50"]) else r2(r["sma50"]))
        s200.append(None if pd.isna(r["sma200"]) else r2(r["sma200"]))
    return {"dates": dates, "close": close, "sma50": s50, "sma200": s200}


def build(market: dict | None = None) -> dict:
    market = market or load_market()
    spx_df, tw_df = frames(market)
    spx = build_spx(spx_df)
    twii = build_twii(tw_df)
    spx["series"] = series_payload(spx_df)
    twii["series"] = series_payload(tw_df)
    return {
        "sources": {
            "us": market.get("sources", {}).get("us", "Yahoo Finance（yfinance）^GSPC 日收盤（未調整）"),
            "tw": market.get("sources", {}).get("tw", "臺灣證券交易所 FMTQIK 發行量加權股價指數日收盤"),
            "method": "均線是含當日的 50／200 日收盤簡單移動平均。訊號全部用收盤，不用盤中高低。",
        },
        "builtAt": market.get("builtAt", ""),
        "spx": spx,
        "twii": twii,
    }


def signals_table(payload: dict) -> pd.DataFrame:
    rows = []
    for key, name in (("spx", "標普 500"), ("twii", "台股加權")):
        block = payload[key]
        for s in block["signals"]:
            rec = s.get("reclaim") or {}
            rows.append({
                "index": name,
                "id": s["id"],
                "label": s["label"],
                "date": s["date"],
                "close": s["close"],
                "level": s["level"],
                "levelName": s["levelName"],
                "sma50": s["sma50"],
                "sma200": s["sma200"],
                "vsPeak_pct": s["vsPeak"],
                "thenToBottom_pct": s["thenToBottom"],
                "whipsaw": s["whipsaw"],
                "reclaimFirstDate": rec.get("firstDate", ""),
                "reclaimFirstClose": rec.get("firstClose", ""),
                "reclaimMaxDate": rec.get("maxDate", ""),
                "reclaimMaxClose": rec.get("maxClose", ""),
                "reclaimLastDate": rec.get("lastDate", ""),
                "note": s["note"],
            })
    return pd.DataFrame(rows)


def write_outputs(payload: dict, out_dir: Path | None = None) -> None:
    out = out_dir or OUT
    out.mkdir(parents=True, exist_ok=True)
    slim = json.loads(json.dumps(payload))
    for k in ("spx", "twii"):
        slim[k] = dict(slim[k])
        slim[k].pop("series", None)
    (out / "signals.json").write_text(json.dumps(slim, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    js = "window.CRISIS2008_TA=" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n"
    (out / "data.js").write_text(js, encoding="utf-8")


def main() -> None:
    payload = build()
    write_outputs(payload)
    print("wrote", OUT / "data.js", OUT / "signals.json")
    print("SPX peak/bottom", payload["spx"]["peakDate"], payload["spx"]["peak"], payload["spx"]["bottomDate"], payload["spx"]["bottom"])
    print("TW  peak/bottom", payload["twii"]["peakDate"], payload["twii"]["peak"], payload["twii"]["bottomDate"], payload["twii"]["bottom"])
    for key in ("spx", "twii"):
        print("---", payload[key]["name"])
        for s in payload[key]["signals"]:
            print(f"  {s['date']} {s['label']} close={s['close']} vsPeak={s['vsPeak']} then={s['thenToBottom']} whipsaw={s['whipsaw']}")


if __name__ == "__main__":
    main()
