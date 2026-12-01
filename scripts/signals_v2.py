"""規則 v2（2026-11-10，依 COBB 指正）：第 2、5、6、9 項的新判定。
由 run.py 匯入；共用 run.py 的 row()、daily()、completed_daily()、P()。
"""
import io, json, os, datetime as dt
import numpy as np, pandas as pd
from common import *

# ---------- 共用：美股「回檔區間」（第 2、5 項的『對的位置』）----------
def us_episode(completed_daily, p):
    """回檔區間＝NDX 最近一次 252 日收盤新高之後的交易日（直到再創新高才結束）。
    回傳 (ndx_close, peak_date, dd_series)；dd_series 為每天相對『當時 252 日最高收盤』的回落 %。"""
    c = completed_daily("^NDX", NY, (16, 15))["Close"]
    roll = c.rolling(252, min_periods=60).max()
    dd = (c / roll - 1) * 100
    is_high = c >= roll
    peak = c.index[is_high.values.nonzero()[0][-1]]
    return c, peak, dd

def latch_eval(series, dd, peak, hit, near, dd_min):
    """series: 指標日值（index=日期）；hit/near: 函數 v->bool。
    只計算回檔區間（peak 之後）且當天 NDX 回落 ≥ dd_min% 的日子（『對的位置』）。"""
    s = series[(series.index > peak)]
    ddx = dd.reindex(s.index, method="ffill")
    ok = s[ddx <= dd_min]
    hits = ok[ok.apply(hit)]
    nears = ok[ok.apply(near)]
    return s, ok, hits, nears

# ---------- 2. CNN F&G（v2：回檔區間內曾 <25 即觸發）----------
def sig2_v2(row, completed_daily, P):
    p = P("2"); start = (now_tpe() - dt.timedelta(days=400)).strftime("%Y-%m-%d")
    url = f"https://production.dataviz.cnn.io/index/fearandgreed/graphdata/{start}"
    src = ["https://edition.cnn.com/markets/fear-and-greed", url]
    thr = f"NDX 回檔區間內（自 52 週收盤新高起、當天 NDX 回落 ≥{abs(p['dd_min'])}%）任一已收盤日 < {p['trigger']}"
    try:
        d = get(url, headers={"Referer": "https://edition.cnn.com/", "Origin": "https://edition.cnn.com"}).json()
        save_raw("cnn_fng.json", json.dumps(d))
        fg = d["fear_and_greed"]; sc = fg["score"]
        pts = [(dt.datetime.fromtimestamp(x["x"] / 1000, dt.timezone.utc).date(), float(x["y"])) for x in d["fear_and_greed_historical"]["data"]]
        ser = pd.Series({pd.Timestamp(k): v for k, v in pts}).groupby(level=0).last().sort_index()
        # 只用已收盤日：美東今天未過 16:15 則捨棄今天（含盤中值）
        now = dt.datetime.now(NY); cut = pd.Timestamp(now.date())
        ser = ser[ser.index < cut] if (now.hour, now.minute) < (16, 15) else ser[ser.index <= cut]
        ndx, peak, dd = us_episode(completed_daily, p)
        ser = ser[ser.index <= ndx.index[-1]]
        s, ok, hits, nears = latch_eval(ser, dd, peak, lambda v: v < p["trigger"], lambda v: v < p["near"], p["dd_min"])
        last_d, last_v = ser.index[-1], ser.iloc[-1]
        dd_on = dd.reindex(ser.index, method="ffill")
        in_pos = bool(last_d > peak and pd.notna(dd_on.loc[last_d]) and dd_on.loc[last_d] <= p["dd_min"])
        # 只看最新已收盤日；不再把整段回檔鎖成紅燈。3 日維持由 hold.py 處理。
        st = RED if (in_pos and last_v < p["trigger"]) else YEL if (in_pos and last_v < p["near"]) else WHT
        mn = s.idxmin() if len(s) else None
        hit_txt = "、".join(f"{i.strftime('%m/%d')} {v:.1f}" for i, v in hits.items()) or "無"
        val = (f"最新收盤日 {last_v:.1f}（{last_d.strftime('%m/%d')}；盤中 {sc:.1f}）；回檔區間自 {peak.strftime('%Y-%m-%d')}（NDX 52 週收盤高點）起，"
               f"區間最低 {s.min():.1f}（{mn.strftime('%m/%d')}）；符合位置且 <{p['trigger']} 的日子：{hit_txt}；NDX 目前回落 {dd.iloc[-1]:.1f}%")
        return [row("2", "CNN 恐懼貪婪指數", val, thr, st, last_d.strftime("%Y-%m-%d"), src,
                    "v2.2：當天在對的位置且 <25 才算觸發；不再維持到 NDX 創新高。CNN 未公開 API，結構可能變動；日值取每日最後一筆，已收盤日才計入。",
                    dict(score_live=sc, last_close=last_v, last_date=last_d.strftime("%Y-%m-%d"), episode_start=peak.strftime("%Y-%m-%d"),
                         window_min=float(s.min()) if len(s) else None, window_min_date=mn.strftime("%Y-%m-%d") if mn is not None else None,
                         hit_dates=[i.strftime("%Y-%m-%d") for i in hits.index],
                         obs_date=last_d.strftime("%Y-%m-%d"), red_dates=[i.strftime("%Y-%m-%d") for i in hits.index],
                         ndx_dd_now=float(dd.iloc[-1]), in_position=in_pos))]
    except Exception as e:
        return [row("2", "CNN 恐懼貪婪指數", None, thr, UNK, None, src, f"抓取失敗：{e}")]

