"""掌心有語的 AI 模組：受控的中文文字分析，只回傳詞庫裡已有的詞。

兩個功能：
1. analyze_sentence()：把一句中文拆成手語詞（句子查詞）。
   - 斷詞：把「本站教材（第 1–5 冊）」「教材第 6–12 冊」「教育部常用手語辭典」合在一起做
     「正向最長比對」。同樣長度時依這個順序優先；第 1–5 冊連到本站詞彙頁，其他連到官方影片。
   - 句型提示：只用教材第 9–12 冊公布的 40 個句型（grammar_rules.json），例如「人＋做某事＋不」。
   - 查不到的片段：用字元相似度找教材裡相近的詞，當成「你是不是要找」。
   - 不生成任何手語描述；結果一律標示「待教師覆核」。
2. recommend_similar_vocabulary()：詞彙頁「同單元的其他詞」，規則式推薦。
"""
import csv
import json
import os
import re

# 中文常用的虛詞。教材沒有對應手勢，遇到時跳過並說明，不視為「查無此詞」。
FUNCTION_CHARS = set("的了嗎呢吧啊呀喔哦啦嘛和跟與及")
# 句子裡的標點與空白當作斷句界線。
SEPARATORS = re.compile(r"[\s，。！？、；：,.!?;:「」『』（）()…~～\"'“”‘’]+")
# 臺灣常見的另一種寫法 → 教材詞條。只對應到教材已有的詞，不新增手勢。
# 例如「熊貓」不加這條會被拆成「熊」＋「貓」，意思就錯了。
COMMON_VARIANTS = {"熊貓": "貓熊", "單車": "腳踏車", "姐": "姊姊", "妹": "妹妹"}
SENTENCE_LIMIT = 60
DICTIONARY_NAME = "教育部常用手語辭典"
SIGN_TYPES = ("word", "alias", "link", "dict")
# 第 6–12 冊裡的姓氏手語（王、林、丁、劉）單獨一個字，放進斷詞會把「樹林」的「林」誤判成姓氏，所以不比對
LINK_SKIP_WORDS = {"王", "林", "丁", "劉"}

MAX_GRAMMAR_HINTS = 2
REVIEW_LABEL = "待教師覆核"


def _clean_key(word: str) -> str:
    """把教材詞條轉成可比對的文字：去掉括號補充說明，例如「啃(竹子)」→「啃」。"""
    if "+" in word:  # 「樹+搖來搖去」這類組合動作不是單一個詞，不拿來比對句子
        return ""
    return re.sub(r"[（(][^）)]*[）)]", "", word).strip()


def load_dictionary(csv_path) -> list[dict]:
    """讀取 tools/build_moe_dictionary.py 產生的辭典詞表；檔案不存在時回傳空清單（只用教材）。"""
    try:
        with open(csv_path, encoding="utf-8", newline="") as handle:
            return [row for row in csv.DictReader(handle) if row.get("key") and row.get("video_url")]
    except FileNotFoundError:
        return []


def load_textbook_links(csv_path) -> list[dict]:
    """讀取 tools/build_textbook_links.py 產生的第 6–12 冊詞條；檔案不存在時回傳空清單。"""
    try:
        with open(csv_path, encoding="utf-8", newline="") as handle:
            return [row for row in csv.DictReader(handle) if row.get("word") and row.get("video_url")]
    except FileNotFoundError:
        return []


def _link_keys(word: str) -> list[str]:
    """「星期日、星期天」→ 兩個詞；「看(我)」「(動物)趴」→「看」「趴」。"""
    keys = []
    for part in word.split("、"):
        key = re.sub(r"[（(][^）)]*[）)]", "", part).strip()
        if key and key not in keys and key not in LINK_SKIP_WORDS:
            keys.append(key)
    return keys


def build_sentence_index(rows: list[dict], dictionary_rows: list[dict] | None = None,
                         grammar_rules: list[dict] | None = None, link_rows: list[dict] | None = None) -> dict:
    """建立斷詞用的詞典。一樣長的詞，優先順序：本站教材（第 1–5 冊）> 教材第 6–12 冊 > 教育部辭典。

    教材：比對字串 → 詞彙資料，優先順序是詞條本身 > 別名 > 去掉括號的詞條。
    第 6–12 冊：比對字串 → 這個詞在各冊的官方教學影片（本站沒有影片，只連結）。
    辭典：比對字串 → 同一個詞的所有詞義（不同影片）。
    """
    index: dict[str, tuple[int, dict]] = {}

    def add(key: str, row: dict, priority: int):
        if key and (key not in index or priority < index[key][0]):
            index[key] = (priority, row)

    by_word = {row.get("word", "").strip(): row for row in rows}
    for row in rows:
        add(row.get("word", "").strip(), row, 0)
        for alias in re.split(r"[;；、]", row.get("aliases", "")):
            add(alias.strip(), row, 1)
        add(_clean_key(row.get("word", "")), row, 2)
    for variant, word in COMMON_VARIANTS.items():
        if word in by_word:
            add(variant, by_word[word], 1)
    entries = {key: row for key, (_, row) in index.items()}
    links: dict[str, list[dict]] = {}
    for row in link_rows or []:
        for key in _link_keys(row["word"]):
            if key not in entries:
                links.setdefault(key, []).append(row)
    dictionary: dict[str, list[dict]] = {}
    for row in dictionary_rows or []:
        if row["key"] not in entries and row["key"] not in links:
            dictionary.setdefault(row["key"], []).append(row)
    max_len = max(map(len, list(entries) + list(links) + list(dictionary)), default=1)
    return {"entries": entries, "links": links, "dictionary": dictionary, "max_len": max_len, "rows": rows,
            "grammar": grammar_rules or []}


