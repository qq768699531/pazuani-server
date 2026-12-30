"""The emulator fixture must never edit the seed or another database."""
import tempfile
import unittest
from pathlib import Path

from database.mysql_store import MySQLDatabase
from tools.mysql_definitions import seed_data
from game import character_definitions
from tests import mysql_instance
from tests.client_catalog import _snapshot, prepare


class ClientCatalogTests(unittest.TestCase):
    def test_snapshot_cannot_turn_client_fox_ids_into_ordinary_warriors(self):
        with tempfile.TemporaryDirectory() as temp:
            snapshot = Path(temp) / "fox.tsv"
            snapshot.write_text("4039\t3211\t4039\t41\t4\t0\tNULL\n8529\t5563\t8529\t42\t5\t0\tNULL\n")
            with self.assertRaisesRegex(ValueError, "4039.*8529"):
                _snapshot(snapshot)

    def test_rejects_unregistered_pool_before_reading_snapshot(self):
        foreign = MySQLDatabase(object(), Path("."), Path("."))
        with self.assertRaises(ValueError):
            prepare(foreign, Path("nonexistent.tsv"))

    def test_rejects_incomplete_or_old_snapshots_before_restoring(self):
        with tempfile.TemporaryDirectory() as temp:
            db = mysql_instance.test_db(temp)
            snapshot = Path(temp) / "names.tsv"
            with self.assertRaises(ValueError):
                prepare(mysql_instance.seed_db(), snapshot)
            snapshot.write_text("1\t1\t1\t41\t3\t0\tNULL\n9999999\t2\t2\t42\t3\t0\tNULL\n")
            with self.assertRaisesRegex(ValueError, "local_only=.*snapshot_only=.*9999999"):
                prepare(db, snapshot)
            snapshot.write_text("1\t1\t1\t41\t3\n")
            with self.assertRaises(ValueError):
                prepare(db, snapshot)
            self.assertEqual(character_definitions.load(db)[9051]["name"], "Character 9051")

    def test_applies_complete_snapshot_including_swaps_and_optional_models(self):
        with tempfile.TemporaryDirectory() as temp:
            db = mysql_instance.test_db(temp)
            snapshot = Path(temp) / "identity.tsv"
            seed = seed_data()
            models = {key: values for key, *values in seed["character_models"]["rows"]}
            with snapshot.open("w", encoding="utf-8-sig") as stream:
                for key, name, star, number in seed["characters"]["rows"]:
                    model, awake, costume = models[key]
                    if key == 9051:
                        name, star = "新・高橋彌七郎＋", 5
                    if key in (1, 5):
                        model = number = 6 - key
                    if key == 5:
                        name, star, awake, costume = "テスト弁丸", 7, 5103, 300001
                    print(key, number, model, name.encode().hex(), star, awake,
                          "NULL" if costume is None else costume, sep="\t", file=stream)
            report = prepare(db, snapshot)
            catalog = character_definitions.load(db)
            self.assertEqual(catalog[9051]["param"]["em_name"], "新・高橋彌七郎＋")
            self.assertEqual(catalog[1]["name"], "慶次郎")
            self.assertEqual(catalog[5]["param"]["em_name"], "テスト弁丸")
            self.assertEqual((catalog[5]["collection_no"], catalog[5]["star_level"]), (1, 7))
            self.assertEqual((catalog[5]["model_id"], catalog[5]["awake_model_id"],
                              catalog[5]["costume_model_id"]), (1, 5103, 300001))
            self.assertEqual((catalog[1]["collection_no"], catalog[1]["model_id"]), (5, 5))
            self.assertIsNone(catalog[1]["costume_model_id"])
            self.assertEqual(report["drift"], 0)
            # 5103 can be an awakening model, but as a base it hides the identity.
            with snapshot.open("r", encoding="utf-8-sig") as stream:
                lines = list(stream)
            first = lines[0].split("\t")
            first[2] = "5103"
            lines[0] = "\t".join(first)
            snapshot.write_text("".join(lines), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "visibility"):
                prepare(db, snapshot)