# ---------- 5. VIX / VXN（v2：COBB 絕對門檻，回檔區間內盤中最高）----------
def sig5_v2(row, completed_daily, P):
    p = P("5"); rows = []
    try:
        ndx, peak, dd = us_episode(completed_daily, p); ep_err = None
    except Exception as e:
        peak = None; ep_err = e
    for s, fred in (("VIX", "VIXCLS"), ("VXN", "VXNCLS")):
        url = f"https://cdn.cboe.com/api/global/us_indices/daily_prices/{s}_History.csv"
        panic, extreme, near = p[f"{s.lower()}_panic"], p[f"{s.lower()}_extreme"], p[f"{s.lower()}_panic"] - p["near_gap"]
        thr = f"回檔區間內盤中最高 > {panic} 恐慌（> {extreme} 極度恐慌）；接近：{near:g}–{panic}"
        try:
            if peak is None: raise RuntimeError(f"NDX 回檔區間計算失敗：{ep_err}")
            c = get(url).text; save_raw(f"cboe_{s}.csv", c)
            x = pd.read_csv(io.StringIO(c)); x["DATE"] = pd.to_datetime(x["DATE"]); x = x.set_index("DATE")
            hi = x["HIGH"].dropna(); cl = x["CLOSE"].dropna(); last, ld = cl.iloc[-1], cl.index[-1]
            w, ok, hits, nears = latch_eval(hi, dd, peak, lambda v: v > panic, lambda v: v >= near, p["dd_min"])
            dd_on = dd.reindex(hi.index, method="ffill")
            last_hi_d, last_hi = hi.index[-1], hi.iloc[-1]
            in_pos = bool(last_hi_d > peak and pd.notna(dd_on.loc[last_hi_d]) and dd_on.loc[last_hi_d] <= p["dd_min"])
            if len(ok) == 0:
                mx_v, mx_d = (w.max(), w.idxmax()) if len(w) else (None, None)
            else:
                mx_d = ok.idxmax(); mx_v = ok.max()
            # 燈號只看最新交易日的盤中高點是否在對的位置；歷史觸發日交給 3 日維持。
            st = RED if (in_pos and last_hi > panic) else YEL if (in_pos and last_hi >= near) else WHT
            tag = "極度恐慌" if (mx_v is not None and mx_v > extreme) else "恐慌" if (mx_v is not None and mx_v > panic) else "未達恐慌"
            whole_max = w.max() if len(w) else None
            val = (f"本波（自 {peak.strftime('%Y-%m-%d')} NDX 52 週收盤高點起、NDX 回落 ≥{abs(p['dd_min'])}% 的日子）盤中最高 {mx_v:.2f}（{mx_d.strftime('%m/%d')}）→ {tag}；"
                   f"最新收盤 {last:.2f}（{ld.strftime('%m/%d')}）" if mx_v is not None else f"本波尚無符合位置的交易日；最新收盤 {last:.2f}")
            rows.append(row("5", s, val, thr, st, ld.strftime("%Y-%m-%d"), [url, f"https://fred.stlouisfed.org/series/{fred}"],
                "門檻為 COBB 標準（VIX >30 恐慌、>40 極度恐慌；VXN >35 恐慌、>45 極度恐慌）。當天要在對的位置，盤中最高才算觸發。v2.2 起不再維持到 NDX 創新高。COBB 提醒：恐慌指數低不代表高點；高檔只是抄底分批布局的訊號之一。",
                dict(window_high=float(mx_v) if mx_v is not None else None, window_high_date=mx_d.strftime("%Y-%m-%d") if mx_d is not None else None, label=tag,
                     close=float(last), episode_start=peak.strftime("%Y-%m-%d"), hit_dates=[i.strftime("%Y-%m-%d") for i in hits.index],
                     obs_date=last_hi_d.strftime("%Y-%m-%d"), red_dates=[i.strftime("%Y-%m-%d") for i in hits.index], in_position=in_pos, last_high=float(last_hi))))
        except Exception as e:
            rows.append(row("5", s, None, thr, UNK, None, [url], f"失敗：{e}"))
    return rows

# ---------- 6. 大盤融資維持率（不含 ETF，自算）----------
def _mr_cache(date):
    from margin_ratio import compute
    cdir = os.path.join(DATA, "cache", "margin_ratio"); os.makedirs(cdir, exist_ok=True)
    fp = os.path.join(cdir, date + ".json")
    if os.path.exists(fp): return json.load(open(fp))
    r = compute(date)
    if r and (date < now_tpe().strftime("%Y%m%d") or now_tpe().hour >= 23):  # 當天資料晚上才定案，23 點前不快取
        json.dump(r, open(fp, "w"))
    return r

