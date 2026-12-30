import tempfile
import unittest
from unittest import mock

from tests.fixtures import trace_sql
from database.core import connect
from tests.mysql_instance import seed_db, test_db
from game import character_definitions
from game import character_inventory
import database
import database.commander
import database.player
import database.restaurant
from game import gacha
from game import home_state
from game import mail
from game import numeric_rules
from game import preferences
from game import recovery
from game import server_clock
from admin import definitions as admin_database
from admin import player as state, pools as pool_forms
from . import fixtures


class PlayerStateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = test_db(directory.name)
        database.player.initialize_saves(self.path)
        database.restaurant.initialize_restaurant(self.path)
        preferences.initialize(self.path)
        gacha.initialize(self.path)
        mail.initialize(self.path)
        character_inventory.initialize(self.path)
        database.player.create_save(self.path, "one", 1)
        database.player.create_save(self.path, "two", 2)
        self.catalog = character_definitions.load(self.path)

    def test_existing_home_preferences_and_restaurant_roundtrip_and_conflicts(self):
        preferences.set_picture(self.path, "one", 0)
        home_state.save_settings(self.path, "one", "Original",
                                 dict(numeric_rules.load_home_menu(seed_db())["initial_settings"]))
        with database.restaurant.restaurant_transaction(self.path, write=True) as transaction:
            transaction.update_restaurant_fullness("one", 0.2)
        before = state.player_state(self.path, "one")
        for section, changes in (
                ("home", {"display_name": "Edited", "bgno": 5}),
                ("preferences", {"rem_gacha": True}),
                ("restaurant", {"manpuku_rate": 0.75})):
            previous = before[section]
            result = state.update_section(self.path, "one", section, changes, previous["revision"])
            self.assertEqual({key: result["values"][key] for key in changes}, changes)
            with self.assertRaisesRegex(ValueError, "changed since"):
                state.update_section(self.path, "one", section, changes, previous["revision"])
        self.path.mysql.verify()
        after = state.player_state(self.path, "one")
        self.assertEqual(after["home"]["values"]["display_name"], "Edited")
        self.assertEqual(preferences.get(self.path, "one")["rem_gacha"], 1)
        self.assertIsNone(state.player_state(self.path, "two")["preferences"])
        with self.assertRaises(LookupError):
            state.update_section(self.path, "two", "preferences", {"rem_gacha": True}, "missing")
        self.assertIsNone(state.player_state(self.path, "two")["home"])
        with self.assertRaises(LookupError):
            state.update_section(self.path, "two", "home", {"display_name": "new"}, "missing")

    def test_progress_updates_xp_and_resources_in_one_transaction_without_rewards(self):
        with database.commander.commander_transaction(self.path) as transaction:
            transaction.initialize_commander_experience("one", 0)
            rules = numeric_rules.load_recovery_rules(seed_db())
            commander = numeric_rules.load_commander_progression(seed_db())
            from game import commander_state
            policy = commander_state.recovery_rules(commander["initial_level"], rules)
            recovery.initialize_in_transaction(transaction, "one", policy, 1, 0)
        before = state.player_state(self.path, "one")["progress"]
        with mock.patch.object(server_clock, "unix_seconds", return_value=2000000000):
            result = state.update_section(self.path, "one", "progress",
                {"experience": "1000", "stamina": 2, "bp": 1}, before["revision"])
        self.assertEqual(result["values"], {"experience": "1000", "stamina": 2, "bp": 1})
        with self.assertRaises(ValueError):
            state.update_section(self.path, "one", "progress",
                {"experience": "2000", "stamina": 2147483647}, result["revision"])
        self.assertEqual(state.player_state(self.path, "one")["progress"], result)
        with self.assertRaisesRegex(ValueError, "changed since"):
            state.update_section(self.path, "one", "progress", {"bp": 0}, before["revision"])

    def test_preference_update_reads_only_its_section(self):
        preferences.set_picture(self.path, "one", 0)
        before = state.player_state(self.path, "one")["preferences"]
        queries = []
        with database.core.connect(self.path) as conn:
            with trace_sql(conn, queries), mock.patch.object(database.core, "connect", return_value=conn):
                saved = state.update_section(self.path, "one", "preferences", {"rem_gacha": True},
                                             before["revision"])
        self.assertEqual(saved, state.player_state(self.path, "one")["preferences"])
        reads = [q.lower() for q in queries if q.lstrip().upper().startswith("SELECT")]
        self.assertEqual(sum("player_preferences" in q for q in reads), 2)
        self.assertEqual(len(reads), 3, reads)

    def test_mail_without_reward_roundtrips_detail_version(self):
        mail.deliver(self.path, "one", "text", "Greetings", "Body", "2026-01-01T00:00:00Z", True)
        with database.core.connect(self.path) as conn, conn:
            conn.execute("DELETE FROM mail_rewards WHERE user_id=? AND uid=?", ("one", "text"))
        row = admin_database.player_detail(self.path, "one")["mail"][0]
        self.assertIsNone(row["claimed"])
        self.assertTrue(row["is_html"])
        self.assertFalse(row["opened"])
        saved = state.update_mail(self.path, "one", "text", {"body": "Edited", "opened": True}, row["revision"])
        self.assertEqual((saved["opened"], saved["body"]), (True, "Edited"))
        self.assertEqual({"uid": "text", **saved}, admin_database.player_detail(self.path, "one")["mail"][0])
        with self.assertRaisesRegex(ValueError, "only unclaimed"):
            state.update_mail(self.path, "one", "text", {"money": 1}, saved["revision"])

    def test_admin_can_mark_plain_mail_read_but_cannot_hide_currency(self):
        for uid, rewards in (("plain", {}), ("coin", dict(money=2)), ("orb", dict(anitama=1))):
            mail.deliver(self.path, "one", uid, "Title", "Body", "2026-01-01T00:00:00Z", False, **rewards)
        rows = {m["uid"]: m for m in admin_database.player_detail(self.path, "one")["mail"]}
        for uid in ("coin", "orb"):
            with self.assertRaisesRegex(ValueError, "unclaimed"):
                state.update_mail(self.path, "one", uid, dict(opened=True), rows[uid]["revision"])
        with self.assertRaisesRegex(ValueError, "unclaimed"):
            state.update_mail(self.path, "one", "plain", dict(opened=True, money=1), rows["plain"]["revision"])
        saved = state.update_mail(self.path, "one", "plain", dict(opened=True), rows["plain"]["revision"])
        self.assertTrue(saved["opened"])
        self.assertEqual(mail.open_mail(self.path, "one", "coin")["money"], 2)
        self.assertEqual(mail.open_all(self.path, "one")["anitama"], 1)

    def test_mail_edit_preserves_claims_and_rejects_stale_content(self):
        mail.deliver(self.path, "one", "mail", "Subject", "Body", "2026-01-01T00:00:00Z", False, money=5)
        row = admin_database.player_detail(self.path, "one")["mail"][0]
        changed = state.update_mail(self.path, "one", "mail", {"subject": "Changed", "money": 9}, row["revision"])
        with self.assertRaisesRegex(ValueError, "changed since"):
            state.update_mail(self.path, "one", "mail", {"body": "stale"}, row["revision"])
        claimed = mail.open_mail(self.path, "one", "mail")
        self.assertEqual(claimed["money"], 9)
        row = admin_database.player_detail(self.path, "one")["mail"][0]
        with self.assertRaisesRegex(ValueError, "only unclaimed"):
            state.update_mail(self.path, "one", "mail", {"money": 20}, row["revision"])
        state.update_mail(self.path, "one", "mail", {"opened": False, "body": "Updated"}, row["revision"])
        self.assertEqual(mail.open_mail(self.path, "one", "mail")["money"], 0)
        self.assertEqual(admin_database.player_detail(self.path, "one")["mail"][0]["body"], "Updated")
        self.assertNotEqual(changed["revision"], row["revision"])

    def test_editing_one_resource_or_same_level_xp_preserves_other_balances_and_partial_timers(self):
        with database.commander.commander_transaction(self.path) as transaction:
            transaction.initialize_commander_experience("one", 0)
            from game import commander_state
            rules = commander_state.recovery_rules(
                numeric_rules.load_commander_progression(seed_db())["initial_level"],
                numeric_rules.load_recovery_rules(seed_db()))
            recovery.initialize_in_transaction(transaction, "one", rules, 1, 0, now=100)
        previous = state.player_state(self.path, "one")["progress"]
        with mock.patch.object(server_clock, "unix_seconds", return_value=200):
            current = state.update_section(self.path, "one", "progress", {"bp": 1}, previous["revision"])
            state.update_section(self.path, "one", "progress", {"experience": "1"}, current["revision"])
        with database.commander.commander_transaction(self.path) as transaction:
            values = transaction.read("one")
        self.assertEqual(values[:4], (1, 100, 1, 200))

    def test_gacha_config_reaches_actual_parameters_draw_and_retry(self):
        character_inventory.initialize_starter_inventory(
            self.path, "one", character_definitions.stock_character(self.catalog, 1, db=seed_db()))
        fixtures.open_pool(self.path, "friend", [1])
        original = pool_forms.gacha_config(self.path)
        from unittest.mock import patch
        self.assertEqual(set(original["values"]), {"title", "description", "starts_at", "ends_at", "enabled", "daily_free"})
        for invalid in ({"amount": 0}, {"daily_free": True}, {"daily_free": -1}, {"daily_free": 2147483648}, {"enabled": 1}, {"max_inventory": 2}, {"starts_at": True},
                        {"starts_at": 100, "ends_at": 100}, {"ends_at": -1}):
            with self.assertRaises(ValueError):
                pool_forms.update_gacha_config(self.path, invalid, original["revision"])
        current = pool_forms.update_gacha_config(self.path, {"title": "Custom", "starts_at": 100, "ends_at": 200},
                                            original["revision"])
        with self.assertRaisesRegex(ValueError, "changed since"):
            pool_forms.update_gacha_config(self.path, {"title": "stale"}, original["revision"])
        gacha.initialize(self.path)
        self.assertEqual(pool_forms.gacha_config(self.path)["revision"], current["revision"])
        self.assertEqual(gacha.parameters(self.path)["friend"]["title"], "Custom")
        with patch("game.server_clock.unix_seconds", return_value=99), self.assertRaises(LookupError):
            gacha.draw(self.path, "one", 1, "early", catalog=self.catalog)
        with patch("game.server_clock.unix_seconds", return_value=100):
            result = gacha.draw(self.path, "one", 1, "request", catalog=self.catalog)
        with patch("game.server_clock.unix_seconds", return_value=200):
            self.assertEqual(gacha.draw(self.path, "one", 1, "request", catalog=self.catalog), result)
            with self.assertRaisesRegex(LookupError, "outside draw period"):
                gacha.draw(self.path, "one", 1, "new", catalog=self.catalog)
        pool_forms.update_gacha_config(self.path, {"starts_at": None, "ends_at": None, "enabled": True}, current["revision"])
        gacha.draw(self.path, "one", 1, "new", catalog=self.catalog)
        with connect(self.path) as db:
            count = db.execute("SELECT count(*) FROM information_schema.tables "
                               "WHERE table_schema=DATABASE() AND table_name='gacha_config'").fetchone()[0]
            self.assertEqual(count, 1)
        self.assertEqual(character_inventory.count(self.path, "one")["num"], 3)


if __name__ == "__main__":
    unittest.main()
