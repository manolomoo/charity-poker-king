"""指數版 MM 四階段。只讀已收盤日線，不採用其他市場或 ETF 代理量。"""
from __future__ import annotations

import json
import math

import pandas as pd


RS_NOTE = "第 8 條個股相對強度（RS）排名不適用於指數，不計分。"
STAGES = {
    "IV": "Ⅳ 下行衰退",
    "II": "Ⅱ 上升加速",
    "III": "Ⅲ 高檔轉弱",
    "I": "Ⅰ 打底",
    "transition": "過渡中",
    "insufficient": "資料不足",
}
RULES = [
    ("收盤在兩條長均線上", "C > M150 且 C > M200"),
    ("150 日線在 200 日線上", "M150 > M200"),
    ("200 日線近一個月上升", "g > 0%"),
    ("50 日線在兩條長均線上", "M50 > M150 且 M50 > M200"),
    ("收盤在 50 日線上", "C > M50"),
    ("距 52 週收盤低點", "C ÷ L − 1 ≥ 30%"),
    ("距 52 週收盤高點", "C ÷ H − 1 ≥ −25%"),
]


def _round(x):
    return round(x, 2) if x is not None else None


def _pct(a, b):
    return (a / b - 1) * 100 if a is not None and b is not None else None


def _gt(a, b):
    return a > b if a is not None and b is not None else None


def _all(values):
    """已知有一項未過即可排除，只有其餘都過時，缺項才會影響結論。"""
    if False in values:
        return False
    return None if None in values else True


def _mean(prices, n, end):
    # end 為不含在視窗內的右界，歷史不足時不可讓負索引繞回尾端。
    return math.fsum(prices[end-n:end]) / n if end >= n else None


def _segment(prices, end):
    if end < 20:
        return None
    window = prices[end-20:end]
    high, low = max(window), min(window)
    return {"high_close": high, "low_close": low, "amplitude_pct": _pct(high, low)}


def _snapshot(prices, end):
    """今日與前段每一天共用同一個模板及高低點算法，判斷前不四捨五入。"""
    c = prices[end-1] if end > 0 else None
    m50, m150, m200 = (_mean(prices, n, end) for n in (50, 150, 200))
    g = _pct(m200, _mean(prices, 200, end-20))
    year = prices[end-252:end] if end >= 252 else []
    high, low = max(year, default=None), min(year, default=None)
    checks = [
        _all([_gt(c, m150), _gt(c, m200)]),
        _gt(m150, m200),
        _gt(g, 0),
        _all([_gt(m50, m150), _gt(m50, m200)]),
        _gt(c, m50),
        c / low >= 1.30 if low is not None else None,
        c / high >= 0.75 if high is not None else None,
    ]
    recent, prior = _segment(prices, end), _segment(prices, end-20)
    higher = None
    if prior:
        higher = (recent["high_close"] > prior["high_close"]
                  and recent["low_close"] > prior["low_close"])
    return {
        "close": c, "ma50": m50, "ma150": m150, "ma200": m200, "g": g,
        "high": high, "low": low, "checks": checks, "recent": recent, "prior": prior,
        "higher": higher, "stage_ii": _all([*checks, higher]),
    }


