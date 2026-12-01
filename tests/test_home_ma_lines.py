"""首頁四張指數圖的月線（20 日）、季線（60 日）、年線（240 日）與圖下點位文字。

月線／季線／年線用台灣慣例；200 日線仍畫在圖上，標題列「200日線下／上」與
「連續 N 日未站回 20 日線」的判定不變。50 日線資料留在 data 裡，首頁不再畫。不碰燈號規則。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import trend_analyze as T  # noqa: E402

HOME = ROOT / "home" / "index.html"
DATA_JSON = ROOT / "trend" / "data.json"
DATA_JS = ROOT / "trend" / "data.js"
CACHE = ROOT / "data" / "cache" / "trend"
IDS = ["SOX", "NDX", "SPX", "TWII"]
NEW_MA = (("sma60", 60), ("sma240", 240))


def _site():
    return json.loads(DATA_JSON.read_text(encoding="utf-8"))


def _home():
    return HOME.read_text(encoding="utf-8")


def _charts(site=None):
    charts = (site or _site())["charts"]["indices"]
    # 台指抓不到時 update_trend.py 會整個省略；美股三檔一定要有
    return {k: charts[k]["chart_daily_1y"] for k in IDS if k in charts or k != "TWII"}


def _chart_js(home):
    start = home.find("/* ---------- SOX / NDX / SPX / 台指：近六個月日線小圖＋一行型態 ---------- */")
    end = home.find("/* ---------- 走勢資料過期提醒")
    assert 0 < start < end, "找不到首頁指數圖卡的程式"
    return home[start:end]


def _func(src, name):
    """取出 `function name(...){...}` 整段（大括號配對；這幾個函式的字串裡沒有不成對的括號）。"""
    at = src.find(f"function {name}(")
    assert at >= 0, f"找不到 function {name}"
    depth, i = 0, src.index("{", at)
    while True:
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return src[at:i + 1]
        i += 1


def _legend(home):
    m = re.search(r'<section aria-label="指數走勢">\s*<div class="legend"[^>]*>(.*?)</div>', home, re.S)
    assert m, "找不到指數圖的共用圖例"
    return m.group(1)


# ---------------- 資料：trend/data.json／data.js ----------------
def test_chart_daily_1y_has_sma60_sma240_same_length():
    for k, ch in _charts().items():
        n = len(ch["dates"])
        assert n >= 240, f"{k} 1y 只有 {n} 根"
        for f in ("open", "high", "low", "close", "volume", "sma20", "sma50", "sma200", "sma60", "sma240"):
            assert f in ch, f"{k} chart_daily_1y 缺 {f}"
            assert len(ch[f]) == n, f"{k} {f} 長度 {len(ch[f])} ≠ dates {n}"
        for f, _ in NEW_MA:
            assert all(v is None or isinstance(v, (int, float)) for v in ch[f]), f"{k} {f} 只能是數字或 null"
            # 不足 n 根只會出現在最前面：一旦有值，後面都要有值
            first = next((i for i, v in enumerate(ch[f]) if v is not None), None)
            assert first is not None and all(v is not None for v in ch[f][first:]), f"{k} {f} 中間不該斷"


def test_latest_sma60_sma240_equal_mean_of_last_closes():
    for k, ch in _charts().items():
        close = ch["close"]
        for f, n in NEW_MA:
            want = sum(close[-n:]) / n
            got = ch[f][-1]
            assert got is not None, f"{k} 最新 {f} 不該是空值（1y 有 {len(close)} 根收盤）"
            assert abs(got - want) <= 0.01, f"{k} 最新 {f}={got}，1y close 最後 {n} 根平均 {want:.4f}"


def test_sma60_sma240_inside_window_match_rolling_close():
    """1y 視窗裡湊得滿 60／240 根的每一天都直接用 data.json 收盤驗算（視窗前段要靠更早的收盤，這裡不驗）。"""
    for k, ch in _charts().items():
        close = ch["close"]
        for f, n in NEW_MA:
            for i in range(n - 1, len(close)):
                want = sum(close[i - n + 1:i + 1]) / n
                assert abs(ch[f][i] - want) <= 0.01, f"{k} {ch['dates'][i]} {f}={ch[f][i]}，應約 {want:.4f}"


def test_existing_ma_fields_untouched():
    site = _site()
    for k, ch in _charts(site).items():
        ix = site["analysis"]["indices"][k]
        ma = ix["moving_averages"]
        for f in ("sma20", "sma50", "sma200"):
            assert {"value", "pct", "above"} <= set(ma[f]), f"{k} moving_averages.{f} 欄位不全"
        assert isinstance(ma["sma20"].get("below_streak"), int)
        assert ix["ma_alignment"], f"{k} 少了 ma_alignment"
        # 陣列最後一根就是 analysis 的最新值（同一口徑、同一天）
        assert ch["sma20"][-1] == ma["sma20"]["value"]
        assert ch["sma200"][-1] == ma["sma200"]["value"]
        assert ch["dates"][-1] == ix["last"]["date"] and ch["close"][-1] == ix["last"]["close"]


def test_data_js_is_same_payload_as_data_json():
    """首頁讀的是 trend/data.js；要跟 data.json 是同一份，新均線才畫得出來。"""
    js = DATA_JS.read_text(encoding="utf-8")
    prefix = "window.SITE_DATA = "
    assert js.startswith(prefix) and js.endswith(";\n")
    assert json.loads(js[len(prefix):-2]) == _site()


# ---------------- 以後重跑：scripts/trend_analyze.py ----------------
@pytest.mark.skipif(not (CACHE / "SOX_daily_2y.csv").exists(), reason="沒有 data/cache/trend 日線快取")
@pytest.mark.parametrize("name", ["SOX", "TWII"])
def test_trend_analyze_series_daily_outputs_sma60_sma240(name):
    """update_trend.py 以後也會輸出 sma60／sma240：用完整日線（含 1y 之前）算完再切片，跟 sma20/50/200 同一套。"""
    daily = T.load_csv(CACHE / f"{name}_daily_2y.csv")
    ix = T.analyze_one(name, CACHE)
    ch = ix["chart_daily_1y"]
    n = len(ch["dates"])
    assert list(ch)[:9] == ["dates", "open", "high", "low", "close", "volume", "sma20", "sma50", "sma200"]
    for f, w in NEW_MA:
        assert len(ch[f]) == n
        want = [T.r2(x) if pd.notna(x) else None for x in T.sma(daily["close"], w).tail(n)]
        assert ch[f] == want
        assert abs(ch[f][-1] - float(daily["close"].tail(w).mean())) <= 0.005 + 1e-9
    # 既有欄位與判定照舊
    for f in ("sma20", "sma50", "sma200"):
        assert {"value", "pct", "above"} <= set(ix["moving_averages"][f])
    assert ix["ma_alignment"] in (
        "收盤 > 20日 > 50日 > 200日（多頭排列）",
        "收盤 < 20日 < 50日 < 200日（空頭排列）",
        "均線未呈單向排列（糾纏或交叉後重整）",
    )


# ---------------- 首頁 ----------------
def test_home_legend_has_month_quarter_year_and_keeps_200():
    lg = _legend(_home())
    labels = [t.strip() for t in re.findall(r"<span>(?:<i[^>]*></i>)?([^<]+)</span>", lg)]
    for word in ("月線", "季線", "年線"):
        assert any(t.startswith(word) for t in labels), f"圖例缺 {word}：{labels}"
    assert any("200" in t for t in labels), "圖例要保留 200 日線（標題列「200日線下」才對得上圖）"
    assert not any(t in ("20", "50", "60", "240") for t in labels), f"圖例要寫文字，不要只寫數字：{labels}"
    assert not any(re.search(r"(?<!\d)50(?!\d)", t) for t in labels), "首頁不再畫 50 日線，圖例也不列"
    for word in ("升勢支撐", "降勢壓力", "下降直角三角", "籌碼分布"):
        assert word in lg


def test_home_legend_colors_match_drawn_lines():
    home = _home()
    js = _chart_js(home)
    m = re.search(r"var MA_COLOR = \{([^}]*)\};", js)
    assert m, "找不到 MA_COLOR"
    color = {k: v.lower() for k, v in re.findall(r'(sma\d+):"(#[0-9a-fA-F]{6})"', m.group(1))}
    assert set(color) == {"sma20", "sma60", "sma240", "sma200"}
    assert color["sma20"] == "#f2b552", "月線維持原本 20 日線的橘色"
    assert color["sma200"] == "#e8edf5", "200 日線維持淺色"
    assert len(set(color.values())) == 4, f"四條均線顏色要分得開：{color}"
    legend = {}
    for attrs, label in re.findall(r"<span><i([^>]*)></i>([^<]+)</span>", _legend(home)):
        c = re.search(r"border-color:(#[0-9a-fA-F]{6})", attrs)
        legend[label.strip()] = (c.group(1).lower() if c else None, 'class="d"' in attrs)
    pick = lambda word: next(v for k, v in legend.items() if k.startswith(word))
    assert pick("月線") == (color["sma20"], False)
    assert pick("季線") == (color["sma60"], False)
    assert pick("年線") == (color["sma240"], False), "年線是實線"
    assert pick("200") == (color["sma200"], True), "200 日線是虛線"


def test_home_chart_draws_sma60_sma240_and_keeps_200_dashed():
    draw = _func(_chart_js(_home()), "drawDaily")
    assert "lineOf(ch.sma20,MA_COLOR.sma20," in draw
    assert "lineOf(ch.sma60,MA_COLOR.sma60," in draw
    assert "lineOf(ch.sma240,MA_COLOR.sma240," in draw
    assert re.search(r"lineOf\(ch\.sma200,MA_COLOR\.sma200,'stroke-dasharray=", draw), "200 日線維持虛線"
    assert "lineOf(ch.sma50" not in draw, "首頁小圖不再畫 50 日線"
    # y 軸範圍把 20、60、240 與 200 都算進去
    yr = next(line for line in draw.splitlines() if "lo=Math.min(lo,v);hi=Math.max(hi,v);" in line)
    for f in ("sma20", "sma60", "sma240", "sma200"):
        assert f in yr, f"y 軸範圍沒算 {f}"
    # 舊資料沒有 sma60／sma240 時不能整張圖壞掉
    assert "if(!arr) return" in _func(draw, "lineOf")


def test_home_card_writes_ma_levels_between_chart_and_foot():
    js = _chart_js(_home())
    body = _func(js, "maLevels")
    for word in ("月線", "季線", "年線", "資料不足", "（上）", "（下）"):
        assert word in body
    assert "num(v, v>=1000?0:2)" in body, "數字格式跟圖軸一樣"
    assert 'toLocaleString("en-US"' in _func(js, "num")
    card = js[js.find("blk.innerHTML ="):js.find("host.appendChild(blk)")]
    chart_at = card.find("<div class=\"chart\"></div>")
    lv_at = card.find("maLevels(")
    foot_at = card.find("<div class=\"foot\">")
    assert 0 < chart_at < lv_at < foot_at, "點位文字要在圖下方、截至／詳情上方"
    top = card[card.find("<div class=\"top\">"):card.find("patternRow(ix)")]
    assert "maLevels" not in top and "月線" not in top, "點位不寫進標題列"


def test_home_ma_levels_css_wraps_on_narrow_screens():
    home = _home()
    css = home[home.find("<style>"):home.find("</style>")]
    rule = re.search(r"\.iblk \.malv\{([^}]*)\}", css)
    assert rule, "找不到 .malv 樣式"
    decl = rule.group(1).replace(" ", "")
    assert "flex-wrap:wrap" in decl and "nowrap" not in decl
    assert "font-size:12px" in decl and "color:var(--mute)" in decl and "tabular-nums" in decl
    assert "overflow-x" not in decl


def test_home_status_text_and_rules_unchanged():
    js = _chart_js(_home())
    pl = _func(js, "patternLabel")
    for s in ('"略低於200日線"', '"200日線下"', '"200日線上"', "Math.abs(m.pct) < 1",
              "ix.moving_averages && ix.moving_averages.sma200"):
        assert s in pl, f"patternLabel 少了 {s}"
    note = _func(js, "sma20Note")
    assert '"連續 "+n+" 日未站回 20 日線"' in note and "n >= 1" in note
    assert "下降直角三角" in _legend(_home())


def _node_ma_levels(charts: dict) -> dict:
    """用 node 跑首頁的 maLevels()（esc、num、MA_COLOR 都取自 home/index.html），回傳每張圖的點位文字。"""
    node = shutil.which("node")
    if not node:
        pytest.skip("本機沒有 node")
    js = _chart_js(_home())
    color = re.search(r"var MA_COLOR = \{[^}]*\};", js).group(0)
    code = "\n".join([_func(js, "esc"), _func(js, "num"), color, _func(js, "maLevels"),
                      "const CH = JSON.parse(require('fs').readFileSync(0, 'utf8'));",
                      "const out = {}; for (const k in CH) out[k] = maLevels(CH[k]);",
                      "process.stdout.write(JSON.stringify(out));"])
    res = subprocess.run([node, "-e", code], input=json.dumps(charts), capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def _items(html: str) -> list[str]:
    assert html.startswith('<p class="malv">') and html.endswith("</p>")
    return [re.sub(r"<[^>]+>", "", s) for s in re.findall(r"<span>(.*?)</span>", html)]


def test_home_ma_levels_text_from_data():
    charts = _charts()
    got = _node_ma_levels(charts)
    for k, ch in charts.items():
        last = ch["close"][-1]
        want = []
        for name, f in (("月線", "sma20"), ("季線", "sma60"), ("年線", "sma240")):
            v = ch[f][-1]
            pos = "上" if last > v else ("下" if last < v else "平")
            want.append(f"{name} {v:,.0f}（{pos}）")
        assert _items(got[k]) == want, k
    # SOX 截至 2026-11-27 的數字（使用者範例）：日後資料更新就略過這段
    sox = charts["SOX"]
    if sox["dates"][-1] == "2026-11-27":
        assert _items(got["SOX"]) == ["月線 9,733（下）", "季線 11,224（下）", "年線 10,388（下）"]


def test_home_ma_levels_text_missing_and_edge_values():
    base = {"close": [990.0, 1000.0], "sma20": [None, 1000.0], "sma240": [None, None]}
    got = _node_ma_levels({
        "missing": base,                                              # 沒有 sma60 鍵、sma240 全空
        "small": {"close": [10.0, 12.5], "sma20": [None, 12.3], "sma60": [None, 13.0], "sma240": [None, 12.5]},
        "short": {"close": [1.0, 2.0], "sma20": [2.0], "sma60": [None, 1.5], "sma240": [None, 1.0]},  # 長度不符當作沒有
        "empty": {"close": []},
    })
    assert _items(got["missing"]) == ["月線 1,000（平）", "季線 資料不足", "年線 資料不足"]
    assert _items(got["small"]) == ["月線 12.30（上）", "季線 13.00（下）", "年線 12.50（平）"]
    assert _items(got["short"]) == ["月線 資料不足", "季線 1.50（上）", "年線 1.00（上）"]
    assert got["empty"] == ""
