import unittest

from game.news import NEWS_PATH, route


class NewsServiceTests(unittest.TestCase):
    def test_startup_and_topics_show_the_quest_reentry_steps_before_the_other_tips(self):
        for path in ("/news?device_os=Android&ver_code=v63000", "/~app03/HTML/topics.php"):
            page = route("GET", path).body.decode()
            self.assertIn("クエスト → 助っ人選択 → 本陣 → クエスト", page)
            self.assertLess(page.index("クエスト"), page.index("加護合成"))

    def test_help_and_capture_distinguish_morale_from_boss_acquisition(self):
        for page, term in (("help", "士気は時間で回復"), ("capture", "総大将獲得ガチャ")):
            content = route("GET", f"/~app03/HTML/{page}.php").body.decode()
            self.assertNotIn("演習場", content)
            self.assertIn(term, content)

    def test_original_webview_pages_are_exact_and_do_not_echo_arguments(self):
        for page in ("topics", "help", "friend_gacha_index_v57000", "gold_gacha_index_v53000",
                     "mission/reward_chara_11", "capture"):
            result = route("GET", "/~app03/HTML/" + page + ".php?token=hidden-value")
            self.assertEqual(result.status, 200)
            self.assertNotIn(b"hidden-value", result.body)
            self.assertEqual(dict(result.headers)["Content-Length"], str(len(result.body)))
        self.assertIsNone(route("GET", "/~app03/HTML/not_a_page.php"))

    def test_get_news_returns_game_guide_and_security_headers(self):
        response = route("GET", NEWS_PATH)

        self.assertIsNotNone(response)
        assert response is not None
        headers = dict(response.headers)
        self.assertEqual(response.status, 200)
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertEqual(headers["Content-Length"], str(len(response.body)))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertNotIn("ローカル".encode(), response.body)
        self.assertIn("加護宝珠合成".encode(), response.body)
        self.assertNotIn(b"http://", response.body.lower())
        self.assertNotIn(b"https://", response.body.lower())

    def test_other_methods_and_paths_are_not_claimed(self):
        self.assertIsNone(route("POST", NEWS_PATH))
        self.assertIsNone(route("GET", "/news/"))
        self.assertIsNone(route("GET", "/unknown"))
        self.assertIsNone(route("GET", "https://example.test/news"))

    def test_news_route_accepts_existing_url_format_parameters(self):
        response = route(
            "GET",
            "/news?id=17&device_os=android&ver_code=v63000",
        )

        self.assertIsNotNone(response)
        assert response is not None
        self.assertEqual(response.status, 200)


if __name__ == "__main__":
    unittest.main()
