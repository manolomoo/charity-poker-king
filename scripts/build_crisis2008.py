#!/usr/bin/env python3
"""2008 金融海嘯大事紀頁（trend/crisis2008/）的靜態資料產生器。一次性，不在排程裡跑。

  事件：xlsx「事件清單」→ events.json（原檔不改）
  行情：美股 ^GSPC／^DJI／^IXIC 日收盤（yfinance，未調整收盤）＋ 台股加權日收盤
        （TWSE FMTQIK＋FinMind，已整理成 taiex_daily.csv）→ market.json
  輸出：events.json、market.json、data.js（window.CRISIS2008，頁面用 <script> 載入，與 trend/data.js 同做法）

用法：python scripts/build_crisis2008.py --xlsx 修正版.xlsx --taiex taiex_daily.csv

只用真實收盤，不補、不推估。事件對應交易日規則：事件日若是週末／假日，指向其後第一個交易日；
只有月份的事件（排序日期為當月 1 日）指向該月第一個交易日。各序列用自己的交易日曆
（美股與加權假日不同），日期超出序列範圍的事件 at=null，只列在清單，不畫在圖上。
"""
import argparse, bisect, csv, json, os, re, sys
from datetime import datetime

OUT = os.path.join(os.path.dirname(__file__), "..", "trend", "crisis2008")
START, END = "2003-12-01", "2010-12-31"
PHASES = {"一": "醞釀期", "二": "次貸問題浮現", "三": "流動性危機", "四": "危機擴大", "五": "全面恐慌",
          "六": "全球救市", "七": "非常規政策登場", "八": "觸底與復甦起點", "九": "收尾"}


def load_events(xlsx):
    import openpyxl
    ws = openpyxl.load_workbook(xlsx, data_only=True)["事件清單"]
    ev = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        if r[0] is None:
            continue
        seq, d, label, phase, text, star, note = r[:7]
        pno = phase.split("、")[0]
        assert pno in PHASES and PHASES[pno] == phase.split("、")[1], phase
        ev.append({"id": int(seq), "date": d.strftime("%Y-%m-%d"), "label": str(label),
                   "phase": pno, "text": str(text), "main": star == "★", "note": note or ""})
    return ev


def load_us():
    import yfinance as yf
    cols = {}
    for t, k in (("^GSPC", "spx"), ("^DJI", "dji"), ("^IXIC", "ixic")):
        df = yf.download(t, start=START, end="2011-01-02", auto_adjust=False, progress=False)
        df.columns = [c[0] for c in df.columns]
        cols[k] = {i.strftime("%Y-%m-%d"): round(float(v), 2) for i, v in df["Close"].dropna().items()}
    dates = sorted(set.intersection(*[set(c) for c in cols.values()]))
    return {"dates": dates, **{k: [c[d] for d in dates] for k, c in cols.items()}}


def load_tw(path):
    rows = [(r["date"], round(float(r["close"]), 2)) for r in csv.DictReader(open(path)) if START <= r["date"] <= END]
    return {"dates": [d for d, _ in rows], "close": [c for _, c in rows]}


def place(dates, event_date):
    """事件日 → 序列內該日或其後第一個交易日的索引；超出範圍回傳 None。"""
    if event_date < dates[0] or event_date > dates[-1]:
        return None
    return bisect.bisect_left(dates, event_date)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--taiex", required=True)
    a = ap.parse_args()
    ev = load_events(a.xlsx)
    us, tw = load_us(), load_tw(a.taiex)
    for e in ev:
        e["atUs"] = place(us["dates"], e["date"])
        e["atTw"] = place(tw["dates"], e["date"])
    market = {
        "us": us, "tw": tw,
        "sources": {
            "us": "Yahoo Finance（yfinance）^GSPC、^DJI、^IXIC 日收盤（未調整）",
            "tw": "臺灣證券交易所 FMTQIK 發行量加權股價指數日收盤；缺月以 FinMind TaiwanStockPrice（TAIEX）補",
            "events": "使用者提供《2008金融海嘯大事紀》Excel（修正版，108 筆）；日期為美國當地時間",
        },
        "builtAt": datetime.now().strftime("%Y-%m-%d"),
    }
    os.makedirs(OUT, exist_ok=True)
    dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    open(os.path.join(OUT, "events.json"), "w").write(json.dumps({"phases": PHASES, "events": ev}, ensure_ascii=False, indent=1) + "\n")
    open(os.path.join(OUT, "market.json"), "w").write(dump(market) + "\n")
    open(os.path.join(OUT, "data.js"), "w").write("window.CRISIS2008=" + dump({"phases": PHASES, "events": ev, "market": market}) + ";\n")
    miss = [(e["id"], e["date"], e["text"][:20]) for e in ev if e["atUs"] is None or e["atTw"] is None]
    print("events", len(ev), "us days", len(us["dates"]), "tw days", len(tw["dates"]), "unplaced", miss)


if __name__ == "__main__":
    main()
