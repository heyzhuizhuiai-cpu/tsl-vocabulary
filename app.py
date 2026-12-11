import json
import os
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_from_directory, url_for

from ai_module import (DICTIONARY_NAME, SENTENCE_LIMIT, analyze_sentence, build_sentence_index, load_dictionary,
                       load_grammar_rules, load_textbook_links, recommend_similar_vocabulary)
from quiz import build_quiz, grade_answer, score_quiz
from vocabulary import QueryValidationError, VocabularyDataError, load_vocabulary, search_vocabulary, validate_query

BASE_DIR = Path(__file__).resolve().parent
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)

# 每次練習以獨立的 quiz_id 保存，多個分頁同時練習也不會互相覆蓋。
QUIZ_SESSIONS: "OrderedDict[str, dict]" = OrderedDict()
QUIZ_SESSION_LIMIT = 500
QUIZ_SESSION_TTL_SECONDS = 2 * 60 * 60
QUIZ_QUESTION_COUNT = 5
QUIZ_OPTION_COUNT = 4

try:
    VOCABULARY = load_vocabulary(BASE_DIR / "vocabulary.csv")
    DATA_ERROR = None
except VocabularyDataError as error:
    VOCABULARY, DATA_ERROR = [], str(error)

VOCABULARY_BY_ID = {row["id"]: row for row in VOCABULARY}


