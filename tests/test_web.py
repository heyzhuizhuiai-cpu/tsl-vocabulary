import re
import unittest
from pathlib import Path

from app import CHAPTERS, QUIZ_SESSIONS, _quiz_rows, app
from vocabulary import load_vocabulary


ROOT = Path(__file__).resolve().parents[1]
SOURCE_NOTE = "教材來源：臺灣手語教材資源網"


class WebFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load_vocabulary(ROOT / "vocabulary.csv")

    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()
        QUIZ_SESSIONS.clear()

    # ---------- 首頁、搜尋、瀏覽 ----------
    def test_home_has_25_chapters_quiz_entry_and_source_footer(self):
        response = self.client.get("/")
        page = response.get_data(as_text=True)
        self.assertEqual(200, response.status_code)
        self.assertIn("3 分鐘練習", page)
        self.assertEqual(25, page.count('class="chapter-card"'))
        self.assertIn(SOURCE_NOTE, page)
        self.assertIn("授權尚待確認，動作描述待教師覆核。", page)
        self.assertNotIn("AI 生成", page)

    def test_chapter_numbers_count_units_not_words(self):
        """修正前 /unit/2/2 會顯示 unit52（以詞彙列數計算）。"""
        self.assertEqual(list(range(1, 26)), [chapter["number"] for chapter in CHAPTERS])
        page = self.client.get("/unit/2/2").get_data(as_text=True)
        self.assertNotIn("unit52", page)
        self.assertNotRegex(page, r"<title>unit\d+")
        self.assertIn("第 2 冊 · 第 2 單元", page)

    def test_books_three_to_five_are_searchable_and_browsable(self):
        for book in ("3", "4", "5"):
            row = next(item for item in self.rows if item["book"] == book)
            home = self.client.get("/", query_string={"book": book}).get_data(as_text=True)
            search = self.client.get("/", query_string={"q": row["word"]}).get_data(as_text=True)
            unit = self.client.get(f"/unit/{row['book']}/{row['unit']}")
            self.assertIn(row["unit_name"], home)
            self.assertIn(row["word"], search)
            self.assertEqual(200, unit.status_code)
            self.assertIn(row["word"], unit.get_data(as_text=True))

    def test_search_results_do_not_embed_videos(self):
        """搜尋結果只放縮圖；影片在詞彙頁才載入，避免一次下載數十支影片。
        首頁只有橫幅的「今日一詞」一支影片。"""
        page = self.client.get("/", query_string={"book": "2"}).get_data(as_text=True)
        self.assertEqual(1, page.count("<video"))
        self.assertEqual(1, page.count("data-daily-video"))
        results = page.split('class="results-section"', 1)[1]
        self.assertNotIn("<video", results)
        self.assertGreater(page.count('class="word-card"'), 40)

    def test_textbook_images_are_shown_unsquashed(self):
        """教材圖解檔案被垂直壓扁 1.24 倍；詞彙頁與卡片要用還原後的比例顯示，且不修改圖檔。"""
        from app import image_display_ratio
        self.assertEqual("870 / 382", image_display_ratio("images/book05/unit03/B05-U03-W11.png"))
        self.assertIsNone(image_display_ratio("images/not-exists.png"))
        detail = self.client.get("/vocabulary/B05-U03-W11").get_data(as_text=True)
        self.assertIn('class="textbook-image"', detail)
        unit = self.client.get("/unit/5/3").get_data(as_text=True)
        self.assertIn('data-image-stretch="1.24"', unit)

    def test_textbook_images_crop_edge_leftovers(self):
        """圖解邊緣殘留的裁切虛線、半截標題在顯示時裁掉；裁切後仍還原壓扁比例。"""
        from app import IMAGE_BOUNDS, VOCABULARY_BY_ID, image_crop_style
        self.assertGreater(len(IMAGE_BOUNDS), 200)
        for box in IMAGE_BOUNDS.values():
            x0, y0, x1, y1 = box
            self.assertTrue(0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1)
            self.assertGreater((x1 - x0) * (y1 - y0), 0.3)  # 不會裁掉大半張圖
        row = VOCABULARY_BY_ID["B05-U03-W11"]
        x0, y0, x1, y1 = IMAGE_BOUNDS.get(row["id"], [0, 0, 1, 1])
        style = image_crop_style(row)
        ratio = float(style.split("--r:")[1].split(";")[0])
        self.assertAlmostEqual(ratio, 870 * (x1 - x0) / (382 * (y1 - y0)), delta=0.02)
        for path in ("/vocabulary/B05-U03-W11", "/unit/5/3"):
            html = self.client.get(path).get_data(as_text=True)
            self.assertIn('class="image-crop" style="--r:', html)
        unit = self.client.get("/unit/5/3").get_data(as_text=True)
        self.assertIn('class="video-cue"', unit)  # 有影片的詞卡在圖上標「看手語影片」
        self.assertIn("看影片示範與動作說明", unit)
        start = self.client.post("/api/quiz/start", json={}).get_json()
        self.assertIn("image_crop", start["questions"][0])
        answer = self.client.post("/api/quiz/answer",
                                  json={"quiz_id": start["quiz_id"], "index": 0, "selected_id": start["questions"][0]["options"][0]["id"]})
        self.assertEqual(200, answer.status_code)
        if answer.status_code == 200 and answer.get_json().get("image_url"):
            self.assertTrue(answer.get_json()["image_crop"].startswith("--r:"))

    def test_media_route_blocks_path_traversal(self):
        """媒體網址不能用 ../ 跳出 videos/ 或 images/，讀到程式碼、資料或設定檔。"""
        for path in ("/media/videos/../app.py", "/media/videos/..%2Fapp.py", "/media/images/../vocabulary.csv",
                     "/media/images/../../app.py", "/media/videos/"):
            self.assertEqual(404, self.client.get(path).status_code, path)
        response = self.client.get("/media/videos/book01/unit01/B01-U01-W01.mp4")
        self.assertEqual(200, response.status_code)
        response.close()

    def test_mismatched_book_and_unit_does_not_preselect_other_unit(self):
        html = self.client.get("/?book=1&unit=2:3").get_data(as_text=True)
        self.assertIn("單元選擇格式錯誤", html)
        self.assertNotIn('value="1:3" data-book="1" selected', html)

    def test_top_nav_marks_current_section(self):
        """頁首導覽標出目前所在的區塊：練習頁標「3 分鐘練習」，詞彙頁與單元頁標「學習章節」，首頁不標。"""
        def current(path):
            page = self.client.get(path).get_data(as_text=True)
            nav = page.split('class="top-nav"', 1)[1].split("</nav>", 1)[0]
            return nav.count('aria-current="page"'), nav
        count, nav = current("/quiz")
        self.assertEqual(1, count)
        self.assertRegex(nav, r'href="/quiz" class="is-current" aria-current="page"')
        for path in ("/vocabulary/B05-U03-W11", "/unit/1/1"):
            count, nav = current(path)
            self.assertEqual(1, count)
            self.assertRegex(nav, r'#chapters" class="is-current" aria-current="page"')
        self.assertEqual(0, current("/")[0])

    def test_videos_skip_empty_intro_and_fade_out(self):
        """影片開頭示範者還沒出現、結尾淡出；網頁只播示範者在畫面上的區段，循環時不會閃。"""
        from app import VIDEO_TIMING, VOCABULARY, video_timing
        with_video = [row for row in VOCABULARY if row["video_path"]]
        self.assertGreater(len(VIDEO_TIMING), 250)
        for row in with_video:
            timing = video_timing(row)
            self.assertGreaterEqual(timing["start"], 0)
            if timing["end"]:
                self.assertGreater(timing["end"] - timing["start"], 3, row["id"])
        detail = self.client.get("/vocabulary/B05-U03-W11").get_data(as_text=True)
        self.assertIn('data-start="2.07" data-end="8.77"', detail)
        self.assertIn('B05-U03-W11.mp4?v=', detail)
        self.assertIn('#t=2.07"', detail)
        self.assertNotIn(" loop ", detail)
        # 不用瀏覽器內建控制列（會在影片上蓋深色漸層，循環時忽暗忽亮），改用自訂進度條
        self.assertNotIn(" controls ", detail)
        response = self.client.post("/api/quiz/start", json={})
        question = response.get_json()["questions"][0]
        self.assertIn("video_start", question)
        self.assertIn("video_end", question)

    def test_home_hero_daily_word_and_actions(self):
        """首頁橫幅：今日一詞（有影片、慢放、鏡像、連到詞彙頁）與兩個行動按鈕。"""
        from datetime import date
        from app import daily_word
        word = daily_word()
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("今日一詞", page)
        self.assertIn(f'id="daily-word">{word["word"]}<', page)
        self.assertIn(f'href="/vocabulary/{word["id"]}"', page)
        self.assertIn('data-speed="0.5"', page)
        self.assertIn('data-action="mirror"', page)
        self.assertIn('href="/quiz">開始 3 分鐘練習', page)
        self.assertIn('id="hero-next-step"', page)
        self.assertIn('href="/unit/1/1"', page)
        # 同一天固定同一個詞、隔天會換、而且一定有影片
        day = date(2026, 12, 21)
        self.assertEqual(daily_word(day)["id"], daily_word(day)["id"])
        week = {daily_word(date(2026, 12, d))["id"] for d in range(14, 21)}
        self.assertEqual(7, len(week))
        self.assertTrue(all(daily_word(date(2026, 12, d))["video_path"] for d in range(1, 32)))

    def test_empty_and_unknown_search_show_messages(self):
        empty = self.client.get("/?q=").get_data(as_text=True)
        unknown = self.client.get("/?q=codex-no-such-vocabulary-2026").get_data(as_text=True)
        self.assertIn("請輸入詞彙", empty)
        self.assertIn("暫時找不到", unknown)
        self.assertIn("瀏覽學習章節", unknown)

    def test_invalid_book_and_unit_show_messages(self):
        self.assertIn("找不到這個冊別", self.client.get("/?book=9").get_data(as_text=True))
        self.assertIn("單元選擇格式錯誤", self.client.get("/?book=2&unit=1:1").get_data(as_text=True))
        self.assertIn("找不到這個單元", self.client.get("/?unit=2:9").get_data(as_text=True))

    def test_internal_ids_and_dev_notes_are_hidden(self):
        unit_page = self.client.get("/unit/2/2").get_data(as_text=True)
        self.assertNotIn(">B02-U02-W01<", unit_page)
        self.assertNotIn("vocabulary.csv", unit_page)

    # ---------- 單元與詞彙頁 ----------
    def test_unit_and_dictionary_pages(self):
        row = self.rows[0]
        unit = self.client.get(f"/unit/{row['book']}/{row['unit']}")
        detail = self.client.get(f"/vocabulary/{row['id']}")
        self.assertEqual(200, unit.status_code)
        self.assertIn(row["word"], unit.get_data(as_text=True))
        detail_page = detail.get_data(as_text=True)
        self.assertIn(SOURCE_NOTE, detail_page)
        self.assertIn(row["description"], detail_page)
        self.assertIn(row["video_source"], detail_page)  # 教材出處可追溯
        self.assertNotIn("verification_status", detail_page)

    def test_next_word_button_is_right_below_the_video(self):
        """使用者測試 U6、U7：「下一個詞」在頁面最下方，手機上不容易發現。"""
        for index, row in enumerate(self.rows):
            page = self.client.get(f"/vocabulary/{row['id']}").get_data(as_text=True)
            self.assertEqual(1, page.count('class="player-next"'), row["word"])
            self.assertLess(page.index('class="player-next"'), page.index("<h2>動作說明</h2>"))
            following = self.rows[index + 1] if index + 1 < len(self.rows) else None
            same_unit = following and (following["book"], following["unit"]) == (row["book"], row["unit"])
            button = page[page.index('class="player-next"'):].split("</a>")[0]
            self.assertIn(f"/vocabulary/{following['id']}" if same_unit else "去做 3 分鐘練習", button)

    def test_detail_has_learning_tools_and_unit_navigation(self):
        page = self.client.get("/vocabulary/B02-U02-W08").get_data(as_text=True)
        for text in ('data-speed="0.5"', 'data-action="mirror"', 'data-action="loop"', "上一個詞", "下一個詞",
                     'href="/unit/2/2"', "本單元第 8 / 9 個詞"):
            self.assertIn(text, page)
        first = self.client.get("/vocabulary/B02-U02-W01").get_data(as_text=True)
        self.assertIn("回到單元", first)
        last = self.client.get("/vocabulary/B02-U02-W09").get_data(as_text=True)
        self.assertIn("去做 3 分鐘練習", last)

    def test_review_buttons_start_neutral_and_are_toggleable(self):
        page = self.client.get("/vocabulary/B02-U02-W08").get_data(as_text=True)
        self.assertEqual(2, page.count('aria-pressed="false" data-review-id="B02-U02-W08"'))

    def test_error_page_has_source_footer(self):
        response = self.client.get("/unit/999/999")
        self.assertEqual(404, response.status_code)
        self.assertIn(SOURCE_NOTE, response.get_data(as_text=True))
        self.assertEqual(404, self.client.get("/vocabulary/NOPE").status_code)

    def test_media_route_blocks_other_files(self):
        self.assertEqual(404, self.client.get("/media/app.py").status_code)
        self.assertEqual(404, self.client.get("/media/../app.py").status_code)

    # ---------- 練習 API ----------
    def test_quiz_media_pool_includes_books_three_to_five(self):
        rows = _quiz_rows()
        self.assertEqual(277, len(rows))
        self.assertTrue({"3", "4", "5"}.issubset({row["book"] for row in rows}))

    def test_quiz_page_shows_source_footer(self):
        page = self.client.get("/quiz").get_data(as_text=True)
        self.assertIn(SOURCE_NOTE, page)
        self.assertNotIn("AI 生成", page)
        self.assertIn("練習紀錄只保存在這台裝置", page)

    def _start(self, **payload):
        response = self.client.post("/api/quiz/start", json=payload)
        self.assertEqual(200, response.status_code)
        return response.get_json()

    def test_quiz_start_hides_answer(self):
        payload = self._start()
        self.assertEqual(5, payload["available"])
        question = payload["questions"][0]
        self.assertNotIn("word_id", question)
        self.assertNotIn("answer_id", question)
        self.assertIsNone(question["image_url"])  # 圖片含答案文字，作答前不提供
        self.assertEqual(4, len(question["options"]))

    def test_quiz_start_answer_and_finish(self):
        payload = self._start()
        quiz_id = payload["quiz_id"]
        questions = QUIZ_SESSIONS[quiz_id]["questions"]
        wrong_id = next(option["id"] for option in questions[0]["options"] if option["id"] != questions[0]["answer_id"])
        first = self.client.post("/api/quiz/answer", json={"quiz_id": quiz_id, "index": 0, "selected_id": wrong_id}).get_json()
        self.assertFalse(first["correct"])
        self.assertEqual(questions[0]["answer_id"], first["correct_id"])
        self.assertIn("description", first)
        self.assertTrue(first["image_url"])
        for index in range(1, 5):
            result = self.client.post("/api/quiz/answer", json={"quiz_id": quiz_id, "index": index,
                                                                "selected_id": questions[index]["answer_id"]}).get_json()
            self.assertTrue(result["correct"])
        finished = self.client.post("/api/quiz/finish", json={"quiz_id": quiz_id}).get_json()
        self.assertEqual(4, finished["score"])
        self.assertEqual(5, finished["total"])
        self.assertEqual([questions[0]["word_id"]], [item["id"] for item in finished["pending_review"]])
        self.assertNotIn(quiz_id, QUIZ_SESSIONS)

    def test_two_tabs_do_not_overwrite_each_other(self):
        """修正前：開第二個練習會覆蓋第一個，第一個分頁的作答記到別的詞上。"""
        tab_a = self._start()["quiz_id"]
        tab_b = self._start()["quiz_id"]
        self.assertNotEqual(tab_a, tab_b)
        answer_a = QUIZ_SESSIONS[tab_a]["questions"][0]["answer_id"]
        result = self.client.post("/api/quiz/answer", json={"quiz_id": tab_a, "index": 0, "selected_id": answer_a}).get_json()
        self.assertTrue(result["correct"])
        self.assertEqual(answer_a, result["correct_id"])

    def test_answer_cannot_be_changed_skipped_or_invalid(self):
        quiz_id = self._start()["quiz_id"]
        questions = QUIZ_SESSIONS[quiz_id]["questions"]
        answer = questions[0]["answer_id"]
        wrong = next(option["id"] for option in questions[0]["options"] if option["id"] != answer)
        self.client.post("/api/quiz/answer", json={"quiz_id": quiz_id, "index": 0, "selected_id": wrong})
        again = self.client.post("/api/quiz/answer", json={"quiz_id": quiz_id, "index": 0, "selected_id": answer}).get_json()
        self.assertFalse(again["correct"])  # 第一次作答不會被覆蓋
        skip = self.client.post("/api/quiz/answer", json={"quiz_id": quiz_id, "index": 3, "selected_id": answer})
        self.assertEqual(400, skip.status_code)
        invalid = self.client.post("/api/quiz/answer", json={"quiz_id": quiz_id, "index": 1, "selected_id": "NOT-AN-OPTION"})
        self.assertEqual(400, invalid.status_code)
        early = self.client.post("/api/quiz/finish", json={"quiz_id": quiz_id})
        self.assertEqual(400, early.status_code)

    def test_expired_or_missing_quiz_returns_friendly_error(self):
        response = self.client.post("/api/quiz/answer", json={"quiz_id": "missing", "index": 0, "selected_id": "x"})
        self.assertEqual(400, response.status_code)
        self.assertIn("練習已失效", response.get_json()["error"])

    def test_review_mode_only_asks_review_words(self):
        review_ids = ["B02-U02-W08", "B01-U01-W01"]
        payload = self._start(word_ids=review_ids)
        self.assertEqual("review", payload["mode"])
        self.assertEqual(2, payload["available"])
        answers = {question["answer_id"] for question in QUIZ_SESSIONS[payload["quiz_id"]]["questions"]}
        self.assertEqual(set(review_ids), answers)

    def test_quiz_sessions_are_bounded(self):
        from app import QUIZ_SESSION_LIMIT
        for _ in range(QUIZ_SESSION_LIMIT + 5):
            self._start()
        self.assertLessEqual(len(QUIZ_SESSIONS), QUIZ_SESSION_LIMIT)


if __name__ == "__main__":
    unittest.main()
