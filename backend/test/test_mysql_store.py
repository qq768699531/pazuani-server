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

    def test_remote_requires_ca(self):
        from database.mysql_store import Pool
        with self.assertRaises(ValueError):
            Pool(host="example.invalid", port=3306, user="test", password="test", database="test")