def _load_video_timing():
    """讀取每支影片示範者完整出現（start）與開始淡出（end）的秒數。

    影片是從整單元長片剪出來的，開頭約 1.6 秒示範者還沒出現、結尾會淡出；
    循環或重播時示範者消失又出現，看起來會閃。由 tools/analyze_video_timing.py 產生。
    """
    try:
        data = json.loads((BASE_DIR / "video_timing.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {key: value for key, value in data.items() if isinstance(value, dict)}


VIDEO_TIMING = _load_video_timing()


def video_timing(row):
    """回傳 {"start": 秒, "end": 秒 或 None}；沒有資料時從 0 播到結束。"""
    timing = VIDEO_TIMING.get(row["id"], {}) if row else {}
    return {"start": float(timing.get("start", 0)), "end": timing.get("end")}


def _number(value):
    return int(value) if str(value).isdigit() else 0


def build_chapters(rows):
    """依冊別、單元排序，回傳不重複的章節清單（含詞彙數）。"""
    chapters = {}
    for row in rows:
        key = (row["book"], row["unit"])
        if key not in chapters:
            chapters[key] = {"book": row["book"], "unit": row["unit"], "unit_name": row["unit_name"], "count": 0}
        chapters[key]["count"] += 1
    ordered = sorted(chapters.values(), key=lambda item: (_number(item["book"]), _number(item["unit"])))
    for index, chapter in enumerate(ordered, start=1):
        chapter["number"] = index
    return ordered


CHAPTERS = build_chapters(VOCABULARY)
BOOKS = sorted({row["book"] for row in VOCABULARY}, key=_number)


def media_url(row, field):
    """只在檔案確實存在時回傳媒體網址。"""
    path = row.get(field)
    if path and (BASE_DIR / path).is_file():
        return url_for("media", filename=path)
    return None


TAIWAN_TZ = timezone(timedelta(hours=8))


def daily_word(today=None):
    """依日期選出「今日一詞」：同一天所有人看到同一個詞，每天輪替，只選有影片的詞。"""
    rows = [row for row in VOCABULARY if media_url_exists(row, "video_path")]
    if not rows:
        return None
    today = today or datetime.now(TAIWAN_TZ).date()
    # 乘上與詞數互質的步長，讓相鄰日期不會剛好是同單元的下一個詞。
    step = 97 if len(rows) % 97 else 1
    return rows[(today.toordinal() * step) % len(rows)]


def unit_neighbors(item):
    """回傳同單元的上一個與下一個詞。"""
    words = [row for row in VOCABULARY if row["book"] == item["book"] and row["unit"] == item["unit"]]
    position = next(index for index, row in enumerate(words) if row["id"] == item["id"])
    previous_word = words[position - 1] if position > 0 else None
    next_word = words[position + 1] if position + 1 < len(words) else None
    return previous_word, next_word, position + 1, len(words)


# 教材圖解是把 PDF 頁面先轉成正方形圖再裁切，因此每張圖都被垂直壓扁。
# 與影片中同一張插圖比對（第 1–5 冊各取樣），實際高度約為檔案高度的 1.24 倍。
# 授權未確認前不修改圖檔，只在顯示時用 CSS 還原比例。
TEXTBOOK_IMAGE_STRETCH = 1.24


@lru_cache(maxsize=None)
def image_display_ratio(path):
    """回傳教材圖解還原後的寬高比（CSS aspect-ratio 字串）；讀不到時回傳 None。"""
    try:
        with open(BASE_DIR / path, "rb") as file:
            header = file.read(24)
    except (OSError, TypeError):
        return None
    if header[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    width, height = struct.unpack(">II", header[16:24])
    return f"{width} / {round(height * TEXTBOOK_IMAGE_STRETCH)}"


def _load_image_bounds():
    """每張圖解真正有內容的範圍 [左, 上, 右, 下]（0–1 的比例），由 tools/analyze_image_bounds.py 產生。"""
    try:
        data = json.loads((BASE_DIR / "image_bounds.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {key: value for key, value in data.items() if isinstance(value, list) and len(value) == 4}


IMAGE_BOUNDS = _load_image_bounds()


@lru_cache(maxsize=None)
def _png_size(path):
    try:
        with open(BASE_DIR / path, "rb") as file:
            header = file.read(24)
    except (OSError, TypeError):
        return None
    if header[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", header[16:24])


def image_crop_style(row):
    """圖解顯示用的 CSS 變數：只顯示有內容的範圍，並還原被壓扁的比例。

    圖檔邊緣常殘留裁切虛線、被切一半的標題色塊；不修改圖檔，只在顯示時裁掉。
    """
    size = _png_size(row.get("image_path")) if row else None
    if not size:
        return ""
    x0, y0, x1, y1 = IMAGE_BOUNDS.get(row["id"], [0, 0, 1, 1])
    width, height = size
    crop_w, crop_h = x1 - x0, y1 - y0
    ratio = (width * crop_w) / (height * crop_h * TEXTBOOK_IMAGE_STRETCH)
    return f"--r:{ratio:.4f};--x0:{x0};--y0:{y0};--cw:{crop_w:.4f};--ch:{crop_h:.4f}"


# 註冊成 Jinja 全域函式，_macros.html 匯入的巨集也能使用。
app.jinja_env.globals["image_ratio"] = image_display_ratio
app.jinja_env.globals["image_crop"] = image_crop_style
app.jinja_env.globals["video_timing"] = video_timing


@app.context_processor
def inject_globals():
    return {"total_count": len(VOCABULARY), "image_stretch": TEXTBOOK_IMAGE_STRETCH}


@app.get("/")
def index():
    query = request.args.get("q")
    selected_book = request.args.get("book", "")
    unit_param = request.args.get("unit", "")
    selected_unit = ""
    unit_format_valid = True
    if unit_param:
        parts = unit_param.split(":", 1)
        if len(parts) != 2:
            unit_format_valid = False
        else:
            unit_book, selected_unit = parts
            if selected_book and selected_book != unit_book:
                unit_format_valid = False
                selected_unit = ""  # 冊別和單元對不上時，下拉選單不要預選到別的單元
            else:
                selected_book = unit_book
    submitted = any(key in request.args for key in ("q", "book", "unit"))
    results, error_message = [], DATA_ERROR
    valid_book = not selected_book or selected_book in BOOKS
    valid_units = {(chapter["book"], chapter["unit"]) for chapter in CHAPTERS}
    valid_unit = unit_format_valid and (not selected_unit or (selected_book, selected_unit) in valid_units)
    if submitted and not unit_format_valid:
        error_message = "單元選擇格式錯誤，請重新選擇教材單元。"
    elif submitted and not valid_book:
        error_message = "找不到這個冊別，請從清單選擇教材中的冊別。"
    elif submitted and not valid_unit:
        error_message = "找不到這個單元，請重新選擇冊別與單元。"
    elif not DATA_ERROR and submitted:
        try:
            if "q" in request.args:
                query = validate_query(query)
                results = search_vocabulary(VOCABULARY, query)
            else:
                results = VOCABULARY[:]
            if selected_book:
                results = [row for row in results if row["book"] == selected_book]
            if selected_unit:
                results = [row for row in results if row["book"] == selected_book and row["unit"] == selected_unit]
        except QueryValidationError as error:
            error_message = str(error)
    return render_template("index.html", query=query or "", submitted=submitted,
                           results=results, error_message=error_message,
                           books=BOOKS, chapters=CHAPTERS, selected_book=selected_book,
                           selected_unit=selected_unit, daily=daily_word(),
                           first_chapter=CHAPTERS[0] if CHAPTERS else None)


@app.get("/unit/<book>/<unit>")
def unit_page(book, unit):
    chapter = next((item for item in CHAPTERS if item["book"] == book and item["unit"] == unit), None)
    if not chapter:
        abort(404, description="找不到這個單元，請返回首頁選擇教材中的單元。")
    words = [row for row in VOCABULARY if row["book"] == book and row["unit"] == unit]
    position = CHAPTERS.index(chapter)
    previous_chapter = CHAPTERS[position - 1] if position > 0 else None
    next_chapter = CHAPTERS[position + 1] if position + 1 < len(CHAPTERS) else None
    return render_template("unit.html", words=words, chapter=chapter,
                           previous_chapter=previous_chapter, next_chapter=next_chapter)


@app.get("/vocabulary/<vocabulary_id>")
def vocabulary_detail(vocabulary_id):
    if DATA_ERROR:
        return render_template("error.html", title="詞彙資料暫不可用", message=DATA_ERROR), 503
    item = VOCABULARY_BY_ID.get(vocabulary_id)
    if item is None:
        abort(404, description="找不到這筆詞彙資料，請返回查詢頁重新搜尋。")
    previous_word, next_word, position, unit_total = unit_neighbors(item)
    chapter = next(chapter for chapter in CHAPTERS if chapter["book"] == item["book"] and chapter["unit"] == item["unit"])
    related = recommend_similar_vocabulary(VOCABULARY, item, limit=8)["items"]
    return render_template("detail.html", item=item, chapter=chapter, related=related,
                           previous_word=previous_word, next_word=next_word,
                           position=position, unit_total=unit_total)


def _quiz_rows():
    """Only include quiz answers with at least one media file currently available."""
    return [row for row in VOCABULARY if media_url_exists(row, "image_path") or media_url_exists(row, "video_path")]


def media_url_exists(row, field):
    path = row.get(field)
    return bool(path and (BASE_DIR / path).is_file())


def _prune_quiz_sessions():
    """移除過期練習並限制數量，避免伺服器記憶體持續增加。"""
    now = time.time()
    for quiz_id in [key for key, value in QUIZ_SESSIONS.items() if now - value["created"] > QUIZ_SESSION_TTL_SECONDS]:
        QUIZ_SESSIONS.pop(quiz_id, None)
    while len(QUIZ_SESSIONS) >= QUIZ_SESSION_LIMIT:
        QUIZ_SESSIONS.popitem(last=False)


def _get_quiz_state(payload):
    quiz_id = payload.get("quiz_id")
    if not isinstance(quiz_id, str):
        return None, None
    return quiz_id, QUIZ_SESSIONS.get(quiz_id)


# 教育部常用手語辭典的精簡詞表（只有詞、分類與官方連結，不含影片檔）。由 tools/build_moe_dictionary.py 產生。
DICTIONARY = load_dictionary(BASE_DIR / "data" / "moe_dictionary.csv")
# 教材第 9–12 冊的 40 個句型（來源：臺灣手語教材-搜尋網 句型列表）。
GRAMMAR_RULES = load_grammar_rules(BASE_DIR / "grammar_rules.json")
# 教材第 6–12 冊的詞條與官方教學影片連結（本站不保存影片）。由 tools/build_textbook_links.py 產生。
TEXTBOOK_LINKS = load_textbook_links(BASE_DIR / "data" / "textbook_links.csv")
SENTENCE_INDEX = build_sentence_index(VOCABULARY, DICTIONARY, GRAMMAR_RULES, TEXTBOOK_LINKS)
SENTENCE_EXAMPLES = ["我和爸爸一起去公園", "明天下雨，我們不去動物園", "老師早安", "你幾點放學？"]


@app.get("/sentence")
def sentence_page():
    """句子查詞：把一句中文拆成教材收錄的手語詞。"""
    sentence = request.args.get("s")
    result = analyze_sentence(SENTENCE_INDEX, sentence) if sentence is not None else None
    status = 400 if result and not result["ok"] else 200
    return render_template("sentence.html", sentence=sentence, result=result, examples=SENTENCE_EXAMPLES,
                           limit=SENTENCE_LIMIT, word_count=len(VOCABULARY),
                           dictionary_count=len({row["key"] for row in DICTIONARY}), dictionary_name=DICTIONARY_NAME,
                           link_count=len(TEXTBOOK_LINKS)), status


@app.get("/api/sentence")
def sentence_api():
    """同上，回傳 JSON，方便測試與日後串接。"""
    result = analyze_sentence(SENTENCE_INDEX, request.args.get("s", ""))
    if not result["ok"]:
        return jsonify(result), 400
    tokens = []
    for token in result["tokens"]:
        entry = {"text": token["text"], "type": token["type"]}
        if "item" in token:
            entry.update(id=token["item"]["id"], word=token["item"]["word"],
                         url=url_for("vocabulary_detail", vocabulary_id=token["item"]["id"]))
        if "videos" in token:
            entry["videos"] = [{"word": row["word"], "book": int(row["book"]), "unit": int(row["unit"]),
                                "unit_name": row["unit_name"], "video_url": row["video_url"]} for row in token["videos"]]
        if "senses" in token:
            entry["senses"] = [{"word": row["word"], "categories": row["categories"], "video_url": row["video_url"],
                                "source_url": row["source_url"], "variant_count": int(row["variant_count"] or 1)}
                               for row in token["senses"]]
        if token.get("suggestions"):
            entry["suggestions"] = [{"id": row["id"], "word": row["word"]} for row in token["suggestions"]]
        tokens.append(entry)
    return jsonify({**result, "tokens": tokens})


@app.get("/quiz")
def quiz_page():
    return render_template("quiz.html")


@app.post("/api/quiz/start")
def quiz_start():
    payload = request.get_json(silent=True) or {}
    pool = _quiz_rows()
    mode = "daily"
    requested_ids = payload.get("word_ids")
    if isinstance(requested_ids, list) and requested_ids:
        wanted = {str(value) for value in requested_ids[:200]}
        review_pool = [row for row in pool if row["id"] in wanted]
        if review_pool:
            pool, mode = review_pool, "review"
    try:
        # 正解從 pool 抽出，干擾選項仍從全部詞彙挑選，才有足夠的選項。
        generated = build_quiz(pool, question_count=QUIZ_QUESTION_COUNT, option_count=QUIZ_OPTION_COUNT,
                               option_rows=VOCABULARY)
    except (ValueError, TypeError) as error:
        return jsonify({"error": str(error) or "目前無法建立練習，請稍後再試。"}), 400
    questions = generated["questions"]
    if not questions:
        return jsonify({"quiz_id": None, "questions": [], "mode": mode, "requested": QUIZ_QUESTION_COUNT,
                        "available": 0, "shortage": True})
    _prune_quiz_sessions()
    quiz_id = secrets.token_urlsafe(24)
    QUIZ_SESSIONS[quiz_id] = {"questions": questions, "answers": [None] * len(questions), "created": time.time()}
    public_questions = []
    for question in questions:
        row = VOCABULARY_BY_ID[question["word_id"]]
        # 題目只提供影片與選項；含有答案文字的教材圖片在作答後才回傳。
        public_questions.append({
            "video_url": media_url(row, "video_path"),
            "video_start": video_timing(row)["start"],
            "video_end": video_timing(row)["end"],
            "image_url": None if media_url(row, "video_path") else media_url(row, "image_path"),
            "image_crop": image_crop_style(row),
            "options": question["options"],
        })
    return jsonify({"quiz_id": quiz_id, "questions": public_questions, "mode": mode,
                    "requested": QUIZ_QUESTION_COUNT, "available": len(public_questions),
                    "shortage": generated["shortage"]})


@app.post("/api/quiz/answer")
def quiz_answer():
    payload = request.get_json(silent=True) or {}
    quiz_id, state = _get_quiz_state(payload)
    if not state:
        return jsonify({"error": "練習已失效，請重新開始。"}), 400
    try:
        index = int(payload.get("index"))
    except (TypeError, ValueError):
        return jsonify({"error": "練習資料格式錯誤，請重新開始。"}), 400
    questions, answers = state["questions"], state["answers"]
    if index < 0 or index >= len(questions):
        return jsonify({"error": "找不到這個練習題目，請重新開始。"}), 400
    if any(answer is None for answer in answers[:index]):
        return jsonify({"error": "請依序作答。"}), 400
    selected_id = payload.get("selected_id")
    question = questions[index]
    if answers[index] is None:
        result = grade_answer(question, selected_id)
        if not result["selected_valid"]:
            return jsonify({"error": "請從選項中選擇一個詞彙。"}), 400
        answers[index] = selected_id
    else:
        # 重複送出時不覆蓋第一次的作答，回傳原本的結果。
        result = grade_answer(question, answers[index])
    row = VOCABULARY_BY_ID[question["word_id"]]
    return jsonify({
        "correct": result["correct"],
        "selected_id": answers[index],
        "correct_id": row["id"],
        "word": row["word"],
        "description": row["description"],
        "image_url": media_url(row, "image_path"),
        "image_crop": image_crop_style(row),
        "video_url": media_url(row, "video_path"),
        "detail_url": url_for("vocabulary_detail", vocabulary_id=row["id"]),
    })


@app.post("/api/quiz/finish")
def quiz_finish():
    payload = request.get_json(silent=True) or {}
    quiz_id, state = _get_quiz_state(payload)
    if not state:
        return jsonify({"error": "練習已失效，請重新開始。"}), 400
    if any(answer is None for answer in state["answers"]):
        return jsonify({"error": "還有題目尚未作答。"}), 400
    result = score_quiz(state["questions"], state["answers"])
    result["pending_review"] = [
        {"id": word_id, "word": VOCABULARY_BY_ID[word_id]["word"]}
        for word_id in result["missed_ids"]
        if word_id in VOCABULARY_BY_ID
    ]
    QUIZ_SESSIONS.pop(quiz_id, None)
    return jsonify(result)


@app.get("/favicon.ico")
def favicon():
    # 部分瀏覽器會直接要求網站根目錄的 /favicon.ico。
    return send_from_directory(BASE_DIR / "static" / "brand", "favicon.ico", mimetype="image/vnd.microsoft.icon")


# 媒體檔會被瀏覽器快取 7 天。影片或圖片檔內容更新時改這個版本號，網址跟著變，瀏覽器就會重新下載。
MEDIA_VERSION = "2026-12-11b"


@app.url_defaults
def add_media_version(endpoint, values):
    if endpoint == "media":
        values.setdefault("v", MEDIA_VERSION)


@app.get("/media/<path:filename>")
def media(filename):
    # 只能讀 videos/ 與 images/ 裡的檔案。先把路徑解析成實際位置再檢查，
    # 避免 videos/../app.py 這類網址跳出資料夾、讀到程式碼或設定檔。
    normalized = filename.replace("\\", "/")
    target = (BASE_DIR / normalized).resolve()
    allowed = [(BASE_DIR / folder).resolve() for folder in ("videos", "images")]
    if not any(target.is_relative_to(folder) for folder in allowed) or not target.is_file():
        abort(404)
    response = send_from_directory(BASE_DIR, target.relative_to(BASE_DIR.resolve()).as_posix(), conditional=True)
    response.cache_control.public = True
    response.cache_control.max_age = 7 * 24 * 60 * 60
    return response


@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", title="找不到內容",
                           message=getattr(error, "description", "找不到這個頁面，請返回查詢頁。")), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