def sig6_v2(row, P):
    p = P("6"); rows = []
    TWM = "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={d}&selectType=ALL&response=json"
    src = ["https://www.wantgoo.com/stock/margin-trading/exclude-etf/taiex", "https://www.twse.com.tw/zh/trading/margin/mi-margn.html", "https://www.twse.com.tw/zh/trading/historical/mi-index.html",
           "https://www.tpex.org.tw/zh-tw/mainboard/trading/margin-trading/transactions.html"]
    thr = f"< {p['trigger']}%（接近：{p['trigger']}–{p['near']}%）"
    try:
        days = [d for d in pd.bdate_range(end=now_tpe().date(), periods=p["lookback_days"] + 8)][::-1]
        got = []
        for d in days:
            r = _mr_cache(d.strftime("%Y%m%d"))
            if r: got.append(r)
            if len(got) >= p["lookback_days"]: break
        if not got: raise RuntimeError("近期查無證交所融資資料")
        got = got[::-1]; last = got[-1]; key = "twse_" + p["primary_variant"]; k = last[key]
        st = RED if k < p["trigger"] else YEL if k < p["near"] else WHT
        red_dates = [f"{x['date'][:4]}-{x['date'][4:6]}-{x['date'][6:]}" for x in got if x[key] < p["trigger"]]
        mn = min(got, key=lambda x: x[key])
        fmt = lambda s: f"{s[4:6]}/{s[6:]}"
        recent = "、".join(f"{fmt(x['date'])} {x[key]:.2f}%" for x in got[-5:])
        ld = f"{last['date'][:4]}-{last['date'][4:6]}-{last['date'][6:]}"
        rows.append(row("6", "大盤融資維持率（扣除ETF，自算對照值）", f"{k:.2f}%；近5日 {recent}；近{len(got)}日最低 {mn[key]:.2f}%（{fmt(mn['date'])}）；另一口徑（{'只排ETF' if key.endswith('narrow') else '窄口徑'}）{last['twse_ex_etf' if key.endswith('narrow') else 'twse_narrow']:.2f}%",
            thr, st, ld, src,
            "自算對照值，標準以玩股網「扣除ETF資券進出行情」為準（玩股網頁面有 Cloudflare 驗證，程式無法讀取）。" + ("口徑＝窄口徑：分子只計上市本國普通股（排除 ETF／ETN／受益憑證／特別股、-KY／DR、當日停資 X）" if key.endswith("narrow") else "口徑＝只排 ETF：分子排除代號非 4 位數字者（ETF／ETN／受益憑證／特別股）") + "；公式 Σ(融資餘額張數×1000×收盤價) ÷ 證交所公布上市融資金額 ×100%；分母為官方總額（含 ETF 借款，官方不公布個別證券融資金額），所以比『含ETF』版本低。窄口徑與論壇流傳的『扣除ETF 融資維持率』（10/30–11/06）相差約 0.5–3.3 個百分點，是目前最接近玩股網數字的版本（通常略高於玩股網 0.5–3.3 個百分點），但算法屬第三方逆向推估、未經官方證實。",
            dict(variant=p["primary_variant"], value=k, ex_etf_only=last["twse_ex_etf"], narrow=last["twse_narrow"], recent=[(x["date"], x[key]) for x in got], min=mn[key], min_date=mn["date"],
                 obs_date=ld, red_dates=red_dates)))
        rows.append(row("6", "上市櫃融資維持率（不含ETF，自算，參考）", f"{last['both_ex_etf']:.2f}%（上櫃 {last['tpex_ex_etf']:.2f}%）" if "both_ex_etf" in last else None,
            "不參與判定", WHT if "both_ex_etf" in last else UNK, ld, src, "上市＋上櫃分子、分母各自加總後相除。"))
        rows.append(row("6", "上市融資維持率（含ETF，參考）", f"{last['twse_all']:.2f}%；上市櫃含ETF {last.get('both_all', float('nan')):.2f}%",
            "不參與判定", WHT, ld, src + ["https://www.istock.tw/post/twmarginrequirement", "https://www.macromicro.me/charts/53117/taiwan-taiex-maintenance-margin"],
            "市場常見口徑（愛玩股、財經M平方現行版）；本表計算值已與兩者 2026-11-06／11-09 公布值逐位核對一致。"))
    
    except Exception as e:
        rows.append(row("6", "大盤融資維持率（扣除ETF，自算對照值）", None, thr, UNK, None, src, f"失敗：{e}"))
    # 官方整戶擔保維持率：保留作背景
    TW = "https://www.twse.com.tw/rwd/zh/marginTrading/"
    try:
        d = get(TW + "BFIJ3U_TREND?response=json&days=60", sleep=2).json()
        x = d["data"][-1]; ld = f"{x['date'][:4]}-{x['date'][4:6]}-{x['date'][6:]}"
        rows.append(row("6", "全市場整戶擔保維持率（證交所官方，參考）", f"{x['keepRate']:.2f}%（含融券與 ETF，口徑不同）", "不參與判定", WHT, ld,
            ["https://www.twse.com.tw/dashboard/zh/credit/margin.html"], "v1 判定依據；v2 依 COBB 指正改為不含 ETF 的融資維持率，此列僅作背景。"))
    except Exception as e:
        rows.append(row("6", "全市場整戶擔保維持率（證交所官方，參考）", None, "不參與判定", UNK, None, ["https://www.twse.com.tw/dashboard/zh/credit/margin.html"], f"失敗：{e}"))
    return rows

# ---------- 9. 道氏理論：底底高＋頭頭高（日收盤）----------
def zigzag(c, rev):
    """收盤價波段（無前視）：從極值反向達 rev 才確認該極值。回傳 [(type, idx_extreme, value, idx_confirm)]"""
    v = c.values; piv = []; hi = lo = 0; trend = 0
    for i in range(1, len(v)):
        if trend == 0:
            if v[i] > v[hi]: hi = i
            if v[i] < v[lo]: lo = i
            if v[i] >= v[lo] * (1 + rev) and lo < i: piv.append(("L", lo, v[lo], i)); trend = 1; hi = i
            elif v[i] <= v[hi] * (1 - rev) and hi < i: piv.append(("H", hi, v[hi], i)); trend = -1; lo = i
        elif trend == 1:
            if v[i] > v[hi]: hi = i
            elif v[i] <= v[hi] * (1 - rev): piv.append(("H", hi, v[hi], i)); trend = -1; lo = i
        else:
            if v[i] < v[lo]: lo = i
            elif v[i] >= v[lo] * (1 + rev): piv.append(("L", lo, v[lo], i)); trend = 1; hi = i
    return piv