def _similar_words(index: dict, text: str, limit: int = 3) -> list[dict]:
    """找和查不到的片段最像的詞：共用的字越多、長度越接近，分數越高。

    兩個字以上的片段，要「互相包含」或「至少共用 2 個字」才算相近，避免「房間」配到「時間」。
    """
    if len(text) < 2:
        # 單一個字只推薦「以這個字開頭」的詞，例如「看」→「看到」；「在」不會配到「現在」
        return [row for row in index["rows"] if _clean_key(row.get("word", "")).startswith(text)
                and len(_clean_key(row.get("word", ""))) > 1][:limit]
    chars = set(text)
    scored = []
    for row in index["rows"]:
        word = _clean_key(row.get("word", "")) or row.get("word", "")
        shared = len(chars & set(word))
        contains = text in word or word in text
        if not contains and shared < 2:
            continue
        score = shared / len(chars | set(word))  # Jaccard 相似度
        if contains:
            score += 0.5
        scored.append((score, len(word), row))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [row for score, _, row in scored[:limit] if score >= 0.3]


def _segment(index: dict, chunk: str) -> list[dict]:
    """正向最長比對：從左到右，每次取三個詞庫裡最長的相符詞；一樣長時本站教材 > 第 6–12 冊 > 辭典。"""
    tokens, buffer, i = [], "", 0

    def flush():
        nonlocal buffer
        if buffer:
            tokens.append({"text": buffer, "type": "unknown", "suggestions": _similar_words(index, buffer)})
            buffer = ""

    while i < len(chunk):
        for size in range(min(index["max_len"], len(chunk) - i), 0, -1):
            piece = chunk[i:i + size]
            row = index["entries"].get(piece)
            if row:
                flush()
                kind = "word" if piece == row.get("word") else "alias"
                tokens.append({"text": piece, "type": kind, "item": row})
                i += size
                break
            textbook_videos = index.get("links", {}).get(piece)
            if textbook_videos:
                flush()
                tokens.append({"text": piece, "type": "link", "videos": textbook_videos})
                i += size
                break
            senses = index.get("dictionary", {}).get(piece)
            if senses:
                flush()
                tokens.append({"text": piece, "type": "dict", "senses": senses})
                i += size
                break
        else:
            char = chunk[i]
            if char in FUNCTION_CHARS:
                flush()
                tokens.append({"text": char, "type": "skip"})
            else:
                buffer += char
            i += 1
    flush()
    return tokens


def _sign_text(token: dict) -> str:
    return token["item"]["word"] if "item" in token else token["text"]


def load_grammar_rules(json_path) -> list[dict]:
    """讀取 grammar_rules.json（教材第 9–12 冊的 40 個句型）；檔案不存在時回傳空清單。"""
    try:
        with open(json_path, encoding="utf-8") as handle:
            return json.load(handle)["rules"]
    except FileNotFoundError:
        return []


def _signs(index: dict, text: str) -> list[str]:
    """把一段文字斷詞，只留下有手語的詞（教材詞用教材的寫法）。"""
    return [_sign_text(t) for t in _segment(index, text) if t["type"] in SIGN_TYPES]


def _reorder(index: dict, rule: dict, chunk: str) -> dict | None:
    """句型公式把某個詞放在句尾（例如「人＋做某事＋不」）時，算出參考語序。"""
    reorder = rule["reorder"]
    blocked = ("不是", "不會", "不對", "不管", "不成", "不見", "不用", "不好")
    for marker in reorder["marker"]:  # 長的先比，「不想」優先於「不」
        position = chunk.find(marker)
        while position != -1:
            if not any(chunk.startswith(word, position) for word in blocked):
                break
            position = chunk.find(marker, position + 1)
        if position == -1:
            continue
        before, after = chunk[:position], chunk[position + len(marker):]
        # 「不想」的「想」由句尾的「不」表達；「沒辦法」和「沒有辦法」是同一個詞，不算被併入
        rest = marker.replace(reorder["gloss"].rstrip("？"), "")
        absorbed = [rest] if rest and rest != marker else []
        for word in reorder.get("absorb", []):
            if word in after:
                after = after.replace(word, "")
                absorbed.append(word)
        before_signs, after_signs = _signs(index, before), _signs(index, after)
        needs_person = reorder.get("needs_person", True)  # 「做某事＋趕快！」這類命令句不需要「人」
        if after_signs and (before_signs or not needs_person):
            return {"sequence": before_signs + after_signs + [reorder["gloss"]], "absorbed": absorbed}
    return None


