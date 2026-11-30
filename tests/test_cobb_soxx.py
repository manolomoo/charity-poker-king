"""SOXX 回撤與費半大空頭頁：數字必須維持原表，頁面不再寫成轉載。不碰燈號規則 v3.0。"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "trend" / "cobb-2026-11-30"
HTML = (DIR / "index.html").read_text(encoding="utf-8")
HOME = (ROOT / "home" / "index.html").read_text(encoding="utf-8")


def _row_values(html: str, first_cell: str) -> list[str]:
    m = re.search(rf"<tr>\s*((?:<td[^>]*>{re.escape(first_cell)}</td>\s*)+(?:<td[^>]*>.*?</td>\s*)*)</tr>", html)
    assert m, first_cell
    return re.findall(r"<td[^>]*>(.*?)</td>", m.group(0))


def test_image_files_kept_but_not_shown():
    expected = {"img_1.jpg": 74927, "img_2.jpg": 88103, "img_3.jpg": 63172, "img_4.jpg": 76507}
    for name, size in expected.items():
        p = DIR / name
        assert p.is_file(), name
        assert p.stat().st_size == size, (name, p.stat().st_size)
    assert "<img" not in HTML and "<figure" not in HTML
    assert "src=\"./img_" not in HTML


def test_no_cobb_attribution_on_this_page():
    lowered = HTML.lower()
    assert "cobb" not in lowered
    assert "telegram" not in lowered
    assert "轉載" not in HTML
    assert "本站備註" not in HTML and "編者註" not in HTML
    assert "<title>慈善撲克王｜SOXX 回撤與費半大空頭</title>" in HTML
    assert "<h1>SOXX 回撤與費半大空頭</h1>" in HTML
    assert "本站整理的 SOXX／費半回撤統計" in HTML
    assert "慈善撲克王" in HTML
    assert "--bg:#0f1724" in HTML
    assert 'lang="zh-Hant-TW"' in HTML


def test_soxx_table_cells_unchanged():
    assert "2001年7月" in HTML and "2026年10月底" in HTML
    assert "12個月" in HTML
    for col in ("回撤進場", "歷史事件數", "3個月報酬中位數", "12個月報酬中位數", "額外跌幅中位數"):
        assert f"<th>{col}</th>" in HTML
    rows = [
        ("-20%", "6", "+3.0%", "+14.3%", "-14.8%"),
        ("-25%", "6", "+11.3%", "+15.4%", "-9.9%"),
        ("-30%", "4", "-10.1%", "+22.7%", "-18.5%"),
        ("-35%", "3", "-11.8%", "+16.6%", "-28.7%"),
        ("-40%", "3", "-11.8%", "+23.2%", "-18.9%"),
    ]
    for cells in rows:
        assert _row_values(HTML, cells[0]) == list(cells)


def test_body_numbers_and_polished_copy():
    assert "跌得愈深，不代表進場之後的風險愈低 →很重要" in HTML
    assert "進場後的" in HTML or "進場後「前三個月」" in HTML
    assert "進場後得" not in HTML
    assert "23.2%" in HTML and "-11.8%" in HTML
    assert "近兩成" in HTML and "20%以上" in HTML
    assert "少年假股神、真韭菜" in HTML
    assert "2027 Q1" in HTML
    assert "膝蓋" in HTML and "兩黨" in HTML and "一郎" in HTML
    assert "股市Q1是會有多平靜？" in HTML
    assert "291 天" in HTML and "414 天" in HTML and "156 天" in HTML
    assert "2027 年 4/9 日" in HTML
    assert "4/ 9" not in HTML
    assert "會到是" not in HTML


def test_sox_table_cells_unchanged():
    assert "費半五次跌逾四成" in HTML
    rows = [
        ("1995～96", "-52.3%", "317 天", "-20.5%", "+52.8%", "+110.7%"),
        ("1997～98", "-53.0%", "414 天", "-21.6%", "+169.8%", "+190.9%"),
        ("2000～02", "-83.9%", "943 天", "-73.2%", "-39.6%", "-33.1%"),
        ("2007～08", "-68.7%", "492 天", "-47.8%", "+0.8%", "+6.4%"),
        ("2021～22", "-46.5%", "291 天", "-10.8%", "+39.7%", "+161.9%"),
    ]
    for cells in rows:
        assert _row_values(HTML, cells[0]) == list(cells)


def test_6885_is_sox_not_spx():
    assert "費半（SOX）會到 6885 點" in HTML
    assert "大盤SPX" not in HTML and "SPX會到" not in HTML
    assert HTML.count("6885") == 1
    assert "21.6%" in HTML


def test_home_links_to_page():
    assert "./trend/cobb-2026-11-30/" in HOME
    assert ">SOXX 回撤</a>" in HOME
    assert "Cobb：SOXX 回撤" not in HOME
    # 全站 credit 這次不改
    assert "本站內容99%竊取自我大哥Cobb" in HOME


def test_page_has_standard_nav_and_is_readable():
    assert 'href="../../"' in HTML and ">首頁</a>" in HTML
    assert 'href="../"' in HTML
    assert "overflow-x:auto" in HTML
    assert "非投資建議" in HTML
    assert "過去績效不代表未來" in HTML
    assert "font-size:17px" in HTML  # 內文只比原版 15px 略大
    assert "data-label" not in HTML  # 維持原表格，不用卡片列


def test_cross_link_to_drawdowns():
    assert 'href="../drawdowns/index.html#SOX"' in HTML
    assert "要對照本站費半（SOX）的歷史跌幅，請看" in HTML