def dow_pattern(c, rev, min_dd):
    """依已確認波段點描述道氏型態。回傳 (code, 文字, 細節 dict)。code: confirmed / uptrend_pullback / hl_pending / lower_low_rebound / falling_below / pullback / unknown"""
    pv = zigzag(c, rev); D = lambda i: c.index[i].strftime("%Y-%m-%d")
    roll = c.rolling(52 if len(c) < 600 else 252, min_periods=10).max()
    last = c.iloc[-1]
    lows = [x for x in pv if x[0] == "L"]; highs = [x for x in pv if x[0] == "H"]
    det = dict(pivots=[(t, D(i), round(float(v), 1), D(j)) for t, i, v, j in pv[-8:]])
    if len(lows) < 2 or not pv: return "unknown", "波段點不足", det
    lp = pv[-1]; L2, L1 = lows[-1], lows[-2]
    hs = [h for h in highs if L1[1] < h[1] < L2[1]]; H = max(hs, key=lambda t: t[2]) if hs else None
    invalid = (c.iloc[L2[1] + 1:] < L2[2]).any()
    det.update(L1=float(L1[2]), L1_date=D(L1[1]), L2=float(L2[2]), L2_date=D(L2[1]), H=float(H[2]) if H else None, H_date=D(H[1]) if H else None)
    if lp[0] == "L":   # 最後確認的是低點，目前在反彈段
        if L2[2] > L1[2] and not invalid:
            if H is not None and (c.iloc[L2[3]:] > H[2]).any():
                return "confirmed", f"底底高＋頭頭高確認（L1 {L1[2]:,.0f} → L2 {L2[2]:,.0f}，收盤已突破反彈高 {H[2]:,.0f}）", det
            return "hl_pending", f"底底高（L1 {L1[2]:,.0f} → L2 {L2[2]:,.0f}），頭頭高待確認：需收盤站上 {H[2]:,.0f}" if H else "底底高，頭頭高待確認", det
        return "lower_low_rebound", f"破前低（{L2[2]:,.0f}＜前低 {L1[2]:,.0f}，{D(L2[1])}）後反彈中，底底高待確認：下一個回檔低點需高於 {L2[2]:,.0f}", det
    # 最後確認的是高點，目前在回檔段
    seg_min = c.iloc[lp[1]:].min()
    if last < L2[2] or seg_min < L2[2]:
        return "falling_below", f"破前低：自高點 {lp[2]:,.0f}（{D(lp[1])}）回落，已收破前低 {L2[2]:,.0f}，下跌中", det
    if L2[2] > L1[2] and H is not None and lp[2] > H[2]:
        return "uptrend_pullback", f"上升趨勢中回檔：底底高＋頭頭高已成立（L2 {L2[2]:,.0f}＞L1 {L1[2]:,.0f}，高點 {lp[2]:,.0f}＞{H[2]:,.0f}），目前回檔中、守 {L2[2]:,.0f}", det
    return "pullback", f"自高點 {lp[2]:,.0f}（{D(lp[1])}）回檔中，尚未破前低 {L2[2]:,.0f}", det

TURN_WINDOW = 10  # 轉折日起算，含當天共 10 個交易日

def pattern_code_at(v, piv, i):
    """與 dow_pattern 同一套分類，只用 v[:i+1] 與已確認的 piv（無前視）。"""
    if not piv: return "unknown"
    lows = [x for x in piv if x[0] == "L"]
    highs = [x for x in piv if x[0] == "H"]
    if len(lows) < 2: return "unknown"
    lp = piv[-1]
    L2, L1 = lows[-1], lows[-2]
    hs = [h for h in highs if L1[1] < h[1] < L2[1]]
    H = max(hs, key=lambda t: t[2]) if hs else None
    invalid = bool(np.any(v[L2[1] + 1:i + 1] < L2[2])) if L2[1] + 1 <= i else False
    last = v[i]
    if lp[0] == "L":
        if L2[2] > L1[2] and not invalid:
            broke = H is not None and L2[3] <= i and bool(np.any(v[L2[3]:i + 1] > H[2]))
            return "confirmed" if broke else "hl_pending"
        return "lower_low_rebound"
    seg = v[lp[1]:i + 1]
    seg_min = float(np.min(seg)) if len(seg) else last
    if last < L2[2] or seg_min < L2[2]:
        return "falling_below"
    if L2[2] > L1[2] and H is not None and lp[2] > H[2]:
        return "uptrend_pullback"
    return "pullback"

