"""Cobb 2026-11-30 SOXX 回撤轉載頁：數字與原文須與原圖一致。不碰燈號規則 v3.0。"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "trend" / "cobb-2026-11-30"
HTML = (DIR / "index.html").read_text(encoding="utf-8")
HOME = (ROOT / "home" / "index.html").read_text(encoding="utf-8")

def test_original_images_present_and_unchanged():
    # 檔案大小對應轉發進來的原圖，避免壓縮或改圖
    expected = {
        "img_1.jpg": 74927,
        "img_2.jpg": 88103,
        "img_3.jpg": 63172,
        "img_4.jpg": 76507,
    }
    for name, size in expected.items():
        p = DIR / name
        assert p.is_file(), name
        assert p.stat().st_size == size, (name, p.stat().st_size)
        assert f"./img_{name[4]}" in HTML or f"./{name}" in HTML
    assert 'src="./img_1.jpg"' in HTML
    assert 'src="./img_2.jpg"' in HTML
    assert 'src="./img_3.jpg"' in HTML
    assert 'src="./img_4.jpg"' in HTML


def test_attribution_and_no_invented_numbers():
    assert "轉載自 Cobb 的 Telegram 訊息，2026-11-30 00:18–00:26（台北時間）。數字照原文轉錄，本站未另行計算。" in HTML
    assert "本站備註" not in HTML
    assert "慈善撲克王" in HTML
    assert "--bg:#0f1724" in HTML
    assert 'lang="zh-Hant-TW"' in HTML


def test_img1_table_cells():
    # 歷史SOXX 回撤程度與進場績效，逐格對原圖
    assert "先看這一組統計數據：" in HTML
    assert "把 SOXX 從2001年7月成立以來至2026年10月底的歷史月度總報酬資料拿來回測，分析當半導體板塊從過去12個月的月末高點下跌20%、25%、30%、35%及40%時，長線投資人進場之後的報酬及額外下跌幅度，結果如下：" in HTML
    assert "歷史SOXX 回撤程度與進場績效" in HTML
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
        needle = "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
        assert needle in HTML, needle


def test_img2_paragraphs_verbatim():
    assert "跌得愈深，不代表進場之後的風險愈低 →很重要" in HTML
    assert "人眼只看得到現在，看不到未來，人腦想的是：哇賽，跌這麼多應該安全了吧？" in HTML
    assert "但這誰跟你講的？誰說的？你的人腦就很好騙？所以華爾街專門針對Bug來收割散戶。" in HTML
    assert "當 SOXX 的回撤達到40%以上時，歷史上進場後12個月的報酬中位數雖然是23.2%，但是進場後得「前三個月」的報酬中位數是-11.8%。那時候買的人會很迷惘，失去希望，在未來一年當中，也還可能從你的買進成本再往下跌近兩成，也就是最多還可能跌超過20%以上。" in HTML
    assert "即便你長線方向看對了，進場的價格與資金配置不對，中間還是可能被市場抬出去，特別是那些愛抄底的「少年假股神、真韭菜」的那堆。" in HTML
    assert "這也是機構在做長線資產配置時，除了看報酬率之外，非常重視整個投資過程中，資產組合所承受的風險。" in HTML


def test_img3_table_cells():
    assert "從量化數據來看，歷史上費半五次跌逾四成的大空頭之後報酬" in HTML
    rows = [
        ("1995～96", "-52.3%", "317 天", "-20.5%", "+52.8%", "+110.7%"),
        ("1997～98", "-53.0%", "414 天", "-21.6%", "+169.8%", "+190.9%"),
        ("2000～02", "-83.9%", "943 天", "-73.2%", "-39.6%", "-33.1%"),
        ("2007～08", "-68.7%", "492 天", "-47.8%", "+0.8%", "+6.4%"),
        ("2021～22", "-46.5%", "291 天", "-10.8%", "+39.7%", "+161.9%"),
    ]
    for cells in rows:
        needle = "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
        assert needle in HTML, needle
    assert "跌破 40% 線" in HTML
    assert "1 年" in HTML and "3 年" in HTML


def test_img4_paragraphs_verbatim_including_political():
    assert "一、如果跌破40%後，這條線在歷史上很少是地板：" in HTML
    assert "五次全部在跌破 40% 線之後又跌了 10% 以上，四次又跌了 20% 以上，再跌幅度的中位數是 21.6%，如果用機械式白痴法套到這一輪，大盤SPX會到是 6885 點。" in HTML
    assert "二、時間應該還沒走完：" in HTML
    assert "跌超過四成的空頭，從高點到低點最短也要 291 天（就是2022 年那一次），如果套到本輪週期，會到2027 年 4/ 9 日。" in HTML
    assert "中位數是 414 天，套到本輪是 2027 年 8 月。這一輪到 11 月 25 日才走了 156 天。" in HTML
    assert "這也是為什麼一直強調2027 Q1最危險，如果不知道量化統計的人用「膝蓋」想也猜得到，Q1兩黨在那邊政治上惡鬥，還有一個一郎在那邊亂搞，隨便用膝蓋想，股市Q1是會有多平靜？" in HTML
    # 不要「糾正」原文用詞
    assert "會到是 6885 點" in HTML
    assert "4/ 9 日" in HTML


def test_home_links_to_page():
    assert "./trend/cobb-2026-11-30/" in HOME
    assert "Cobb：SOXX 回撤" in HOME


def test_page_has_standard_nav_and_is_readable():
    assert 'href="../../"' in HTML and ">首頁</a>" in HTML
    assert 'href="../"' in HTML
    assert "overflow-x:auto" in HTML
    assert "非投資建議" in HTML


def test_cross_link_to_drawdowns():
    assert 'href="../drawdowns/index.html#SOX"' in HTML
    assert "要對照本站費半（SOX）的歷史跌幅，請看" in HTML
    assert "編者註" not in HTML and "本站備註" not in HTML
    # 原文 6885 仍在 Cobb 轉錄裡，但沒有另加勘誤
    assert HTML.count("6885") == HTML.count("大盤SPX會到是 6885 點")
