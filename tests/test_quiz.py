import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from quiz import build_quiz, grade_answer, score_quiz
from vocabulary import QueryValidationError, load_vocabulary, search_vocabulary, validate_query


ROOT = Path(__file__).resolve().parents[1]


class QuizLogicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load_vocabulary(ROOT / "vocabulary.csv")

    def test_csv_has_277_rows_and_search_matches_word_or_alias(self):
        self.assertEqual(277, len(self.rows))
        row = self.rows[0]
        self.assertIn(row, search_vocabulary(self.rows, row["word"]))
        alias_row = next(row for row in self.rows if row["aliases"].strip())
        self.assertIn(alias_row, search_vocabulary(self.rows, alias_row["aliases"]))

    def test_books_three_to_five_can_supply_quiz_questions(self):
        new_book_rows = [row for row in self.rows if row["book"] in {"3", "4", "5"}]
        result = build_quiz(new_book_rows, question_count=5, seed=2026)
        new_book_ids = {row["id"] for row in new_book_rows}
        self.assertEqual(5, len(result["questions"]))
        self.assertTrue(all(question["answer_id"] in new_book_ids for question in result["questions"]))

    def test_blank_query_is_rejected_with_friendly_validation(self):
        with self.assertRaises(QueryValidationError):
            validate_query("   ")
        with self.assertRaises(QueryValidationError):
            validate_query("x" * 101)
        with self.assertRaises(QueryValidationError):
            validate_query("詞彙\x00查詢")

    def test_malformed_csv_is_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "bad.csv"
            path.write_text("wrong,columns\nvalue,value\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_vocabulary(path)

    def test_build_quiz_has_five_database_only_questions_and_options(self):
        result = build_quiz(self.rows, seed=2026)
        self.assertEqual(5, len(result["questions"]))
        ids = {row["id"] for row in self.rows}
        for question in result["questions"]:
            self.assertIn(question["answer_id"], ids)
            self.assertIn(question["answer_id"], {option["id"] for option in question["options"]})
            self.assertLessEqual(len(question["options"]), 4)
            self.assertTrue(all(option["id"] in ids for option in question["options"]))

    def test_grade_and_score_include_wrong_and_unanswered_words(self):
        questions = build_quiz(self.rows, seed=17)["questions"]
        self.assertTrue(grade_answer(questions[0], questions[0]["answer_id"])["correct"])
        answers = [questions[0]["answer_id"], questions[1]["answer_id"], questions[2]["options"][0]["id"], None, None]
        if answers[2] == questions[2]["answer_id"]:
            answers[2] = questions[2]["options"][1]["id"]
        result = score_quiz(questions, answers)
        self.assertEqual(2, result["score"])
        self.assertEqual(5, result["total"])
        self.assertEqual(3, len(result["missed_ids"]))

    def test_shortage_returns_available_questions_without_crashing(self):
        result = build_quiz(self.rows[:3], question_count=5, seed=4)
        self.assertEqual(3, len(result["questions"]))
        self.assertTrue(result["shortage"])

    def test_every_question_has_four_distinct_word_options(self):
        for seed in range(30):
            for question in build_quiz(self.rows, seed=seed)["questions"]:
                words = [option["word"] for option in question["options"]]
                self.assertEqual(4, len(words))
                self.assertEqual(4, len(set(words)), words)

    def test_small_review_pool_still_gets_full_options(self):
        pool = self.rows[:2]
        result = build_quiz(pool, question_count=5, seed=1, option_rows=self.rows)
        self.assertEqual(2, len(result["questions"]))
        self.assertTrue(result["shortage"])
        for question in result["questions"]:
            self.assertIn(question["answer_id"], {row["id"] for row in pool})
            self.assertEqual(4, len(question["options"]))

    def test_search_ranks_exact_word_first(self):
        results = search_vocabulary(self.rows, "好")
        self.assertTrue(results)
        self.assertEqual("好", results[0]["word"])

    def test_no_media_returns_empty_quiz_and_shortage(self):
        row = dict(self.rows[0], image_path="", video_path="")
        result = build_quiz([row], question_count=5, seed=2)
        self.assertEqual([], result["questions"])
        self.assertTrue(result["shortage"])


if __name__ == "__main__":
    unittest.main()