def scan_turns(c, rev):
    """沿日線往前走，記下第一次變成 confirmed／hl_pending 的交易日。回傳 (最後 code, confirmed 日, pending 日)。"""
    v = np.asarray(c.to_numpy(dtype=float) if hasattr(c, "to_numpy") else c.values, dtype=float)
    n = len(v)
    piv = []
    hi = lo = 0
    trend = 0
    prev = None
    confirmed, pending = [], []
    last_code = "unknown"
    for i in range(1, n):
        if not np.isfinite(v[i]): continue
        if trend == 0:
            if v[i] > v[hi]: hi = i
            if v[i] < v[lo]: lo = i
            if v[i] >= v[lo] * (1 + rev) and lo < i:
                piv.append(("L", lo, float(v[lo]), i)); trend = 1; hi = i
            elif v[i] <= v[hi] * (1 - rev) and hi < i:
                piv.append(("H", hi, float(v[hi]), i)); trend = -1; lo = i
        elif trend == 1:
            if v[i] > v[hi]: hi = i
            elif v[i] <= v[hi] * (1 - rev):
                piv.append(("H", hi, float(v[hi]), i)); trend = -1; lo = i
        else:
            if v[i] < v[lo]: lo = i
            elif v[i] >= v[lo] * (1 + rev):
                piv.append(("L", lo, float(v[lo]), i)); trend = 1; hi = i
        code = pattern_code_at(v, piv, i)
        last_code = code
        if code == "confirmed" and prev != "confirmed":
            confirmed.append(c.index[i])
        elif code == "hl_pending" and prev != "hl_pending":
            pending.append(c.index[i])
        prev = code
    return last_code, confirmed, pending

def within_turn(turns, index, window=TURN_WINDOW):
    """含轉折日共 window 個交易日。"""
    if not turns: return False, None
    last = turns[-1]
    loc = index.get_loc(last)
    if isinstance(loc, slice): loc = loc.start
    dist = len(index) - 1 - int(loc)
    return 0 <= dist <= window - 1, last

def sig9_daily_light(code):
    """舊的狀態燈。v3 起改走 scan_turns，這個函式只留給對照。"""
    if code == "confirmed": return RED
    if code == "hl_pending": return YEL
    return WHT

def sig9_v2(row, completed_daily, weekly, MKT, yf_src, P):
    p = P("9"); rows = []
    note = ("COBB：看 4小時／日K／週K 哪個高低點軌跡最清楚（例如 2022 明顯看週K）；本站預設用日K，週K 僅供參考。4 小時K 暫無穩定免費資料，未納入。"
            "v3 起是轉折燈（使用者同意（2026-11-11），自訂）：🔴＝日K 第一次變成『底底高＋頭頭高確認』之後的 10 個交易日；"
            "🟡＝第一次變成『底底高（頭頭高待確認）』之後的 10 個交易日；否則⚪，型態文字仍照現況顯示。不另疊 7 日維持。"
            "只用收盤；波段點要反向達門檻才確認，確認前不使用（無前視）。")
    for tk, (name, tz, hm) in MKT.items():
        rd, rw = p["reversal_pct_daily"][name] / 100, p["reversal_pct_weekly"][name] / 100
        thr = (f"轉折燈：🔴＝日K 剛變成『底底高＋頭頭高確認』的 10 個交易日內；🟡＝剛變成『底底高（頭頭高待確認）』的 10 個交易日內；否則⚪。"
               f"使用者同意（2026-11-11），自訂。波段確認門檻：日K {rd*100:.0f}%、週K 參考 {rw*100:.0f}%（收盤）")
        try:
            dly = completed_daily(tk, tz, hm); c = dly["Close"].dropna()
            c = c[c.index >= "2018-01-01"]
            wc = weekly(dly, tz)["Close"].dropna(); wc = wc[wc.index >= "2015-01-01"]
            cd, td, dd_ = dow_pattern(c, rd, p["min_drawdown"]); cw, tw, dw = dow_pattern(wc, rw, p["min_drawdown"])
            _, confirmed, pending = scan_turns(c, rd)
            red_on, red_day = within_turn(confirmed, c.index)
            yel_on, yel_day = within_turn(pending, c.index)
            st = RED if red_on else YEL if yel_on else WHT
            turns = [t for t in confirmed]
            last_turn = None
            pool = list(confirmed) + list(pending)
            if pool: last_turn = max(pool)
            within = st in (RED, YEL)
            obs9 = c.index[-1].strftime("%Y-%m-%d")
            px = c.iloc[-1]
            px_txt = f"{px:,.0f}" if pd.notna(px) else "—"
            val = f"日K（目前型態）：{td}｜週K（參考）：{tw}｜最新收盤 {px_txt}（{c.index[-1].strftime('%m/%d')}）"
            chart = dict(daily=[(i.strftime("%Y-%m-%d"), round(float(v), 1)) for i, v in c.iloc[-130:].items()],
                         weekly=[(i.strftime("%Y-%m-%d"), round(float(v), 1)) for i, v in wc.iloc[-104:].items()],
                         daily_pivots=dd_.get("pivots", []), weekly_pivots=dw.get("pivots", []))
            rows.append(row("9", name, val, thr, st, f"日K {c.index[-1].strftime('%Y-%m-%d')}；週K截至 {wc.index[-1].strftime('%Y-%m-%d')}（已完成週，參考）", [yf_src(tk)],
                note, dict(daily_code=cd, weekly_code=cw, daily=dd_, weekly=dw, chart=chart, obs_date=obs9,
                           red_dates=[t.strftime("%Y-%m-%d") for t in confirmed],
                           trigger_dates=[t.strftime("%Y-%m-%d") for t in turns],
                           pending_turns=[t.strftime("%Y-%m-%d") for t in pending],
                           last_trigger_info={
                               "date": last_turn.strftime("%Y-%m-%d") if last_turn is not None else None,
                               "within_hold": bool(within),
                               "phrase": ("仍在維持內（轉折後 10 個交易日）" if within else "已超過維持") if last_turn is not None else None,
                               "mode": "turn",
                           })))
        except Exception as e:
            rows.append(row("9", name, None, thr, UNK, None, [yf_src(tk)], f"失敗：{e}"))
    return rows

