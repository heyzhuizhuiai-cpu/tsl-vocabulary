"""把教育部常用手語辭典的匯出檔，整理成句子查詞用的精簡詞表 data/moe_dictionary.csv。

只保留「詞、分類、英文、打法數、官方影片連結、官方分類頁連結」，
不下載、不保存辭典的影片和圖片（辭典標示 All Rights Reserved，網站只連結到官方內容）。

用法（在網站資料夾執行）：
    python -I tools/build_moe_dictionary.py <moe_sign_language_vocabulary.csv> [取得日期 YYYY-MM-DD]
"""
import csv
import re
import sys
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "moe_dictionary.csv"
FIELDS = ["key", "word", "categories", "english", "is_common", "variant_count", "video_url", "source_url"]


def clean_key(word: str) -> str:
    """「敘述（陳述、說明）」→「敘述」；「算帳 II」→「算帳」。比對句子時用這個。"""
    word = re.sub(r"[（(].*", "", word)
    word = re.sub(r"\s+[IVX]+$", "", word.strip())
    return word.strip()


def youtube_id(row: dict) -> str:
    match = re.search(r"v=([\w-]+)", row.get("video_url", ""))
    return match.group(1) if match else row.get("youtube_key", "").split("?")[0].strip()


def build(source: Path) -> list[dict]:
    merged: "OrderedDict[tuple, dict]" = OrderedDict()
    with source.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            key, vid = clean_key(row["word"]), youtube_id(row)
            if not key or not vid:
                continue
            item = merged.setdefault((key, vid), {
                "key": key, "word": row["word"].strip(), "categories": [], "english": row["english"].strip(),
                "is_common": row["is_common"], "variant_count": row["variant_count"] or "1",
                "video_url": f"https://www.youtube.com/watch?v={vid}", "source_url": row["source_url"].strip()})
            if row["category"] not in item["categories"]:
                item["categories"].append(row["category"])
            if row["is_common"] == "1":
                item["is_common"] = "1"
    for item in merged.values():
        item["categories"] = " / ".join(item["categories"])
    return list(merged.values())


if __name__ == "__main__":
    rows = build(Path(sys.argv[1]))
    OUTPUT.parent.mkdir(exist_ok=True)
    with OUTPUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"寫入 {OUTPUT}：{len(rows)} 筆，{len({r['key'] for r in rows})} 個不同的詞")
