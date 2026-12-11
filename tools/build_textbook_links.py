"""從「臺灣手語教材-搜尋網」整理第 6–12 冊的詞條，產生 data/textbook_links.csv。

本站只有第 1–5 冊的影片與圖解。第 6–12 冊在取得授權前，只保存「詞、冊、單元、單元名稱、
官方教學影片連結（含秒數）」，句子查詞時點擊後到官方影片觀看，本站不下載也不保存影片。

用法（在網站資料夾執行）：
    python -I tools/build_textbook_links.py
"""
import csv
import html
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "textbook_links.csv"
LIST_URL = "https://tslcopus.deaf.com.tw/TSLVarcList.php?Sel_Vol={vol}&Sel_Unit=0&page={page}"
FIELDS = ["word", "book", "unit", "unit_name", "video_url", "list_url"]
ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
CELL = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.S)
HREF = re.compile(r'href="([^"]+)"')
ALLOWED_VIDEO = "https://drive.google.com/file/d/"


def fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "tsl-course-project-builder"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", errors="replace")


def text(cell: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", cell)).strip()


def parse(page_html: str) -> tuple[list[list[str]], int]:
    rows = []
    for row in ROW.findall(page_html):
        cells = CELL.findall(row)
        if len(cells) < 5 or not text(cells[0]).isdigit():
            continue
        link = HREF.search(cells[4])
        rows.append([text(c) for c in cells[:4]] + [html.unescape(link.group(1)) if link else ""])
    total = re.search(r"共\s*(\d+)\s*頁", page_html)
    return rows, int(total.group(1)) if total else 1


def build(volumes=range(6, 13)) -> list[dict]:
    result = []
    for vol in volumes:
        page, total = 1, 1
        while page <= total:
            url = LIST_URL.format(vol=vol, page=page)
            rows, total = parse(fetch(url))
            for book, unit, unit_name, word, video in rows:
                if not video.startswith(ALLOWED_VIDEO):  # 只接受官方 Google Drive 影片連結
                    continue
                result.append({"word": word, "book": book, "unit": unit, "unit_name": unit_name,
                               "video_url": video, "list_url": LIST_URL.format(vol=vol, page=page)})
            page += 1
            time.sleep(0.3)  # 放慢速度，避免對對方網站造成負擔
    return result


if __name__ == "__main__":
    rows = build()
    OUTPUT.parent.mkdir(exist_ok=True)
    with OUTPUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"寫入 {OUTPUT}：{len(rows)} 筆")
