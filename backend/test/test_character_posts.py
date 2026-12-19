import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import character_posts as posts


class CharacterPostTests(unittest.TestCase):
    url = "https://x.com/RacjinTweet/status/1374906388711940096"

    def test_official_links_are_deduplicated(self):
        text = self.url + "/photo/1 " + self.url + "?s=20 " + self.url.replace("RacjinTweet", "other")
        self.assertEqual(list(posts.links(text).values()), [self.url])

    def test_source_validation(self):
        tweet = dict(id="1374906388711940096", author={"screen_name": "other"})
        with patch.object(posts, "fetch", side_effect=[json.dumps({"url": self.url}),
                                                       json.dumps({"tweet": tweet})]):
            with self.assertRaises(ValueError):
                posts.lookup(self.url)
        with self.assertRaises(ValueError):
            posts.photo("https://pbs.twimg.com.example.org/media/bad.jpg")

    def test_cached_report_escapes_post_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            row = dict(url=self.url, author="RacjinTweet", date="2021", text="<script>bad</script>", photos=[])
            with patch.object(posts, "lookup", return_value=row) as lookup:
                for _ in range(2):
                    self.assertEqual(posts.collect(self.url, folder), row)
                lookup.assert_called_once()
            posts.report(folder, [row])
            page = (folder / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("<script>bad</script>", page)
            self.assertIn("No.5382", page)

    def test_sources_cover_model_candidates(self):
        docs = posts.ROOT / "docs"
        matches = json.loads((docs / "character_post_matches.json").read_text(encoding="utf-8"))
        links = posts.links((docs / "character_posts.txt").read_text(encoding="utf-8"))
        self.assertTrue(all(row["source"] in links.values() for row in matches.values()))
        self.assertEqual(len(set(row["model"] for row in matches.values())), len(matches))

    def test_illustration_cards_validate_author_and_reuse_public_metadata(self):
        page = (f'<div id="card-1374906388711940096"><a href="{self.url}">2021-03-25</a>'
                '<p class="card-text">パズあに &amp; 武将</p>'
                '<img data-src="https://pbs.twimg.com/media/Art.png:small"></div>')
        self.assertFalse(list(posts.illustration_rows(page, "index", "racjin_pazani")))
        row, = posts.illustration_rows(page, "index", "RacjinTweet")
        self.assertEqual(row["text"], "パズあに & 武将")
        with tempfile.TemporaryDirectory() as tmp, patch.object(posts, "lookup") as lookup, \
                patch.object(posts, "photo", return_value=("png", b"image")) as download:
            posts.collect(self.url, Path(tmp), row)
            posts.collect(self.url, Path(tmp), row)
            download.assert_called_once_with("https://pbs.twimg.com/media/Art.png")
            lookup.assert_not_called()

    def test_introduction_keeps_order_and_separates_evolution(self):
        row = dict(author="racjin_pazani", text="武将をご紹介！左から「【聖】道化師・奇妙丸」「勝海舟(仮称)」「真神（☆７進化）」")
        self.assertEqual(posts.introductions(row), [
            dict(name="道化師・奇妙丸", attribute="聖"),
            dict(name="勝海舟", provisional=True),
            dict(name="真神", evolutionStars=7),
        ])
        row["text"] = "武将をご紹介！左から真神、鬼一法眼が登場です。"
        self.assertEqual(posts.introductions(row), [dict(name="真神"), dict(name="鬼一法眼")])

    def test_artwork_uses_source_and_name_without_assigning_collection_number(self):
        urls = posts.links((posts.ROOT / "docs/character_posts.txt").read_text(encoding="utf-8"))
        self.assertTrue(posts.artwork().keys() <= urls.keys())
        number = "1157215008918368256"
        row = dict(id=number, author="racjin_pazani", date="2019", photos=[], url=urls[number],
                   text="武将をご紹介！左から「【炎】チュート丸と毒沼」「【聖】道化師・奇妙丸」")
        with tempfile.TemporaryDirectory() as tmp:
            posts.report(Path(tmp), [row])
            entries = json.loads((Path(tmp) / "characters.json").read_text(encoding="utf-8"))
            self.assertEqual(entries[1], dict(name="道化師・奇妙丸", attribute="聖",
                                              candidateModel=7463, source=row["url"]))

    def test_reviewed_entries_require_matching_source_name_and_model(self):
        approved = json.loads((posts.ROOT / "docs/character_atlas.json").read_text(encoding="utf-8"))
        candidates = posts.artwork()
        for model, entry in approved.items():
            self.assertEqual(candidates[entry["post"]][entry["name"]], int(model))
