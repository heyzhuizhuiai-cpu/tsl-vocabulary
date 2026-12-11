"""AI 模組（句子查詞、同單元推薦）的測試。"""
import unittest
from pathlib import Path

from ai_module import (analyze_sentence, build_sentence_index, load_dictionary, load_grammar_rules,
                       load_textbook_links, recommend_similar_vocabulary)
from app import app
from vocabulary import load_vocabulary

ROOT = Path(__file__).resolve().parents[1]


class SentenceAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load_vocabulary(ROOT / "vocabulary.csv")
        cls.index = build_sentence_index(cls.rows)

    def words(self, sentence):
        result = analyze_sentence(self.index, sentence)
        return [(t["text"], t["type"], t.get("item", {}).get("word")) for t in result["tokens"]]

    def test_longest_match_keeps_whole_words(self):
        tokens = self.words("我們去動物園")
        self.assertEqual([("我們", "word", "我們"), ("去", "word", "去"), ("動物園", "word", "動物園")], tokens)

    def test_aliases_and_variants_map_to_textbook_words(self):
        tokens = dict((text, word) for text, _, word in self.words("姐姐去看熊貓"))
        self.assertEqual("姊姊", tokens["姐姐"])
        self.assertEqual("貓熊", tokens["熊貓"])  # 不能被拆成「熊」＋「貓」

    def test_function_words_are_skipped_and_punctuation_splits(self):
        tokens = self.words("明天下雨，我們不去了嗎？")
        self.assertIn(("了", "skip", None), tokens)
        self.assertIn(("嗎", "skip", None), tokens)
        self.assertNotIn("，", [text for text, _, _ in tokens])

    def test_unknown_words_are_marked_never_invented(self):
        result = analyze_sentence(self.index, "我想吃蘿蔔")
        unknown = {t["text"]: t for t in result["tokens"] if t["type"] == "unknown"}
        self.assertIn("想", unknown)
        self.assertEqual(["紅蘿蔔"], [row["word"] for row in unknown["蘿蔔"]["suggestions"]])
        self.assertEqual([], unknown["想"]["suggestions"])
        self.assertEqual("待教師覆核", result["review_label"])
        self.assertLess(result["coverage"], 100)

    def test_suggestions_avoid_misleading_matches(self):
        result = analyze_sentence(self.index, "姐姐在打掃房間")
        unknown = {t["text"]: t["suggestions"] for t in result["tokens"] if t["type"] == "unknown"}
        self.assertEqual([], unknown["在"])    # 不能推薦「現在」
        self.assertEqual([], unknown["房間"])  # 不能推薦「時間」

    def test_invalid_input(self):
        self.assertFalse(analyze_sentence(self.index, "   ")["ok"])
        self.assertFalse(analyze_sentence(self.index, "好" * 61)["ok"])

    def test_every_textbook_word_is_found_by_itself(self):
        """每個詞條（組合動作除外）單獨輸入時，都要對應回自己。"""
        for row in self.rows:
            if "+" in row["word"] or "(" in row["word"]:
                continue
            tokens = analyze_sentence(self.index, row["word"])["tokens"]
            self.assertEqual([row["id"]], [t.get("item", {}).get("id") for t in tokens], row["word"])

    def test_related_words_use_honest_label(self):
        result = recommend_similar_vocabulary(self.rows, self.rows[0], limit=3)
        self.assertEqual("規則推薦", result["label"])
        self.assertEqual(3, len(result["items"]))


class DictionaryAndGrammarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load_vocabulary(ROOT / "vocabulary.csv")
        cls.dictionary = load_dictionary(ROOT / "data" / "moe_dictionary.csv")
        cls.rules = load_grammar_rules(ROOT / "grammar_rules.json")
        cls.index = build_sentence_index(cls.rows, cls.dictionary, cls.rules)

    def tokens(self, sentence):
        return analyze_sentence(self.index, sentence)

    def test_dictionary_file_is_links_only(self):
        self.assertGreater(len(self.dictionary), 8000)
        row = self.dictionary[0]
        self.assertTrue(row["video_url"].startswith("https://www.youtube.com/watch?v="))
        self.assertTrue(row["source_url"].startswith("https://special.moe.gov.tw/signlanguage/"))
        self.assertLess((ROOT / "data" / "moe_dictionary.csv").stat().st_size, 5 * 1024 * 1024)

    def test_longest_match_across_both_dictionaries(self):
        result = self.tokens("對不起，我遲到了")
        kinds = [(t["text"], t["type"]) for t in result["tokens"]]
        self.assertEqual([("對不起", "dict"), ("我", "word"), ("遲到", "dict"), ("了", "skip")], kinds)
        self.assertEqual((1, 2), (result["textbook_count"], result["dictionary_count"]))

    def test_textbook_wins_when_both_have_the_word(self):
        for row in self.rows:
            if "+" in row["word"] or "(" in row["word"]:
                continue
            tokens = self.tokens(row["word"])["tokens"]
            self.assertEqual([row["id"]], [t.get("item", {}).get("id") for t in tokens], row["word"])

    def test_missing_dictionary_file_falls_back_to_textbook(self):
        self.assertEqual([], load_dictionary(ROOT / "data" / "not-here.csv"))

    def ordered(self, sentence):
        return [(h["id"], h["sequence"], h["absorbed"]) for h in self.tokens(sentence)["grammar_hints"] if h["sequence"]]

    def test_grammar_file_has_all_40_textbook_patterns(self):
        self.assertEqual(40, len(self.rules))
        self.assertEqual({9, 10, 11, 12}, {rule["book"] for rule in self.rules})
        for rule in self.rules:
            self.assertTrue(rule["url"].startswith("https://tslcopus.deaf.com.tw/TSLsyntaxshow.php?Sid="))
            self.assertTrue(rule["triggers"], rule["id"])

    def test_unwilling_pattern_moves_negation_to_end(self):
        self.assertEqual([("S09011", ["我", "去", "游泳", "不"], ["想"])], self.ordered("我不想去游泳"))
        self.assertEqual([("S09011", ["我們", "去", "動物園", "不"], [])], self.ordered("明天下雨，我們不去動物園"))

    def test_other_end_marker_patterns(self):
        self.assertEqual([("S09051", ["我", "跑步", "沒有辦法"], [])], self.ordered("我沒辦法跑步"))
        self.assertEqual([("S09042", ["我", "去", "廁所", "可以？"], ["嗎"])], self.ordered("我可以去廁所嗎"))
        self.assertEqual([("S10051", ["去", "洗澡", "趕快"], [])], self.ordered("趕快去洗澡"))
        self.assertEqual([("S12042", ["我", "去", "動物園", "從來沒有"], ["過"])], self.ordered("我從來沒有去過動物園"))

    def test_patterns_that_do_not_fit_are_not_reordered(self):
        self.assertEqual([], self.ordered("我不是老師"))   # 「不是」不屬於「人＋做某事＋不」
        self.assertEqual([], self.ordered("我不會游泳"))
        hint_ids = [h["id"] for h in self.tokens("我不是老師")["grammar_hints"]]
        self.assertEqual(["S12012"], hint_ids)              # 只提示「是…不是」句型，不排語序

    def test_no_pattern_without_negation_or_missing_parts(self):
        self.assertEqual([], self.tokens("我和爸爸一起去公園")["grammar_hints"])
        self.assertEqual([], self.ordered("不去"))  # 沒有「人」就不套用
        self.assertLessEqual(len(self.tokens("明天我很高興在公園覺得好玩")["grammar_hints"]), 2)


