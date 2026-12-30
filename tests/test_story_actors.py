import json
from pathlib import Path
import unittest

from tests.fixtures import publish_story
from tools.character_data import character_reference, story_actors
from tools.character_data.character_sources import research_data
from game import story_progress
from . import test_simulated_routes


class StoryActorTests(unittest.TestCase):
    post = test_simulated_routes.SimulationTests.post
    setUp = test_simulated_routes.SimulationTests.setUp

    def test_missing_actor_cannot_be_recreated_by_an_edit(self):
        from database import story_store
        from database.core import connect
        changes = story_store.edits(self.db)
        changes["actors"]["475"] = dict(model_id=514, star_id=4)
        story_store.save(self.db, changes, changes["revision"])
        with connect(self.db) as conn, conn:
            conn.execute("DELETE FROM story_actors WHERE id=475")
        self.assertNotIn(475, story_progress.characters(self.db))

    def test_all_character_text_keys_and_portraits(self):
        self.assertEqual(len(story_actors.CARDS), 192)
        self.assertFalse({1, 5, 9, 32000}.intersection(story_actors.ACTORS))
        for key, actor in story_actors.CARDS.items():
            row = character_reference.records()[actor["model_id"]]
            self.assertTrue(character_reference.reviewed(row))
            self.assertEqual(int(row["ID"]), (1 << 48) + key + 1)
            self.assertEqual((actor["name"], actor["star_id"]), (row["Japanese"], int(row["Rarity"])))

    def test_event_roles_preserve_forms_wire_indices_and_order(self):
        before = self.catalog.copy()
        data = self.post("request_chara_name_model_id_list", chara_id_list="[162,475,3323,3322,475]")
        self.assertEqual(data, dict(nameList=["織田信長", "牛若丸", "柔道部助っ人・桃太郎", "サッカー部助っ人・桃太郎", "牛若丸"],
                                    modelIdList=[162, 513, 4255, 4254, 513], rarityList=[5, 4, 6, 5, 4]))
        self.assertEqual(self.catalog, before)

    def test_inline_window_names_preserve_positions(self):
        data = self.post("request_chara_name_model_id_list", chara_id_list="[0,475,0]")
        self.assertEqual(data, dict(nameList=["", "牛若丸", ""], modelIdList=[0, 513, 0],
                                    rarityList=[0, 4, 0]))
        self.assertNotIn(0, story_actors.ACTORS)

    def test_all_event_request_lists(self):
        index = Path(__file__).resolve().parents[1] / "docs/evidence/event_scripts.json"
        groups = json.loads(index.read_text(encoding="utf-8"))["groups"]
        self.catalog[1] = dict(name="慶次郎", model_id=1, star_id=3)
        seen = set()
        for group, scripts in groups.items():
            if group in ("Tutorial", "Debug"):
                continue
            for script in scripts:
                for column in ("actors", "windows"):
                    ids = script[column]
                    if not ids:
                        continue
                    with self.subTest(event=script["event"], request=column):
                        data = self.post("request_chara_name_model_id_list", chara_id_list=json.dumps(ids))
                        for field in ("nameList", "modelIdList", "rarityList"):
                            self.assertEqual(len(data[field]), len(ids))
                        for i, key in enumerate(ids):
                            if key in (0, 1):
                                self.assertEqual(column, "windows")
                                continue
                            seen.add(key)
                            actor = story_actors.ACTORS[key]
                            self.assertEqual(data["nameList"][i], actor["name"])
                            self.assertEqual(data["modelIdList"][i], actor["model_id"] - 1)
                            self.assertEqual(data["rarityList"][i], actor["star_id"])
        self.assertEqual(seen, set(story_actors.ACTORS))

    def test_event_key_is_independent_of_printed_book_number(self):
        screen = research_data.screens["4016"]
        portrait = research_data.screen_matches["4016"]["model"]
        data = self.post("request_chara_name_model_id_list", chara_id_list="[6140]")
        self.assertEqual(data, dict(nameList=[screen["name"]], modelIdList=[portrait - 1],
                                    rarityList=[screen["stars"]]))

    def test_capture_takes_precedence_without_mutating_shared_roles(self):
        response = dict(chara_id_list="[475]", nameList=["capture"], modelIdList=[9], rarityList=[1])
        path = self.db.runtime / "story_v63000.json"
        path.write_text(json.dumps(dict(parts=[], characters=[response])), encoding="utf-8")
        publish_story(self.db, path)
        self.assertEqual(story_progress.characters(self.db)[475]["model_id"], 10)
        self.assertEqual(story_actors.ACTORS[475]["model_id"], 514)