def _classify(prices, dates, today, prev_g):
    end = len(prices)
    c, g = today["close"], today["g"]
    recent, prior = today["recent"], today["prior"]
    # 只比較各日自己的均線。等於均線的交易日不計入任一側。
    sides = [prices[i-1] - _mean(prices, 200, i) for i in range(max(200, end-19), end+1)]
    above, below = sum(x > 0 for x in sides), sum(x < 0 for x in sides)
    unknown = 20 - len(sides)
    majority = below > 10
    if below <= 10 < below + unknown:
        majority = None
    both = above > 0 and below > 0
    missing_sides = int(above == 0) + int(below == 0)
    if not both and unknown >= missing_sides:
        both = None

    prior_ii = {i: _snapshot(prices, i)["stage_ii"] for i in range(end-39, end-19)}
    ii_dates = [dates[i-1] for i, ok in prior_ii.items() if ok]
    had_ii = bool(ii_dates)
    if not had_ii and None in prior_ii.values():
        had_ii = None
    conditions = {
        "IV": {
            "收盤低於 200 日線": _gt(today["ma200"], c),
            "近段超過 10 日收在 200 日線下": majority,
            "200 日線下彎": _gt(0, g),
            "50 日線低於 200 日線": _gt(today["ma200"], today["ma50"]),
            "近段低點破前段低點": prior and recent["low_close"] < prior["low_close"],
        },
        "II": {
            **{rule[0]: ok for rule, ok in zip(RULES, today["checks"])},
            "近段高低點都墊高": today["higher"],
        },
        "III": {
            "前段曾符合Ⅱ": had_ii,
            "近段振幅擴大": prior and recent["amplitude_pct"] > prior["amplitude_pct"],
            "收盤低於 50 日線": _gt(today["ma50"], c),
            "200 日線斜率低於前月": _gt(prev_g, g),
        },
        "I": {
            "近段曾收在 200 日線兩側": both,
            "近段低點未破前低": prior and recent["low_close"] >= prior["low_close"],
            "近段高點未創新高": prior and recent["high_close"] <= prior["high_close"],
            "200 日線斜率絕對值未擴大": abs(g) <= abs(prev_g) if prev_g is not None else None,
        },
    }
    checks = {code: _all(row.values()) for code, row in conditions.items()}
    missing = []
    for code, passed in checks.items():  # Ⅳ → Ⅱ → Ⅲ → Ⅰ
        if passed is None:
            missing = [label for label, ok in conditions[code].items() if ok is None]
            code = "insufficient"
            note = "缺少判定所需的歷史資料：" + "、".join(missing) + "。"
            break
        if passed:
            note = "、".join(conditions[code]) + "。" if code != "II" else "模板七項全過，近段高低點都墊高。"
            break
    else:
        code = "transition"
        note = "四個階段均未滿足全部條件。"
        if not unknown:
            note = f"近 20 日有 {below} 日收在 200 日線下，" + note

    def rounded(segment):
        return {k: _round(v) for k, v in segment.items()} if segment else None

    return {
        "stage_code": code, "stage": STAGES[code], "stage_note": note,
        "stage_checks": checks, "missing": missing,
        "segments": {
            "recent20": rounded(recent), "prior20": rounded(prior),
            "days_above_ma200": above if not unknown else None,
            "days_below_ma200": below if not unknown else None,
            "prior_stage_ii_dates": ii_dates, "prior_had_stage_ii": had_ii,
        },
    }


def _volume(daily, source):
    result = {"source": source or "來源不明", "available": False, "U": None, "D": None}
    if not source or "volume" not in daily:
        return "缺量", {**result, "note": "缺少可比較的量能資料。"}
    vols = pd.to_numeric(daily["volume"].tail(40), errors="coerce").tolist()
    if not vols or pd.isna(vols[-1]) or not math.isfinite(vols[-1]) or vols[-1] <= 0:
        return "缺量", {**result, "note": "當日缺量。"}
    if len(vols) < 40 or any(pd.isna(v) or not math.isfinite(v) or v <= 0 for v in vols):
        return "缺量", {**result, "note": "近 40 日量能資料不完整。"}
    closes = daily["close"].tail(40).tolist()
    up = down = 0
    for i in range(20, 40):
        if vols[i] > sum(vols[i-20:i]) / 20:
            up += closes[i] > closes[i-1]
            down += closes[i] < closes[i-1]
    bias = "偏承接" if up > down else "偏賣壓" if down > up else "中性"
    return bias, {**result, "available": True, "U": up, "D": down}


