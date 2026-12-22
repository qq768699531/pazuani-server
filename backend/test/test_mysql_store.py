"""Offline checks for the MySQL adapter."""
import unittest


class MySQLTests(unittest.TestCase):
    def test_runtime_table_provisioning_is_limited_to_known_additions(self):
        from unittest import mock
        from database.mysql_store import MYSQL, Pool, TABLES
        pool = mock.MagicMock()
        cursor = pool.lease.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        additions = {"chara_boost", "chara_boost_revision", "login_rewards",
                       "gift_campaigns", "gift_rewards", "gift_revision", "gift_materials"}
        for missing in (additions, additions | {"character_instances"}, set()):
            cursor.reset_mock()
            cursor.fetchall.return_value = [(t, "InnoDB") for t in TABLES - missing]
            Pool.ensure_runtime_tables(pool)
            created = [call.args[0] for call in cursor.execute.call_args_list if call.args[0].startswith("CREATE")]
            self.assertEqual(created, [MYSQL["initialize_" + name] for name in sorted(additions)]
                             if missing == additions else [])

    def test_placeholder_order(self):
        from database.mysql_store import _bind
        self.assertEqual(_bind("SELECT ?2,?1,?2,? WHERE 'x' LIKE 'x%'"),
                         ("SELECT %s,%s,%s,%s WHERE 'x' LIKE 'x%%'", [1, 0, 1, 2]))

    def test_snapshot_reader_preserves_outer_update_locks(self):
        from unittest.mock import MagicMock
        from database import core
        from database.mysql_store import Session
        raw = MagicMock()
        db = Session(raw)
        db.execute(core._sql("begin_write_transaction"))
        reader = core.snapshot_reader(db)
        reader.execute(core._sql("_require_save_01"), ("1",))
        db.execute(core._sql("_require_save_01"), ("1",))
        first, second = raw.cursor.return_value.execute.call_args_list
        self.assertEqual(first.args[0] + " FOR UPDATE", second.args[0])
        with self.assertRaises(ValueError):
            reader.execute("DELETE FROM player_saves")

    def test_reward_config_shared_but_admin_and_player_updates_exclusive(self):
        from unittest.mock import MagicMock
        from database import core, gift_store, login_rewards
        from database.gacha import GachaTransaction
        from database.mysql_store import Session
        db = Session(MagicMock())
        db.execute(core._sql("begin_write_transaction"))
        config = gift_store.claim_reader(db)
        GachaTransaction(db).grace_capability(7)
        gift_store.campaigns(config, 100)
        gift_store.items(config)
        gift_store.materials(config)
        login_rewards.schedule(config, "2026-12")
        login_rewards.schedule(db, "2026-12")
        gift_store.item_balance(db, "1", 2)
        calls = db.db.cursor.return_value.execute.call_args_list
        self.assertEqual([call.args[0].split()[-1] for call in calls],
                         ["SHARE"] * 6 + ["UPDATE"] * 2)

    def test_remote_requires_ca(self):
        from database.mysql_store import Pool
        with self.assertRaises(ValueError):
            Pool(host="example.invalid", port=3306, user="test", password="test", database="test")

    def test_login_lock_and_inventory_statements_use_operation_names(self):
        from unittest.mock import MagicMock
        from database import core
        from database.inventory import InventoryTransaction
        from database.activities import Activities
        from database.mysql_store import Session
        raw = MagicMock()
        db = Session(raw)
        cursor = raw.cursor.return_value
        db.execute(core.Statement("begin_write_transaction", "different transaction spelling"))
        InventoryTransaction(db).mobage_device("device")
        calls = cursor.execute.call_args_list
        self.assertIn("ON DUPLICATE KEY", calls[0].args[0])
        self.assertTrue(calls[1].args[0].endswith("FOR UPDATE"))
        self.assertEqual(calls[1].args[0].count("FOR UPDATE"), 1)
        cursor.fetchone.return_value = (2147483647, 7)
        with self.assertRaisesRegex(LookupError, "incompatible"):
            Activities(db).grant_item("1", 7, "item", 1, 2)
        self.assertIn("FOR UPDATE", calls[-1].args[0])
        cursor.rowcount = 0
        with self.assertRaisesRegex(LookupError, "missing item"):
            Activities(db).consume("1", 7, 1)
        self.assertNotIn("RETURNING", calls[-1].args[0])
        self.assertEqual(calls[-1].args[1], (1, "1", 7, 1))
        cursor.rowcount = 1
        cursor.fetchone.return_value = (45,)
        self.assertEqual(Activities(db).consume("1", 7, 1), 45)
        self.assertEqual(calls[-1].args[1], ("1", 7))
        self.assertIn("FOR UPDATE", calls[-1].args[0])
        db.rollback()
        self.assertFalse(db.write)
        db.execute(core.Statement("create_mobage_account", "unrelated formatting"))
        self.assertIn("INSERT INTO mobage_accounts", calls[-1].args[0])

    def test_story_catalog_loads_three_queries_in_one_lease(self):
        from unittest.mock import MagicMock
        from pathlib import Path
        import story_progress
        from database.paths import MySQLDatabase
        pool = MagicMock()
        db = MySQLDatabase(pool, Path("."))
        conn = pool.connection.return_value.__enter__.return_value
        edits = MagicMock()
        edits.fetchone.return_value = ('{"revision":7,"parts":{},"actors":{},"scripts":{}}',)
        conn.execute.side_effect = [[(1, '{"stage_info":{}}')], [(2, '{"name":"A"}')], edits]
        snapshot = story_progress.catalog(db)
        pool.connection.assert_called_once_with()
        self.assertEqual(conn.execute.call_count, 3)
        self.assertEqual(snapshot.edits["revision"], 7)
        self.assertIn(1, snapshot.parts)
        self.assertEqual(snapshot.actors[2]["name"], "A")
