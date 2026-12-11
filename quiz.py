"""Database-only quiz generation and scoring helpers (Colab-friendly)."""
from __future__ import annotations

import random
from typing import Dict, Iterable, List, Optional, Sequence

from ai_module import recommend_similar_vocabulary


def build_quiz(
    rows: Iterable[Dict[str, str]],
    question_count: int = 5,
    option_count: int = 4,
    seed: Optional[int] = None,
    option_rows: Optional[Iterable[Dict[str, str]]] = None,
) -> dict:
    """Sample media-backed questions and database-only answer options.

    ``rows`` must contain the supplied vocabulary CSV rows. Answers are drawn
    from ``rows``; distractors come from ``option_rows`` (defaults to ``rows``),
    so a small review pool still gets enough options. This function never
    creates vocabulary: every question answer and option references a row ID.
    """
    if not isinstance(question_count, int) or question_count < 1:
        raise ValueError("題數必須是大於零的整數。")
    if not isinstance(option_count, int) or option_count < 2:
        raise ValueError("每題至少需要兩個選項。")
    answer_rows = [row for row in rows if row.get("id") and row.get("word")]
    source_rows = answer_rows if option_rows is None else [row for row in option_rows if row.get("id") and row.get("word")]
    eligible = [row for row in answer_rows if row.get("image_path") or row.get("video_path")]
    rng = random.Random(seed)
    selected_rows = rng.sample(eligible, min(question_count, len(eligible)))
    questions = []

    for row in selected_rows:
        related = recommend_similar_vocabulary(source_rows, row, limit=len(source_rows)).get("items", [])
        same_unit = [item for item in related if item.get("book") == row.get("book") and item.get("unit") == row.get("unit")]
        rng.shuffle(same_unit)
        related = same_unit
        seen_words = {row["word"]}
        distractors = []
        # 先用同單元詞彙當干擾項（較有鑑別度），不足再從其他詞彙隨機補；同字詞不重複出現。
        fallback = [candidate for candidate in source_rows if candidate.get("id") != row["id"]]
        rng.shuffle(fallback)
        for candidate in list(related) + fallback:
            if len(distractors) >= option_count - 1:
                break
            if candidate.get("id") and candidate.get("word") not in seen_words:
                distractors.append(candidate)
                seen_words.add(candidate["word"])
        options = [{"id": row["id"], "word": row["word"]}]
        options.extend({"id": candidate["id"], "word": candidate["word"]} for candidate in distractors)
        rng.shuffle(options)
        questions.append({"word_id": row["id"], "answer_id": row["id"], "options": options})

    return {
        "questions": questions,
        "requested_count": question_count,
        "shortage": len(questions) < question_count,
    }


def grade_answer(question: Dict, selected_id: Optional[str]) -> dict:
    """Grade one choice and return the correct database word ID."""
    answer_id = question.get("answer_id")
    option_ids = {option.get("id") for option in question.get("options", [])}
    valid = selected_id in option_ids
    return {
        "correct": bool(valid and selected_id == answer_id),
        "selected_valid": valid,
        "correct_id": answer_id,
    }


def score_quiz(questions: Sequence[Dict], answers: Sequence[Optional[str]]) -> dict:
    """Calculate a complete quiz score and list unanswered/incorrect word IDs."""
    correct = 0
    missed_ids = []
    for index, question in enumerate(questions):
        selected = answers[index] if index < len(answers) else None
        result = grade_answer(question, selected)
        if result["correct"]:
            correct += 1
        else:
            missed_ids.append(question.get("word_id", question.get("answer_id", "")))
    return {
        "score": correct,
        "total": len(questions),
        "missed_ids": [value for value in missed_ids if value],
    }


def score_practice(questions: Sequence[Dict], responses: Sequence[Optional[str]]) -> dict:
    """Summarize self-assessed practice without grading vocabulary answers."""
    learned_ids = []
    review_ids = []
    for index, question in enumerate(questions):
        response = responses[index] if index < len(responses) else None
        word_id = question.get("word_id", question.get("answer_id", ""))
        if not word_id:
            continue
        if response == "learned":
            learned_ids.append(word_id)
        else:
            review_ids.append(word_id)
    return {
        "score": len(learned_ids),
        "total": len(questions),
        "learned_ids": learned_ids,
        "pending_review_ids": review_ids,
    }