# ---------- 8. 槓桿 ETF 爆量（v2：COBB 的 HMV 週量 Z-Score；v3.1 加 00631L 週K、QLD 日K）----------
# QLD／TQQQ／SOXL 週K＝COBB（原檢查表）。00631L 週K 與 QLD 日K＝COBB Threads 貼文（cobbmemo_invest，https://www.threads.com/share/BAcf_w5ryc）。
# QLD 日K 的 4σ／2.5σ 門檻為本站自訂（該文沒寫日K 數字），尚未回測，僅供參考。
# 抓資料（yfinance）只在 sig8_v2；hmv_series／hmv_status／hmv_weekly_row／hmv_daily_row 都是純計算，測試可餵合成資料。
T_00631L = ("00631L.TW", "00631L（元大台灣50正2）")
T_QLD_DAILY = ("QLD", "QLD（日K）")
NOTE_00631L = ("來源：COBB Threads 貼文（cobbmemo_invest，https://www.threads.com/share/BAcf_w5ryc）。"
               "該文說觀察底部可用成交量標準差，歷史上較顯著的組合含台股 0050→00631L 週K；這只是多個指標之一。"
               "公式、200 週長度與 4σ／2.5σ 門檻同 COBB 的 QLD／TQQQ／SOXL 週K。"
               "資料為 Yahoo 00631L.TW，台北時間 14:30 後才算當日收盤，週五為週末，只用已完成週。")
UNADJ_00631L = ("2015-01-05", "價約 20 而非約 0.9、量沒有 ×22")
NOTE_QLD_DAILY = ("來源：COBB Threads 貼文（cobbmemo_invest，https://www.threads.com/share/BAcf_w5ryc）。"
                  "該文說觀察底部可用成交量標準差，歷史上較顯著的組合含納斯達克100→QLD 日K；這只是多個指標之一。"
                  "公式同週K，改用日量：(日量 − SMA(日量,200)) ÷ stdev(日量,200)，母體標準差（ddof=0，同 TradingView ta.stdev），"
                  "只用已收盤日（美東 16:15 後），排除零量日。4σ／2.5σ 是 COBB 給週K 的門檻，該文沒寫日K 數字；直接套到日K 是本站自訂，尚未回測，僅供參考。"
                  "本列🔴維持 7 個日曆天（同其他日線項）；QLD 週K 列仍維持到下一根週K。")
ZERO_DAYS_MAX = 12  # 註記最多列幾個零量日

def hmv_zone(z, p):
    if z >= p["extra_high"]: return "Extra High"
    if z >= p["high"]: return "High"
    if z >= p["elevated"]: return "Elevated"
    if z <= p["low"]: return "Low"
    return "Normal"

def hmv_series(v, n):
    """HMV 量 Z（COBB）：m＝SMA(V,n)、sd＝stdev(V,n)（母體標準差 ddof=0，同 TradingView ta.stdev，含當根）、z＝(V−m)÷sd。
    回傳 (m, sd, z)，前 n−1 根為 NaN。週量、日量共用。"""
    v = v.astype(float)
    m = v.rolling(n).mean(); sd = v.rolling(n).std(ddof=0)
    return m, sd, (v - m) / sd

def hmv_status(z, p):
    """🔴 ≥ extra_high（4σ）；🟡 ≥ high（2.5σ）；否則⚪。"""
    return RED if z >= p["extra_high"] else YEL if z >= p["high"] else WHT

def hmv_threshold(p, daily=False):
    if daily:
        return (f"日量 Z ≥ {p['extra_high']}σ（Extra High）；接近：≥ {p['high']}σ（High）。"
                "週K 門檻直接套到日K，屬本站自訂（該文沒寫日K 數字），尚未回測，僅供參考")
    return f"週量 Z ≥ {p['extra_high']}σ（Extra High）；接近：≥ {p['high']}σ（High）"

def _naive_splits(splits):
    """yf.Ticker(tk).splits 的索引帶時區；換成當地日期。不改呼叫端的 Series。"""
    if splits is None: return pd.Series(dtype=float)
    spl = splits.copy()
    if len(spl) and getattr(spl.index, "tz", None) is not None: spl.index = spl.index.tz_localize(None)
    return spl

def _spl_upto(spl, last):
    """只留最新已完成那根（含當天）以前的拆股；之後的（盤中、未完成）不寫進註記。"""
    return spl[spl.index < last + pd.Timedelta(days=1)] if len(spl) else spl

def _split_note(spl, win_start, unit):
    sp_in = spl[spl.index >= win_start] if len(spl) else spl
    if len(sp_in):
        return f"⚠️200 {unit}視窗內有拆／合股：{ {k.strftime('%Y-%m-%d'): float(v) for k, v in sp_in.items()} }，調整後股數可比，但拆股前後流動性結構可能不同。"
    return f"200 {unit}視窗內無拆／合股。"