def _grammar_hints(index: dict, chunk: str) -> list[dict]:
    """找出句子可能用到的教材句型。

    有「reorder」的句型（句尾放「不、可以、沒有辦法…」）會算出參考語序；
    其他句型只提示公式與教材範例連結，不自行改寫語序。
    """
    matches = []
    for rule in index.get("grammar", []):
        hits = [word for word in rule["triggers"] if word in chunk]
        if not hits:
            continue
        hint = {"id": rule["id"], "meaning": rule["meaning"], "formula": rule["formula"], "url": rule["url"],
                "source": f"教材第 {rule['book']} 冊第 {rule['unit']} 單元句型 {rule['number']}",
                "trigger": max(hits, key=len), "sequence": [], "absorbed": []}
        if "reorder" in rule:
            result = _reorder(index, rule, chunk)
            if not result:  # 例如「不是、不會」不屬於「人＋做某事＋不」，就不提示
                continue
            hint.update(result)
        matches.append(hint)
    # 有參考語序的優先，其次是關鍵字越長（越明確）的句型
    matches.sort(key=lambda hint: (not hint["sequence"], -len(hint["trigger"])))
    return matches[:MAX_GRAMMAR_HINTS]


def analyze_sentence(index: dict, sentence: str) -> dict:
    """把一句中文拆成手語詞，回傳每個片段的結果、教材句型提示與統計。"""
    text = (sentence or "").strip()
    if not text:
        return {"ok": False, "error": "請輸入一句中文，例如「我和爸爸一起去公園」。"}
    if len(text) > SENTENCE_LIMIT:
        return {"ok": False, "error": f"句子請控制在 {SENTENCE_LIMIT} 個字以內。"}
    tokens, hints = [], []
    for chunk in SEPARATORS.split(text):
        if chunk:
            clause = _segment(index, chunk)
            tokens.extend(clause)
            hints.extend(_grammar_hints(index, chunk))
    found = [t for t in tokens if t["type"] in SIGN_TYPES]
    unknown = [t for t in tokens if t["type"] == "unknown"]
    content_chars = sum(len(t["text"]) for t in tokens if t["type"] != "skip")
    covered_chars = sum(len(t["text"]) for t in found)
    return {
        "ok": True,
        "sentence": text,
        "tokens": tokens,
        "found_count": len(found),
        "textbook_count": sum(t["type"] in ("word", "alias") for t in found),
        "link_count": sum(t["type"] == "link" for t in found),
        "dictionary_count": sum(t["type"] == "dict" for t in found),
        "grammar_hints": hints,
        "unknown_count": len(unknown),
        "coverage": round(covered_chars / content_chars * 100) if content_chars else 0,
        "label": "文字分析（詞庫斷詞＋教材句型）",
        "review_label": REVIEW_LABEL,
    }


def recommend_similar_vocabulary(rows: list[dict], seed: dict | None, limit: int = 5) -> dict:
    """推薦同單元（其次同分類）的詞，只取 CSV 裡已有的資料，不生成新內容。"""
    if not seed or not seed.get("id"):
        return {"items": [], "text": "查無資料", "label": "規則推薦", "review_label": REVIEW_LABEL}
    same_unit, same_category = [], []
    for row in rows:
        if row.get("id") == seed.get("id"):
            continue
        if row.get("book") == seed.get("book") and row.get("unit") == seed.get("unit"):
            same_unit.append(row)
        elif seed.get("category") and row.get("category") == seed.get("category"):
            same_category.append(row)
    recommendations = (same_unit + same_category)[:max(0, limit)]
    if not recommendations:
        return {"items": [], "text": "查無資料", "label": "規則推薦", "review_label": REVIEW_LABEL}
    words = "、".join(row.get("word", "") for row in recommendations)
    return {
        "items": recommendations,
        "text": f"依相同單元或詞彙分類推薦：{words}",
        "label": "規則推薦",
        "review_label": REVIEW_LABEL,
    }


def get_future_llm_api_key() -> str | None:
    """保留給日後串接 LLM 使用；金鑰只從環境變數讀取，不寫進程式。"""
    return os.getenv("LLM_API_KEY")
