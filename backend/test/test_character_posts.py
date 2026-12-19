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