def _zero_days_note(daily_volume, lo, hi):
    """lo～hi（200 週視窗涵蓋的日期）之間，Yahoo 有列但量為 0 的交易日。這些日子會讓該週加總偏低，不補值。"""
    dv = daily_volume.astype(float)
    z0 = dv[(dv.index >= lo) & (dv.index <= hi) & (dv == 0)]
    if not len(z0): return "200 週視窗內沒有零量交易日。"
    ds = [i.strftime("%Y-%m-%d") for i in z0.index]
    txt = "、".join(ds[:ZERO_DAYS_MAX]) + (f" 等共 {len(ds)} 天" if len(ds) > ZERO_DAYS_MAX else "")
    return (f"⚠️200 週視窗內 Yahoo 有 {len(ds)} 個零量交易日：{txt}（停止交易，例如拆股，或 Yahoo 缺量），"
            "會讓該週加總偏低；本站不補值，只排除整週為 0 的週。")

def _unadjusted_note(w, n, cut, detail):
    """Yahoo 在 cut 之前的列沒有做拆股調整。說明目前 200 週視窗有沒有含到，以及舊 Z 受影響到哪一週。"""
    k = int((w.index < pd.Timestamp(cut)).sum())   # 週K 標籤（週五）早於 cut 的週數
    if k == 0: return ""
    head = f"Yahoo {cut} 之前的列沒有做拆股調整（{detail}）；"
    last = k + n - 2   # 200 週視窗還含到這段的最後一根週K（位置）
    if last >= len(w) - 1:
        return head + "⚠️目前 200 週視窗含到這段，Z 會失真。"
    return (head + f"目前 200 週視窗（自 {w.index[-n].strftime('%Y-%m-%d')} 當週起）不含這段，不影響目前的 Z；"
            f"只影響約到 {w.index[last].strftime('%Y-%m-%d')} 當週為止的舊 Z（早期 red_dates 可能因此失真）。")

def hmv_weekly_row(row, target, w, p, src, splits=None, daily_volume=None, unadjusted=None, note_head="", unk_extra=None):
    """一列週K HMV（不碰網路）。w＝已完成週的週量（index＝週五）；整週為 0 的週排除。
    splits＝yf.Ticker(tk).splits；daily_volume（00631L 用）＝日量，列出 200 週視窗內的零量交易日；
    unadjusted＝(日期, 說明)：Yahoo 該日之前沒做拆股調整（00631L 用）。"""
    n = p["length"]; thr = hmv_threshold(p)
    w = w.astype(float); w = w[w > 0]
    if len(w) < n:
        return row("8", target, f"已完成週僅 {len(w)} 根，不足 {n} 根，無法計算", thr, UNK, w.index[-1].strftime("%Y-%m-%d") if len(w) else None, src, note_head + "週數不足 200。", unk_extra)
    m, sd, z = hmv_series(w, n)
    if not np.isfinite(z.iloc[-1]):   # 200 週量完全相同（σ＝0）等退化情況：不硬給 Z
        return row("8", target, f"最新週 Z 無法計算（200 週標準差為 {sd.iloc[-1]}）", thr, UNK, w.index[-1].strftime("%Y-%m-%d"), src, note_head + "Z 不是有限值。", unk_extra)
    zl = z.iloc[-1]; last4 = z.iloc[-4:]; zmax, zmax_d = last4.max(), last4.idxmax()
    st = hmv_status(zl, p)
    obs8 = w.index[-1].strftime("%Y-%m-%d")
    red_dates = [i.strftime("%Y-%m-%d") for i, v in z.dropna().items() if v >= p["extra_high"]]
    win_start = w.index[-n]
    spl = _naive_splits(splits)
    if daily_volume is not None:   # 00631L：視窗＝最舊那週的週六起到最新已完成週五止（舊三列維持原本口徑）
        spl = spl[(spl.index >= win_start - pd.Timedelta(days=6)) & (spl.index <= w.index[-1] + pd.Timedelta(days=1))] if len(spl) else spl
    note = (note_head + "量為 Yahoo 拆股調整後股數（拆股前的量已按比例換算）。" + _split_note(spl, win_start - pd.Timedelta(days=6) if daily_volume is not None else win_start, "週")
            + f"共 {len(w)} 根已完成週。")
    if daily_volume is not None:   # 週K 標籤是週五；最舊那週從前一個週六算起
        note += _zero_days_note(daily_volume, win_start - pd.Timedelta(days=6), w.index[-1])
    if unadjusted:
        note += _unadjusted_note(w, n, *unadjusted)
    return row("8", target, f"上週（{w.index[-1].strftime('%m/%d')} 當週）量 {w.iloc[-1]/1e6:,.0f}M 股；Z = {zl:+.2f}σ（{hmv_zone(zl, p)}）；200 週均量 {m.iloc[-1]/1e6:,.0f}M、σ {sd.iloc[-1]/1e6:,.0f}M；近 4 週最高 Z {zmax:+.2f}σ（{zmax_d.strftime('%m/%d')} 當週，{hmv_zone(zmax, p)}）",
        thr, st, f"週線截至 {w.index[-1].strftime('%Y-%m-%d')}（已完成週）", src, note,
        dict(z=zl, zone=hmv_zone(zl, p), z_max4=zmax, z_max4_week=zmax_d.strftime("%Y-%m-%d"), sma200=m.iloc[-1], sd200=sd.iloc[-1], weeks=len(w),
             obs_date=obs8, red_dates=red_dates,
             last4=[(i.strftime("%Y-%m-%d"), round(float(v), 2)) for i, v in last4.items()]))