class TextbookLinkTests(unittest.TestCase):
    """教材第 6–12 冊：只存詞與官方教學影片連結，不存影片。"""

    @classmethod
    def setUpClass(cls):
        cls.rows = load_vocabulary(ROOT / "vocabulary.csv")
        cls.links = load_textbook_links(ROOT / "data" / "textbook_links.csv")
        cls.index = build_sentence_index(cls.rows, load_dictionary(ROOT / "data" / "moe_dictionary.csv"),
                                         load_grammar_rules(ROOT / "grammar_rules.json"), cls.links)

    def token(self, sentence, text):
        return next(t for t in analyze_sentence(self.index, sentence)["tokens"] if t["text"] == text)

    def test_file_has_books_6_to_12_with_official_links_only(self):
        self.assertEqual(496, len(self.links))
        self.assertEqual({str(n) for n in range(6, 13)}, {row["book"] for row in self.links})
        self.assertTrue(all(row["video_url"].startswith("https://drive.google.com/file/d/") for row in self.links))
        self.assertLess((ROOT / "data" / "textbook_links.csv").stat().st_size, 200_000)

    def test_single_characters_now_found_in_later_books(self):
        self.assertEqual("6", self.token("我想去", "想")["videos"][0]["book"])
        self.assertEqual("7", self.token("今天很熱", "很")["videos"][0]["book"])
        self.assertEqual("link", self.token("我要去", "要")["type"])
        self.assertEqual(["6", "8"], sorted(v["book"] for v in self.token("看", "看")["videos"]))
        self.assertIn("view?t=", self.token("我想去", "想")["videos"][0]["video_url"])

    def test_textbook_pages_still_win(self):
        """加入第 6–12 冊後，第 1–5 冊每個詞條（組合動作除外）仍連回本站詞彙頁。"""
        for row in self.rows:
            if "+" in row["word"] or "(" in row["word"]:
                continue
            result = analyze_sentence(self.index, row["word"])
            token = result["tokens"][0]
            self.assertIn(token["type"], ("word", "alias"), row["word"])
            self.assertEqual(row["word"], token["item"]["word"])

    def test_combined_and_annotated_entries_are_split(self):
        self.assertEqual("link", self.token("星期天", "星期天")["type"])   # 「星期日、星期天」
        self.assertEqual("link", self.token("看醫生", "看醫生")["type"])   # 「看醫生、就醫」
        self.assertIn("趴", self.index["links"])                          # 「(動物)趴」去掉括號

    def test_surnames_are_not_matched(self):
        self.assertNotIn("林", self.index["links"])
        self.assertNotIn("王", self.index["links"])

    def test_page_links_to_official_video(self):
        page = app.test_client().get("/sentence?s=我想去學校").get_data(as_text=True)
        self.assertIn("教材第 6 冊", page)
        self.assertIn("https://drive.google.com/file/d/", page)
        self.assertIn("▶ 看教材影片", page)
        api = app.test_client().get("/api/sentence?s=很").get_json()["tokens"][0]
        self.assertEqual(7, api["videos"][0]["book"])


class SentencePageTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_page_and_api(self):
        page = self.client.get("/sentence?s=老師早安").get_data(as_text=True)
        self.assertIn("找到 <strong>2</strong> 個手語詞：本站教材 2 個、教材第 6–12 冊 0 個、辭典 0 個", page)
        self.assertIn("/vocabulary/", page)
        self.assertIn("不是正式翻譯", page)
        self.assertIn("句子查詞", self.client.get("/").get_data(as_text=True))
        data = self.client.get("/api/sentence?s=老師早安").get_json()
        self.assertEqual(["老師", "早安"], [t["word"] for t in data["tokens"]])
        self.assertEqual(400, self.client.get("/api/sentence?s=").status_code)
        self.assertEqual(400, self.client.get("/sentence?s=").status_code)
        page = self.client.get("/sentence?s=我不想去游泳").get_data(as_text=True)
        self.assertIn("教材句型：某人沒有意願做某事", page)
        dict_page = self.client.get("/sentence?s=我遲到").get_data(as_text=True)
        self.assertIn("https://www.youtube.com/watch?v=", dict_page)
        self.assertIn('rel="noopener"', dict_page)
        senses = self.client.get("/api/sentence?s=遲到").get_json()["tokens"][0]["senses"]
        self.assertTrue(senses[0]["source_url"].startswith("https://special.moe.gov.tw/"))

    def test_input_is_escaped(self):
        page = self.client.get("/sentence?s=<script>alert(1)</script>").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", page)


if __name__ == "__main__":
    unittest.main()
