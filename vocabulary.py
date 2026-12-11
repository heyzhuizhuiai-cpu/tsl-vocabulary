"""CSV vocabulary helpers using only the Python standard library."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, Iterable, List, Optional

REQUIRED_COLUMNS = {"id", "word", "description", "video_path", "video_source", "verification_status"}
SEARCH_COLUMNS = ("word", "aliases")


class VocabularyDataError(ValueError):
    """Vocabulary file is missing or structurally invalid."""


class QueryValidationError(ValueError):
    """Search query is empty or malformed."""


def load_vocabulary(csv_path: str | Path) -> List[Dict[str, str]]:
    """Load the supplied CSV without rewriting its vocabulary or descriptions."""
    path = Path(csv_path)
    if not path.is_file():
        raise VocabularyDataError("找不到詞彙資料檔，請確認 vocabulary.csv 存在。")
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, strict=True)
            missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
            if missing:
                raise VocabularyDataError("詞彙資料欄位不完整：" + ", ".join(sorted(missing)))
            rows: List[Dict[str, str]] = []
            seen_ids = set()
            for line_number, row in enumerate(reader, start=2):
                if None in row or any(value is None for value in row.values()):
                    raise VocabularyDataError(f"第 {line_number} 列欄位數量不正確，請檢查 CSV 格式。")
                if not any((value or "").strip() for value in row.values()):
                    continue
                row = {key: (value or "") for key, value in row.items()}
                if not row["id"].strip() or not row["word"].strip():
                    raise VocabularyDataError(f"第 {line_number} 列缺少詞彙 ID 或詞目，請檢查 CSV 格式。")
                if row["id"] in seen_ids:
                    raise VocabularyDataError(f"第 {line_number} 列的詞彙 ID 重複，請檢查 CSV 格式。")
                seen_ids.add(row["id"])
                rows.append(row)
            return rows
    except UnicodeDecodeError as exc:
        raise VocabularyDataError("詞彙資料不是有效的 UTF-8 CSV。") from exc
    except csv.Error as exc:
        raise VocabularyDataError("詞彙資料格式錯誤，請檢查 CSV 引號與分隔符號。") from exc


def validate_query(query: Optional[str], max_length: int = 100) -> str:
    """Trim and validate user input, returning a safe query string."""
    if not isinstance(query, str) or not query.strip():
        raise QueryValidationError("請輸入詞彙、別名或關鍵字後再查詢。")
    cleaned = query.strip()
    if len(cleaned) > max_length:
        raise QueryValidationError(f"查詢內容請控制在 {max_length} 個字以內。")
    if any(ord(char) < 32 and char not in "\t" for char in cleaned):
        raise QueryValidationError("查詢內容含有不支援的控制字元，請重新輸入。")
    return cleaned


def search_vocabulary(rows: Iterable[Dict[str, str]], query: str) -> List[Dict[str, str]]:
    """Search only the supplied word and aliases fields.

    Results are ranked: exact word, word prefix, word contains, then alias match,
    so typing 「好」 shows 「好」 before 「你好」 or 「好吃」.
    """
    term = validate_query(query).casefold()
    ranked = []
    for order, row in enumerate(rows):
        word = row.get("word", "").casefold()
        aliases = [alias.strip().casefold() for alias in row.get("aliases", "").replace("、", ",").replace("/", ",").split(",") if alias.strip()]
        if word == term:
            rank = 0
        elif term in aliases:
            rank = 1
        elif word.startswith(term):
            rank = 2
        elif term in word:
            rank = 3
        elif term in row.get("aliases", "").casefold():
            rank = 4
        else:
            continue
        ranked.append((rank, order, row))
    return [row for _, _, row in sorted(ranked, key=lambda item: (item[0], item[1]))]


def get_vocabulary_by_id(rows: Iterable[Dict[str, str]], vocabulary_id: str) -> Optional[Dict[str, str]]:
    """Look up one provided vocabulary row by ID."""
    wanted = (vocabulary_id or "").strip()
    if not wanted:
        return None
    return next((row for row in rows if row.get("id") == wanted), None)