def _compute(daily, source):
    # 前段第一天距今 39 日，需再涵蓋該日的 252 個交易日。
    daily = daily.tail(291)
    prices = [float(v) for v in daily["close"]]
    dates = [str(d)[:10] for d in daily["date"]]
    if not all(math.isfinite(c) and c > 0 for c in prices):
        raise ValueError("收盤價無效")
    n = len(prices)
    today = _snapshot(prices, n)
    c, m50, m150, m200 = (today[k] for k in ("close", "ma50", "ma150", "ma200"))
    g = today["g"]
    prev_g = _pct(_mean(prices, 200, n-20), _mean(prices, 200, n-40))
    high, low = today["high"], today["low"]
    actuals = [
        {"C": c, "M150": m150, "M200": m200}, {"M150": m150, "M200": m200},
        {"g_pct": g}, {"M50": m50, "M150": m150, "M200": m200}, {"C": c, "M50": m50},
        {"C": c, "L": low, "pct": _pct(c, low)}, {"C": c, "H": high, "pct": _pct(c, high)},
    ]
    statuses = {True: "通過", False: "未過", None: "缺資料"}
    checks = [
        {"number": i, "text": text, "threshold": threshold, "status": statuses[ok],
         "actual": {k: _round(v) for k, v in values.items()}}
        for i, ((text, threshold), ok, values) in enumerate(zip(RULES, today["checks"], actuals), 1)
    ]
    status, volume = _volume(daily, source)
    return {
        "version": "v1", "asof": dates[-1] if dates else None, "close": _round(c),
        "ma20": _round(_mean(prices, 20, n)), "ma50": _round(m50),
        "ma150": _round(m150), "ma200": _round(m200),
        "close_vs_ma200_pct": _round(_pct(c, m200)),
        "ma150_slope_1m_pct": _round(_pct(m150, _mean(prices, 150, n-20))),
        "ma200_slope_1m_pct": _round(g), "ma200_slope_prev_month_pct": _round(prev_g),
        "high_52w": _round(high), "low_52w": _round(low),
        "high_52w_date": dates[prices.index(high, n-252)] if high is not None else None,
        "low_52w_date": dates[prices.index(low, n-252)] if low is not None else None,
        "vs_high_52w_pct": _round(_pct(c, high)), "vs_low_52w_pct": _round(_pct(c, low)),
        "template_score": today["checks"].count(True), "template_checks": checks,
        "rs_note": RS_NOTE,
        **_classify(prices, dates, today, prev_g),
        "volume_status": status, "volume": volume,
    }


def analyze(daily: pd.DataFrame, source: str | None) -> dict:
    """將錯誤限制在單一指數，公開資料不帶原始例外內容或檔案路徑。"""
    try:
        result = _compute(daily, source)
        json.dumps(result, allow_nan=False)
        return result
    except Exception as exc:
        reason = f"MM 日線計算失敗（{type(exc).__name__}）"
        empty = dict.fromkeys((
            "close", "ma20", "ma50", "ma150", "ma200", "close_vs_ma200_pct",
            "ma150_slope_1m_pct", "ma200_slope_1m_pct", "ma200_slope_prev_month_pct",
            "high_52w", "high_52w_date", "low_52w", "low_52w_date", "vs_high_52w_pct", "vs_low_52w_pct",
        ))
        return {
            **empty, "version": "v1",
            "asof": str(daily["date"].iloc[-1])[:10] if len(daily) and "date" in daily else None,
            "stage": STAGES["insufficient"], "stage_code": "insufficient",
            "stage_note": reason, "missing": [reason], "stage_checks": dict.fromkeys(("IV", "II", "III", "I")),
            "segments": {}, "template_score": 0,
            "template_checks": [{"number": i, "text": text, "threshold": threshold,
                                 "status": "缺資料", "actual": {}}
                                for i, (text, threshold) in enumerate(RULES, 1)],
            "rs_note": RS_NOTE,
            "volume_status": "缺量", "volume": {"source": source, "available": False, "U": None, "D": None},
        }