def hmv_daily_row(row, target, v, p, src, splits=None, note_head=NOTE_QLD_DAILY):
    """一列日K HMV（COBB Threads 貼文指定看 QLD 日K；不碰網路）。v＝已收盤日的日量；零量日排除。
    extra.hold_kind='daily'：hold.py 對這列用日線 7 個日曆天維持（第 8 項其他列仍是週K）。"""
    n = p["length"]; thr = hmv_threshold(p, daily=True)
    v = v.astype(float); v = v[v > 0]
    if len(v) < n:
        # 給空的 red_dates：沒算出任何 Z 就沒有觸發日，也避免 hold.py 拿整項歷史紅燈來補這列。
        return row("8", target, f"已收盤交易日僅 {len(v)} 天，不足 {n} 天，無法計算", thr, UNK, v.index[-1].strftime("%Y-%m-%d") if len(v) else None, src,
                   note_head + f"交易日數不足 {n}。", dict(hold_kind="daily", red_dates=[], days=len(v)))
    m, sd, z = hmv_series(v, n)
    if not np.isfinite(z.iloc[-1]):   # σ＝0 等退化情況：不硬給 Z
        return row("8", target, f"最新交易日 Z 無法計算（200 日標準差為 {sd.iloc[-1]}）", thr, UNK, v.index[-1].strftime("%Y-%m-%d"), src,
                   note_head + "Z 不是有限值。", dict(hold_kind="daily", red_dates=[], days=len(v)))
    zl = z.iloc[-1]; last20 = z.iloc[-20:]; zmax, zmax_d = last20.max(), last20.idxmax()
    obs = v.index[-1].strftime("%Y-%m-%d")
    red_dates = [i.strftime("%Y-%m-%d") for i, x in z.dropna().items() if x >= p["extra_high"]]
    note = (note_head + "量為 Yahoo 拆股調整後股數（拆股前的量已按比例換算）。" + _split_note(_spl_upto(_naive_splits(splits), v.index[-1]), v.index[-n], "個交易日")
            + f"共 {len(v)} 個交易日（零量日已排除）。")
    val = (f"最新交易日（{v.index[-1].strftime('%m/%d')}）量 {v.iloc[-1]/1e6:,.1f}M 股；Z = {zl:+.2f}σ（{hmv_zone(zl, p)}）；"
           f"200 日均量 {m.iloc[-1]/1e6:,.1f}M、σ {sd.iloc[-1]/1e6:,.1f}M；"
           f"近 20 個交易日最高 Z {zmax:+.2f}σ（{zmax_d.strftime('%m/%d')}，{hmv_zone(zmax, p)}）")
    return row("8", target, val, thr, hmv_status(zl, p), f"日線 {obs}（已收盤）", src, note,
               dict(z=float(zl), zone=hmv_zone(zl, p), z_max20=float(zmax), z_max20_date=zmax_d.strftime("%Y-%m-%d"),
                    sma200=float(m.iloc[-1]), sd200=float(sd.iloc[-1]), days=len(v), obs_date=obs, red_dates=red_dates,
                    last5=[(i.strftime("%Y-%m-%d"), round(float(x), 2)) for i, x in z.iloc[-5:].items()],
                    hold_kind="daily"))

def sig8_v2(row, completed_daily, weekly, yf_src, P):
    """週K 列：stdbar = (週量 − SMA(週量,200)) ÷ stdev(週量,200)，stdev 為母體標準差（同 TradingView ta.stdev），只用已完成週。
    QLD／TQQQ／SOXL 週K＝COBB（原檢查表）；00631L 週K 與 QLD（日K）＝COBB Threads 貼文（https://www.threads.com/share/BAcf_w5ryc）。QLD（日K）同公式改用日量；4σ／2.5σ 門檻為本站自訂，尚未回測，僅供參考。
    列順序：QLD、TQQQ、SOXL、00631L、QLD（日K）。每列各自 try，失敗只讓那一列變 ❔。"""
    import yfinance as yf
    p = P("8"); rows = []
    spl_cache = {}
    def splits(tk):
        if tk not in spl_cache: spl_cache[tk] = yf.Ticker(tk).splits
        return spl_cache[tk]
    for tk in ("QLD", "TQQQ", "SOXL"):
        try:
            d = completed_daily(tk, NY, (16, 15))
            rows.append(hmv_weekly_row(row, tk, weekly(d, NY)["Volume"], p, [yf_src(tk)], splits(tk)))
        except Exception as e:
            rows.append(row("8", tk, None, hmv_threshold(p), UNK, None, [yf_src(tk)], f"失敗：{e}"))
    tk, target = T_00631L
    try:
        d = completed_daily(tk, TPE, (14, 30))
        rows.append(hmv_weekly_row(row, target, weekly(d, TPE)["Volume"], p, [yf_src(tk)], splits(tk),
                                   daily_volume=d["Volume"], unadjusted=UNADJ_00631L, note_head=NOTE_00631L, unk_extra=dict(red_dates=[])))
    except Exception as e:
        # 給空的 red_dates：避免 hold.py 拿整項的 history.jsonl 紅燈日補到這列
        rows.append(row("8", target, None, hmv_threshold(p), UNK, None, [yf_src(tk)], f"失敗：{e}", dict(red_dates=[])))
    tk, target = T_QLD_DAILY
    try:
        d = completed_daily(tk, NY, (16, 15))
        rows.append(hmv_daily_row(row, target, d["Volume"], p, [yf_src(tk)], splits(tk)))
    except Exception as e:
        rows.append(row("8", target, None, hmv_threshold(p, daily=True), UNK, None, [yf_src(tk)], f"失敗：{e}", dict(hold_kind="daily", red_dates=[])))
    return rows
