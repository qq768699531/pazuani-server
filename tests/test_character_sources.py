import json
from pathlib import Path
import tempfile
import unittest

from database.mysql_definitions import seed_data
from tools import build_character_rules
from tools.character_data.character_sources import SOURCE_PATH, load_sources, research_data


class CharacterSourceTests(unittest.TestCase):
    def test_published_rules_match_reviewed_sources(self):
        seed = seed_data()
        for name, entry in build_character_rules.tables().items():
            with self.subTest(table=name):
                self.assertEqual(seed[name], entry)

    def test_invalid_documents_fail_before_import(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "source.json"
            path.write_text('{"atlas":{"1":{},"1":{}}}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "资料键重复"):
                load_sources(path)
            data = json.loads(SOURCE_PATH.read_text(encoding="utf-8"))
            data["fc2"] = {}
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "fc2"):
                load_sources(path)

    def test_independent_snapshot_and_distinct_identifiers(self):
        snapshot = load_sources()
        self.assertEqual(snapshot, research_data)
        snapshot.quest["4697"]["name"] = "changed"
        self.assertEqual(research_data.quest["4697"]["name"], "チュート丸と宝箱")
        entry, = [r for r in research_data.evidence() if r[:2] == ("探索表", 4697)]
        self.assertEqual(entry[2], 7340)
