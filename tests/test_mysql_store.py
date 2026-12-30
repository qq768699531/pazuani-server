"""Offline checks for the MySQL adapter."""
from game.player import consume_item
from game import character_inventory
import unittest


from tests import player_fixtures
from database import tables
class MySQLTests(unittest.TestCase):
    def test_serving_never_inspects_or_provisions_tables(self):
        from unittest import mock
        from host import launcher
        with mock.patch.object(launcher.Pool, "from_runtime") as factory:
            with launcher._mysql_database(None, None) as db:
                self.assertIs(db.mysql, factory.return_value)
            self.assertEqual(factory.return_value.method_calls, [mock.call.close()])

    def test_explicit_schema_check_separates_directus_from_game_tables(self):
        from database.mysql_store import game_tables
        rows = [("directus_users", "InnoDB"), ("ai_prompts", "InnoDB"),
                ("player_saves", "InnoDB"), ("unknown", "InnoDB")]
        self.assertEqual(game_tables(rows), dict(rows[2:]))

    def test_gift_admin_view_uses_one_nonlocking_snapshot(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from database.mysql_store import Session
        from admin import campaigns
        session = Session(MagicMock())
        cursor = session.db.cursor.return_value
        cursor.fetchone.return_value = (3,)
        cursor.__iter__.return_value = []
        with patch("database.core.connect") as connect:
            connect.return_value.__enter__.return_value = session
            result = campaigns.gifts(SimpleNamespace(db=None, character_catalog={}))
            connect.assert_called_once()
        self.assertEqual(result["revision"], "3")
        queries = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertEqual(len(queries), 4)
        for query in queries:
            self.assertNotIn("FOR UPDATE", query)
            self.assertNotIn("FOR SHARE", query)

    def test_model_binds_repeated_values_and_literal_markers(self):
        from unittest.mock import MagicMock
        from sqlalchemy import select
        from database.mysql_store import Session
        db = Session(MagicMock())
        key = "a' ? %s"
        player = tables.PlayerSaves
        db.execute(select(player).where(player.user_id == key, player.character_id == 7, player.user_id != key))
        query, values = db.db.cursor.return_value.execute.call_args.args
        self.assertNotIn(key, query)
        self.assertEqual(values, (key, 7, key))

    def test_counter_limits_and_ranking_use_the_same_score(self):
        from unittest.mock import Mock
        from game import counters
        tx = Mock()
        tx.value.return_value = 98
        tx.count_above.return_value = 2
        self.assertEqual(counters.add(tx, "user", "points", 5, cap=100), 100)
        tx.put.assert_called_once_with("user", "points", 100)
        self.assertEqual(counters.rank(tx, "points", 0), 0)
        tx.count_above.assert_not_called()
        self.assertEqual(counters.rank(tx, "points", 100), 3)
        tx.count_above.assert_called_once_with("points", 100)
        with self.assertRaises(OverflowError):
            counters.put(tx, "user", "points", 2**31)
        tx.put.assert_called_once()

    def test_grant_rechecks_rarity_once_per_locked_transaction(self):
        from unittest.mock import MagicMock
        from database.mysql_store import Session
        db = Session(MagicMock())
        cursor = db.db.cursor.return_value
        cursor.fetchone.side_effect = [(2,), (3,), None]
        character_inventory.check_grant_star(db, 1, 2)
        character_inventory.check_grant_star(db, 1, 2)
        cursor.execute.assert_called_once()
        self.assertTrue(cursor.execute.call_args.args[0].endswith(" FOR SHARE"))
        db.commit()
        with self.assertRaises(LookupError):
            character_inventory.check_grant_star(db, 1, 2)
        db.rollback()
        with self.assertRaises(LookupError):
            character_inventory.check_grant_star(db, 1, 3)

    def test_admin_locks_target_definitions_before_shared_growth_rules(self):
        from unittest.mock import MagicMock, patch
        from game import inventory_edits as admin_inventory
        from database import definitions
        from database.mysql_store import Session
        from game import numeric_rules
        db = Session(MagicMock())
        db.begin(write=True)
        execute = db.db.cursor.return_value.execute
        definitions.read_for_statistics(db, 3)
        self.assertIn("WHERE character_parameters.id = %s FOR UPDATE", execute.call_args_list[0].args[0])
        for call in execute.call_args_list[1:]:
            self.assertNotIn("FOR UPDATE", call.args[0])
        execute.reset_mock()
        changes = [dict(char_id=k, changes={"favorites": 1}) for k in (3, 1, 3)]
        admin_inventory._edit_definitions(db, changes)
        self.assertEqual([call.args[1] for call in execute.call_args_list], [(1,), (3,)])
        execute.reset_mock()
        changes[0]["changes"] = {"lv": 2}
        with patch.object(numeric_rules, "load_character_progression",
                          side_effect=lambda reader: reader.fetch(tables.CharacterProgressionRules)):
            admin_inventory._edit_definitions(db, changes)
        self.assertEqual(execute.call_count, 3)
        self.assertIn("character_progression_rules", execute.call_args.args[0])
        self.assertTrue(all(call.args[0].endswith(" FOR SHARE") for call in execute.call_args_list))

    def test_snapshot_reader_preserves_outer_update_locks(self):
        from unittest.mock import MagicMock
        from database.mysql_store import Session
        raw = MagicMock()
        db = Session(raw)
        db.begin(write=True)
        reader = db.reader()
        self.assertIs(reader.reader(), reader)
        reader.fetch(tables.PlayerSaves, user_id="1")
        db.fetch(tables.PlayerSaves, user_id="1")
        first, second = raw.cursor.return_value.execute.call_args_list
        self.assertEqual(first.args[0] + " FOR UPDATE", second.args[0])
        with self.assertRaises(ValueError):
            reader.execute("DELETE FROM player_saves")

    def test_shared_operations_keep_the_callers_session_and_lock_mode(self):
        from unittest.mock import MagicMock
        from database import definitions, gift_store, player_queries
        from database.activities import Activities
        from database.mail import MailTransaction
        from database.mysql_store import Session

        raw = MagicMock()
        db = Session(raw)
        db.begin(write=True)
        tx = Activities(db)
        gift_store.item_balance(tx.read_only(), "1", 22)
        gift_store.item_balance(definitions.shared(tx), "1", 22)
        gift_store.item_balance(MailTransaction(tx), "1", 22)
        plain, shared, locked = raw.cursor.return_value.execute.call_args_list
        self.assertEqual(plain.args[0] + " FOR SHARE", shared.args[0])
        self.assertEqual(plain.args[0] + " FOR UPDATE", locked.args[0])
        with self.assertRaises(ValueError):
            player_queries.add_topics(tx.read_only(), "1", 1)
        self.assertEqual(raw.cursor.return_value.execute.call_count, 3)

    def test_starter_insert_loser_reads_current_state_without_initializing(self):
        from unittest.mock import MagicMock
        from database import core, definitions
        from database.character import CharacterInventoryTransaction
        from database.mysql_store import Session
        db = Session(MagicMock())
        db.begin(write=True)
        tx = CharacterInventoryTransaction(db)
        cursor = db.db.cursor.return_value
        cursor.rowcount = 0
        cursor.fetchone.side_effect = [None, (41, 0, 1)]
        self.assertIsNone(tx.starter_state("user"))
        self.assertFalse(character_inventory.begin_starter_save(tx, "user", 0, 41))
        self.assertEqual(tx.starter_state("user", current=True), (41, 0, 1))
        tx.connection.reader(shared=True).fetch(tables.HomeMenuRules)
        first, insert, reread, config = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertTrue(insert.startswith("INSERT IGNORE INTO player_saves"))
        self.assertEqual(first + " FOR SHARE", reread)
        self.assertTrue(config.endswith(" FOR SHARE"))

    def test_reward_config_shared_but_admin_and_player_updates_exclusive(self):
        from unittest.mock import MagicMock
        from database import core, gift_store
        from game import login_rewards
        from database.gacha import GachaTransaction
        from database.mysql_store import Session
        db = Session(MagicMock())
        db.begin(write=True)
        config = gift_store.claim_reader(db)
        db.db.cursor.return_value.fetchone.return_value = (7, 2)
        self.assertEqual(GachaTransaction(db).grace_capability(7, shared=True), 2)
        gift_store.campaigns(config, 100)
        gift_store.items(config)
        gift_store.materials(config)
        login_rewards.schedule(config, "2026-12")
        login_rewards.schedule(db, "2026-12")
        gift_store.item_balance(db, "1", 2)
        calls = db.db.cursor.return_value.execute.call_args_list
        self.assertEqual([call.args[0].split()[-1] for call in calls],
                         ["SHARE"] * 6 + ["UPDATE"] * 2)

    def test_pool_close_wakes_waiter_and_discards_late_return(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from unittest.mock import patch
        from database import core, mysql_store
        pool = mysql_store.Pool(host="127.0.0.1", port=3306, database="test", user="x", password="x", limit=1)
        waiting = Event()
        wait = pool._condition.wait

        def signal_wait(timeout):
            waiting.set()
            return wait(timeout)

        def borrow():
            with pool.lease():
                self.fail("closed pool issued a lease")

        with patch.object(mysql_store.pymysql, "connect") as connect, ThreadPoolExecutor(1) as executor:
            with pool.lease() as db, patch.object(pool._condition, "wait", signal_wait):
                other = executor.submit(borrow)
                self.assertTrue(waiting.wait(2))
                pool.close()
                with self.assertRaisesRegex(core.StorageError, "closed"):
                    other.result(timeout=2)
                db.close.assert_not_called()
            pool.close()
            db.close.assert_called_once_with()
            with self.assertRaisesRegex(core.StorageError, "closed"):
                borrow()
            connect.assert_called_once()

    def test_close_during_connect_never_admits_new_borrower(self):
        from unittest.mock import MagicMock, patch
        from database import core, mysql_store
        pool = mysql_store.Pool(host="127.0.0.1", port=3306, database="test", user="x", password="x")
        db = MagicMock()

        def connect(**options):
            self.assertIn("REPEATABLE READ", options["init_command"])
            pool.close()
            return db

        with patch.object(mysql_store.pymysql, "connect", connect), self.assertRaisesRegex(core.StorageError, "closed"):
            with pool.lease():
                self.fail("admitted borrower after close")
        db.close.assert_called_once_with()

    def test_pool_discards_failed_lease_and_closes_idle_once(self):
        from unittest.mock import MagicMock, patch
        from database import mysql_store
        pool = mysql_store.Pool(host="127.0.0.1", port=3306, database="test", user="x", password="x", limit=1)
        failed, idle = MagicMock(), MagicMock()
        with patch.object(mysql_store.pymysql, "connect", side_effect=[failed, idle]):
            with self.assertRaises(ValueError), pool.lease():
                raise ValueError
            failed.close.assert_called_once_with()
            with pool.lease():
                pass
            with pool.lease() as reused:
                self.assertIs(reused, idle)
            pool.close()
            pool.close()
            idle.close.assert_called_once_with()

    def test_boss_reads_one_pool_in_publication_order(self):
        from unittest.mock import MagicMock
        from database import core, activities
        from game import draw_pools, draw_settings
        from database.mysql_store import Session
        for mode, suffix in (("panel", ""), ("grant", " FOR SHARE"), ("admin", " FOR UPDATE")):
            raw = MagicMock()
            db = Session(raw)
            cursor = raw.cursor.return_value
            cursor.fetchone.side_effect = [(1, "boss", "Boss", "", None, None, 1), (120, 17)]
            if mode != "panel":
                db.begin(write=True)
            if mode == "grant":
                from game import gacha as draws
                with self.assertRaises(draws.BossUnavailable):
                    draws.boss_pool(activities.Activities(db), {}, 1, 100)
            elif mode == "admin":
                draw_settings.read(db, "boss")
            else:
                draw_pools.boss_configuration(db)
            calls = cursor.execute.call_args_list
            self.assertEqual(len(calls), 3)
            for call, table in zip(calls, ("draw_pool_config", "draw_members", "boss_offer")):
                sql, args = call.args
                self.assertIn(f"FROM {table} WHERE", " ".join(sql.split()))
                self.assertEqual(args, (1,) if table == "boss_offer" else ("boss",))
                self.assertEqual(sql.partition(" FOR ")[1] + sql.partition(" FOR ")[2], suffix)

    def test_game_rejects_remote_mysql(self):
        from database.mysql_store import Pool
        with self.assertRaises(ValueError):
            Pool(host="example.invalid", port=3306, user="test", password="test", database="test")

    def test_login_and_inventory_lock_and_bind_values(self):
        from unittest.mock import MagicMock
        from database import core
        from database.inventory import InventoryTransaction
        from database.activities import Activities
        from database.mysql_store import Session
        raw = MagicMock()
        db = Session(raw)
        cursor = raw.cursor.return_value
        db.begin(write=True)
        InventoryTransaction(db).mobage_device("device")
        calls = cursor.execute.call_args_list
        self.assertIn("ON DUPLICATE KEY", calls[0].args[0])
        self.assertTrue(calls[1].args[0].endswith("FOR UPDATE"))
        self.assertEqual(calls[1].args[0].count("FOR UPDATE"), 1)
        cursor.fetchone.return_value = (2147483647, 7)
        with self.assertRaisesRegex(LookupError, "incompatible"):
            player_fixtures.grant_item(Activities(db), "1", 7, "item", 1, 2)
        self.assertIn("FOR UPDATE", calls[-1].args[0])
        cursor.rowcount = 0
        with self.assertRaisesRegex(LookupError, "missing item"):
            consume_item(Activities(db), "1", 7, 1)
        self.assertNotIn("RETURNING", calls[-1].args[0])
        self.assertEqual(calls[-1].args[1], (1, "1", 7, 1))
        cursor.rowcount = 1
        cursor.fetchone.return_value = (0, 45)
        self.assertEqual(consume_item(Activities(db), "1", 7, 1), 45)
        self.assertEqual(calls[-1].args[1], ("1", 7))
        self.assertIn("FOR UPDATE", calls[-1].args[0])
        db.rollback()
        self.assertFalse(db.write)
        db.allocate_account()
        self.assertIn("INSERT INTO mobage_accounts", calls[-1].args[0])

    def test_story_conflict_rolls_back_conditional_update(self):
        import json
        from unittest.mock import MagicMock
        from game import story_progress
        from database.mysql_store import MySQLDatabase
        from pathlib import Path
        pool = MagicMock()
        db = MySQLDatabase(pool, Path("."), Path("."))
        conn = pool.connection.return_value.__enter__.return_value
        conn.change.return_value.rowcount = 0
        with self.assertRaisesRegex(ValueError, "剧情已被"):
            snapshot = story_progress.StoryCatalog({}, {}, dict(revision=7, parts={}, actors={}, scripts={}))
            story_progress.save(db, snapshot, 7)
        model, changes = conn.change.call_args.args
        self.assertIs(model, tables.StoryEdits)
        self.assertEqual(conn.change.call_args.kwargs, dict(id=1, revision=7))
        self.assertEqual((changes["revision"], json.loads(changes["payload"])["revision"]), (8, 8))
        self.assertIs(conn.__exit__.call_args.args[0], ValueError)

    def test_story_catalog_loads_three_queries_in_one_lease(self):
        from unittest.mock import MagicMock
        from pathlib import Path
        from game import story_progress
        from database.mysql_store import MySQLDatabase
        pool = MagicMock()
        db = MySQLDatabase(pool, Path("."), Path("."))
        conn = pool.connection.return_value.__enter__.return_value
        conn.get.return_value = tables.StoryEdits(1, 7, '{"revision":7,"parts":{},"actors":{},"scripts":{}}')
        conn.find.side_effect = [[tables.StorySchedule(1, 0, '{"stage_info":{}}')], [tables.StoryActors(2, '{"name":"A"}')]]
        snapshot = story_progress.catalog(db)
        pool.connection.assert_called_once_with()
        self.assertEqual(conn.find.call_count, 2)
        conn.get.assert_called_once_with(tables.StoryEdits, id=1)
        self.assertEqual(snapshot.edits["revision"], 7)
        self.assertIn(1, snapshot.parts)
        self.assertEqual(snapshot.actors[2]["name"], "A")
