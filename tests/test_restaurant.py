from database.restaurant import RestaurantTransaction
from database.inventory import InventoryTransaction
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest import mock

from tests import definition_fixtures, inventory_fixtures, player_fixtures
from database import core, tables
from database.core import StorageConflict
from tests.mysql_instance import test_db
import database
import database.definitions
import database.player
from game import character_inventory, restaurant
from game import wallet
from . import fixtures
from .test_simulated_routes import SignedRequestCase


class RestaurantVisitTests(SignedRequestCase):
    def test_first_visits_do_not_block_another_commanders_meal(self):
        users = ("1", "2")
        for user in users:
            player_fixtures.mark_tutorial_complete(self.db, user)

        def both(action, **fields):
            ready = Barrier(2, timeout=10)

            def send(user):
                ready.wait()
                return self.post(action, user, **fields)

            with ThreadPoolExecutor(2) as pool:
                return list(pool.map(send, users))

        homes = both("request_restaurant_home", is_realtime_countdown_end=False)
        self.assertEqual([home["manpuku_rate"] for home in homes], [0, 0])
        visits = both("request_restaurant")
        self.assertEqual([visit["chara_name"] for visit in visits], [self.catalog[n]["name"] for n in (41, 73)])
        self.assertEqual(both("request_restaurant_exit"), [{}, {}])


class RestaurantTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = test_db(directory.name)
        self.now = datetime(2026, 12, 13, 15, 59, 58, tzinfo=timezone.utc)
        clock = mock.patch("game.server_clock.unix_seconds", return_value=int(self.now.timestamp()))
        clock.start()
        self.addCleanup(clock.stop)
        fixtures.create_saves(self.db, [("a", 1), ("b", 2)])
        self.starter = {"char_id": 1, "serial_no": 0, "lv": 1, "exp": 0, "awake_param": {},
                        "param": {"rarity_id": 0, "em_id": 1, "em_name": "角色一", "em_spat": {}, "em_cnat": {}, "em_cnat2": {}}}
        fixtures.publish_rarities(self.db, {1: self.starter})
        inventory_fixtures.initialize_starter_inventory(self.db, "a", self.starter)
        self.catalog = {
            1: {"name": "角色一", "model_id": 7, "param": dict(em_hpmax=100, em_atmax=80, em_remax=40)},
            2: {"name": "角色二", "model_id": 8},
        }

    def state(self, user_id):
        with core.transaction(self.db, RestaurantTransaction, write=False) as transaction:
            return transaction.state(user_id)

    def set_fullness(self, user_id, rate):
        with core.transaction(self.db, RestaurantTransaction) as transaction:
            transaction.update_restaurant_fullness(user_id, rate)

    def test_admin_fullness_is_effective_today_without_reopening_rewards(self):
        from admin import player as admin_player
        from game import preferences
        self.set_fullness("a", 0.3)
        day = int(self.now.timestamp()) // 86400
        with core.transaction(self.db, RestaurantTransaction) as tx:
            tx.put("a", "meal.day", day - 3)
            tx.put("a", "meal.paid", day)
        section = admin_player.player_state(self.db, "a")["restaurant"]
        section = admin_player.update_section(
            self.db, "a", "restaurant", {"realtime_countdown_end": True}, section["revision"])
        with core.transaction(self.db, RestaurantTransaction, write=False) as tx:
            self.assertIsNone(tx.value("a", "meal.decay_through", None))
        admin_player.update_section(self.db, "a", "restaurant", {"manpuku_rate": 1}, section["revision"])
        self.assertEqual(restaurant.home(self.db, "a", False, now=self.now)["reduce_gauge_rate"], 0)
        self.assertEqual(self.state("a")[0], 1)
        previous = admin_player.player_state(self.db, "a")["restaurant"]
        self.assertFalse(restaurant.details(self.db, "a", self.catalog)["is_reward_get"])
        with self.assertRaisesRegex(ValueError, "changed since"):
            admin_player.update_section(self.db, "a", "restaurant", {"manpuku_rate": 0.1}, previous["revision"])
        current = admin_player.player_state(self.db, "a")["restaurant"]
        admin_player.update_section(self.db, "a", "restaurant", {"manpuku_rate": 0.7}, current["revision"])
        self.assertEqual(restaurant.exit_restaurant(self.db, "a", now=self.now), {})
        self.assertAlmostEqual(restaurant.home(self.db, "a", False, now=self.now + timedelta(days=2))[
            "reduce_gauge_rate"], 0.2)

    def test_home_has_exact_wire_fields_and_parseable_utc_date(self):
        local_time = self.now.astimezone(timezone(timedelta(hours=8)))
        result = restaurant.home(self.db, "a", False, now=local_time)
        self.assertEqual(result, {
            "is_reduce_gauge": False, "is_count_down": False, "is_event": False,
            "reduce_gauge_rate": 0.0, "manpuku_rate": 0.0,
            "server_date": "2026-12-13 15:59:58",
        })
        self.assertEqual(datetime.strptime(result["server_date"], "%Y-%m-%d %H:%M:%S"),
                         self.now.replace(tzinfo=None))
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertEqual(self.state("a"), (0, result["server_date"], None, 0))
        self.assertIsNone(self.state("b"))

    def test_home_preserves_persistent_fullness_and_countdown_is_not_a_grant(self):
        restaurant.home(self.db, "a", False, now=self.now)
        self.set_fullness("a", 0.75)
        tomorrow = self.now + timedelta(days=1)
        result = restaurant.home(self.db, "a", True, now=tomorrow)
        self.assertEqual(result["manpuku_rate"], 0.75)
        self.assertFalse(result["is_reduce_gauge"])
        self.assertTrue(result["is_count_down"])
        self.assertEqual(self.state("a"), (0.75, "2026-12-14 15:59:58", None, 1))
        restaurant.home(self.db, "a", False, now=tomorrow)
        self.assertEqual(self.state("a")[0], 0.75)
        self.assertEqual(self.state("a")[3], 0)

    def test_exit_persists_without_changing_fullness_or_home_state(self):
        restaurant.home(self.db, "a", True, now=self.now)
        self.set_fullness("a", 0.5)
        self.assertIsNone(restaurant.exit_restaurant(self.db, "a", now=self.now))
        restaurant.details(self.db, "a", self.catalog)
        later = self.now + timedelta(seconds=1)
        self.assertEqual(restaurant.exit_restaurant(self.db, "a", now=later), {})
        self.assertEqual(restaurant.exit_restaurant(self.db, "a", now=later), {})
        self.assertEqual(self.state("a"), (
            0.5, "2026-12-13 15:59:58", "2026-12-13 15:59:59", 1,
        ))
        self.assertIsNone(restaurant.exit_restaurant(self.db, "b", now=later))
        self.assertIsNone(self.state("b"))

    def test_missing_save_and_bad_input_do_not_create_state(self):
        self.assertIsNone(restaurant.home(self.db, "missing", False, now=self.now))
        self.assertIsNone(restaurant.exit_restaurant(self.db, "missing", now=self.now))
        self.assertIsNone(self.state("missing"))
        for flag in (0, 1, "false", None, [], {}):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                restaurant.home(self.db, "a", flag, now=self.now)
        restaurant.details(self.db, "a", self.catalog)
        for now in (self.now.replace(tzinfo=None), "2026-12-13", 1):
            with self.subTest(now=now), self.assertRaises(ValueError):
                restaurant.home(self.db, "a", False, now=now)
            with self.subTest(now=now), self.assertRaises(ValueError):
                restaurant.exit_restaurant(self.db, "a", now=now)
        self.assertIsNone(self.state("a"))

    def test_atomic_failure_and_concurrent_first_visits(self):
        with mock.patch.object(RestaurantTransaction, "record_restaurant_home",
                               side_effect=StorageConflict("rejected")):
            with self.assertRaises(StorageConflict):
                restaurant.home(self.db, "a", False, now=self.now)
        self.assertIsNone(self.state("a"))
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(
                lambda _: restaurant.home(self.db, "a", True, now=self.now), range(8)
            ))
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(self.state("a"), (0, "2026-12-13 15:59:58", None, 1))

    def test_initialization_is_repeatable_and_deletion_clears_state(self):
        restaurant.home(self.db, "a", False, now=self.now)
        for rate in (-0.01, 1.01, "bad"):
            with self.subTest(rate=rate), self.assertRaises(StorageConflict):
                self.set_fullness("a", rate)
        self.assertTrue(player_fixtures.delete_save(self.db, "a"))
        self.assertIsNone(self.state("a"))

    def seed_food(self, *, money=0, anitama=0, num=2):
        fixtures.insert_wallet(self.db, "a", money, anitama)
        fixtures.insert_wallet(self.db, "b", 999, 10)
        for user_id in ("a", "b"):
            for item_id in range(51, 55):
                player_fixtures.put_item(self.db, user_id, item_id, num, 0, "", "", 0, 0)

    def resources(self, user_id="a"):
        with core.transaction(self.db, InventoryTransaction, write=False) as transaction:
            balance = transaction.wallet_balance(user_id)
        return balance, [(row[0], row[1]) for row in database.player.items(self.db, user_id)]

    def test_detail_requires_character_catalog_and_give_requires_entry(self):
        self.assertIsNone(restaurant.give(self.db, "a", 0))
        for catalog in (None, {}):
            with self.subTest(catalog=catalog), self.assertRaises(LookupError):
                restaurant.details(self.db, "a", catalog)
        for character in ({"name": "", "model_id": 1}, {"name": "x", "model_id": True}):
            with self.subTest(character=character), self.assertRaises(ValueError):
                restaurant.details(self.db, "a", {1: character})
        result = restaurant.details(self.db, "a", self.catalog)
        self.assertEqual(result, {
            "manpuku_rate": 0.0, "model_id": 7, "chara_name": "角色一",
            "gauge_red_white_limit": 100, "gauge_red_limit": 80,
            "gauge_orange_limit": 60, "gauge_yellow_limit": 40,
            "gauge_white_limit": 20, "gauge_black_limit": 0,
            "odango_price": 50_000_000, "is_reward_get": False, "is_reduce_gauge": False,
            "reduce_gauge_rate": 0.0, "reward": None,
            "add_param": {"hp_max": 5, "attack_max": 4, "recovery_max": 2},
        })
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertIsNone(self.state("a"))
        self.assertIsNone(restaurant.details(
            self.db, "missing", self.catalog,
        ))
        self.assertIsNone(restaurant.give(
            self.db, "missing", 0,
        ))

    def test_odango_and_all_food_types_debit_exact_shared_resources(self):
        self.seed_food(money=50_000_000)
        restaurant.details(self.db, "a", self.catalog)
        other = self.resources("b")
        result = restaurant.give(self.db, "a", 0)
        self.assertEqual(result, {"manpuku_rate": 0.1, "osyokujiType": 0, "reward": None})
        self.assertEqual(self.resources()[0], (0, 0))
        self.assertEqual(self.resources()[1], [(51, 2), (52, 2), (53, 2), (54, 2)])
        for meal, gain in ((1, 0.2), (2, 0.3), (3, 0.4), (4, 0.5)):
            with self.subTest(meal=meal):
                self.set_fullness("a", 0)
                result = restaurant.give(self.db, "a", meal)
                self.assertEqual(result, {
                    "manpuku_rate": gain, "osyokujiType": meal, "reward": None,
                })
                self.assertEqual(dict(self.resources()[1])[50 + meal], 1)
                self.assertEqual(restaurant.details(
                    self.db, "a", self.catalog,
                )["manpuku_rate"], gain)
                self.assertEqual(restaurant.home(
                    self.db, "a", False, now=self.now,
                )["manpuku_rate"], gain)
        self.assertEqual(self.resources("b"), other)

    def test_fullness_cap_preserves_visits_and_grants_once(self):
        self.seed_food(money=50_000_000, anitama=3)
        restaurant.home(self.db, "a", True, now=self.now)
        restaurant.details(self.db, "a", self.catalog)
        self.assertEqual(restaurant.exit_restaurant(self.db, "a", now=self.now), {})
        self.assertIsNone(restaurant.give(self.db, "a", 4))
        restaurant.details(self.db, "a", self.catalog)
        self.set_fullness("a", 0.9)
        result = restaurant.give(self.db, "a", 4)
        self.assertEqual(result, {
            "manpuku_rate": 0.8, "osyokujiType": 4,
            "reward": dict(name="あに玉", num=1, icon_id=183, isAnitama=True),
        })
        self.assertEqual(self.resources()[0], (50_000_000, 4))
        self.assertEqual(dict(self.resources()[1])[54], 1)
        self.assertEqual(self.state("a"), (
            0.8, "2026-12-13 15:59:58", "2026-12-13 15:59:58", 1,
        ))
        # 同日补满不重复发奖，也不再扣减。
        refill = restaurant.give(self.db, "a", 1)
        self.assertEqual(refill["manpuku_rate"], 1.0)
        self.assertIsNone(refill["reward"])
        before = self.resources()
        for meal in range(5):
            with self.subTest(meal=meal), self.assertRaises(LookupError):
                restaurant.give(self.db, "a", meal)
        self.assertEqual(self.resources(), before)
        self.assertFalse(restaurant.details(
            self.db, "a", self.catalog,
        )["is_reward_get"])
        self.assertEqual(restaurant.home(
            self.db, "a", True, now=self.now + timedelta(days=1),
        )["manpuku_rate"], 1.0)

    def test_full_on_entry_pays_once_and_reduces_gauge(self):
        self.set_fullness("a", 1)
        self.seed_food()
        first = restaurant.details(self.db, "a", self.catalog)
        self.assertEqual(first["reward"], dict(name="あに玉", num=1, icon_id=183, isAnitama=True))
        self.assertTrue(first["is_reward_get"])
        self.assertEqual(first["manpuku_rate"], 1.0)
        self.assertEqual(self.state("a")[0], 0.8)
        self.assertEqual(first["reduce_gauge_rate"], 0.2)
        again = restaurant.details(self.db, "a", self.catalog)
        self.assertIsNone(again["reward"])
        self.assertFalse(again["is_reward_get"])
        self.assertEqual(again["manpuku_rate"], 0.8)
        self.assertEqual(self.resources()[0], (0, 1))

    def test_bonus_rounds_like_the_client_and_missed_day_precedes_reward(self):
        param = dict(em_hpmax=519, em_atmax=319, em_remax=119)
        self.catalog[1]["param"] = param
        self.set_fullness("a", 1)
        with core.transaction(self.db, RestaurantTransaction) as tx:
            tx.put("a", "meal.day", int(self.now.timestamp()) // 86400 - 2)
        result = restaurant.details(self.db, "a", self.catalog)
        self.assertEqual(result["manpuku_rate"], 0.8)
        self.assertFalse(result["is_reward_get"])
        self.assertIsNone(result["reward"])
        self.assertEqual(result["reduce_gauge_rate"], 0)
        self.assertEqual(result["add_param"], dict(hp_max=25, attack_max=15, recovery_max=5))
        self.assertEqual(restaurant._bonus(param, 0.5), dict(hp_max=13, attack_max=8, recovery_max=3))
        # ARM64 FMUL 的单精度结果是 15.000000953674316，FCVTPS 向上取整为 16。
        self.assertEqual(restaurant._bonus(param, 0.6), dict(hp_max=16, attack_max=9, recovery_max=3))

    def test_first_team_leader_identity_and_bonus(self):
        self.seed_food()
        restaurant.details(self.db, "a", self.catalog)
        inventory_fixtures.grant(self.db, "a", dict(self.starter, serial_no=1))
        restaurant.give(self.db, "a", 4)
        self.catalog[1]["param"] = dict(em_hpmax=500, em_atmax=300, em_remax=100)
        detail = restaurant.details(self.db, "a", self.catalog)
        self.assertEqual(detail["add_param"], dict(hp_max=25, attack_max=15, recovery_max=5))

        def team(table, serial):
            return {"tblId": table, "slotList": [{"id": 1, "sn": serial}]}

        inventory_fixtures.save_formation(self.db, "a", 1, [team(1, 1), team(0, 0)])
        self.assertEqual(self.state("a")[0], 0.5)
        inventory_fixtures.save_formation(self.db, "a", None, [team(0, 1)])
        self.assertEqual(self.state("a")[0], 0)
        before = self.resources()
        self.assertIsNone(restaurant.give(self.db, "a", 4))
        self.assertEqual(self.resources(), before)
        self.assertIsNone(restaurant.exit_restaurant(self.db, "a", now=self.now))
        inventory_fixtures.save_formation(self.db, "a", None, [team(0, 0)])
        self.assertIsNone(restaurant.exit_restaurant(self.db, "a", now=self.now))
        inventory_fixtures.save_formation(self.db, "a", None, [team(0, 1)])
        self.assertIsNone(character_inventory.read_character_settings(self.db, "a", 1, 1))
        with core.transaction(self.db) as db:
            db.add(tables.StarterSelections("a", 0))
        self.assertTrue(character_inventory.read_character_settings(self.db, "a", 1, 1)["is_restaurant"])
        self.assertFalse(character_inventory.read_character_settings(self.db, "a", 1, 0)["is_restaurant"])
        inventory_fixtures.save_formation(self.db, "a", None, [{"tblId": 0, "slotList": []}])
        before = self.resources()
        self.assertIsNone(restaurant.give(self.db, "a", 4))
        self.assertEqual(self.resources(), before)

    def test_clock_resets_by_entering_exiting_or_eating_but_not_at_home(self):
        self.seed_food(num=4)
        restaurant.details(self.db, "a", self.catalog)
        restaurant.give(self.db, "a", 4)

        def home(days):
            return restaurant.home(self.db, "a", False, now=self.now + timedelta(days=days))

        self.assertFalse(home(0)["is_count_down"])
        self.assertTrue(home(1)["is_count_down"])
        first_home = home(2)
        self.assertEqual((first_home["manpuku_rate"], first_home["reduce_gauge_rate"]), (0.5, 0.2))
        self.assertTrue(first_home["is_count_down"])
        self.assertEqual(home(2)["manpuku_rate"], 0.3)
        with mock.patch("game.server_clock.unix_seconds", return_value=int(self.now.timestamp()) + 172800):
            first = restaurant.details(self.db, "a", self.catalog)
            self.assertEqual(first["reduce_gauge_rate"], 0.0)
            second = restaurant.details(self.db, "a", self.catalog)
            self.assertFalse(second["is_reduce_gauge"])
        self.assertFalse(home(2)["is_count_down"])
        restaurant.exit_restaurant(self.db, "a", now=self.now + timedelta(days=3))
        self.assertFalse(home(3)["is_count_down"])
        self.assertEqual(home(4)["manpuku_rate"], 0.3)
        last = home(7)
        self.assertEqual((last["manpuku_rate"], last["reduce_gauge_rate"]), (0.3, 0.3))
        self.assertFalse(last["is_count_down"])
        self.assertEqual(home(7)["manpuku_rate"], 0)

    def test_home_settles_each_missed_utc_day_once_without_resetting_meal(self):
        self.set_fullness("a", 0.95)
        restaurant.details(self.db, "a", self.catalog)
        self.assertEqual(restaurant.exit_restaurant(self.db, "a", now=self.now), {})
        midnight = datetime(2026, 12, 15, tzinfo=timezone.utc)
        before = restaurant.home(self.db, "a", True, now=midnight - timedelta(seconds=1))
        self.assertTrue(before["is_count_down"])
        self.assertFalse(before["is_reduce_gauge"])
        with ThreadPoolExecutor(max_workers=4) as pool:
            replies = list(pool.map(lambda flag: restaurant.home(
                self.db, "a", flag, now=midnight), [False, True] * 4))
        self.assertEqual(sum(r["is_reduce_gauge"] for r in replies), 1)
        for reply in replies:
            self.assertTrue(reply["is_count_down"])
            self.assertAlmostEqual(reply["manpuku_rate"] - reply["reduce_gauge_rate"], 0.75)
        self.assertEqual(self.state("a")[0], 0.75)
        later = restaurant.home(self.db, "a", False, now=midnight + timedelta(days=2))
        self.assertEqual((later["manpuku_rate"], later["reduce_gauge_rate"]), (0.75, 0.4))
        self.assertEqual(self.state("a")[0], 0.35)
        self.assertIsNone(restaurant.home(self.db, "b", True, now=midnight))
        self.assertIsNone(self.state("b"))

    def test_failed_decay_rolls_back_home_timestamp_and_fullness(self):
        self.set_fullness("a", 0.6)
        restaurant.details(self.db, "a", self.catalog)
        self.assertEqual(restaurant.exit_restaurant(self.db, "a", now=self.now), {})
        before = self.state("a")
        later = self.now + timedelta(days=2)
        with mock.patch.object(RestaurantTransaction, "put",
                               side_effect=StorageConflict("rejected")):
            with self.assertRaises(StorageConflict):
                restaurant.home(self.db, "a", True, now=later)
        self.assertEqual(self.state("a"), before)
        self.assertEqual(restaurant.home(self.db, "a", True, now=later)["reduce_gauge_rate"], 0.2)

    def test_meal_decay_and_daily_reward(self):
        self.seed_food(money=500_000_000)
        with mock.patch("game.server_clock.unix_seconds", return_value=86400):
            restaurant.details(self.db, "a", self.catalog)
            for _ in range(10):
                restaurant.give(self.db, "a", 0)
        with mock.patch("game.server_clock.unix_seconds", return_value=172800):
            for _ in range(2):
                detail = restaurant.details(self.db, "a", self.catalog)
                self.assertEqual(detail["manpuku_rate"], 0.8)
            self.assertTrue(restaurant.give(self.db, "a", 4)["reward"])
        self.assertEqual(self.resources()[0], (0, 2))

    def test_insufficient_resources_and_bad_inputs_do_not_mutate(self):
        self.seed_food(money=49_999_999, anitama=restaurant.MAX_INT, num=0)
        restaurant.details(self.db, "a", self.catalog)
        before = self.resources()
        for meal in range(5):
            with self.subTest(meal=meal), self.assertRaises(LookupError):
                restaurant.give(self.db, "a", meal)
        for meal in (-1, 5, "1", True, None, 1.5):
            with self.subTest(meal=meal), self.assertRaises(ValueError):
                restaurant.give(self.db, "a", meal)
        self.assertIsNone(self.state("a"))
        self.assertEqual(self.resources(), before)

    def test_write_failure_rolls_back_food_debit(self):
        self.seed_food(money=50_000_000)
        restaurant.details(self.db, "a", self.catalog)
        self.set_fullness("a", 0.9)
        before = self.resources()
        with mock.patch.object(RestaurantTransaction, "update_restaurant_fullness",
                               side_effect=StorageConflict("rejected")):
            for meal in (0, 4):
                with self.subTest(meal=meal), self.assertRaises(StorageConflict):
                    restaurant.give(self.db, "a", meal)
        self.assertEqual(self.resources(), before)
        self.assertEqual(self.state("a")[0], 0.9)

    def test_concurrent_last_food_and_last_money_cannot_double_spend(self):
        self.seed_food(money=50_000_000, num=1)
        restaurant.details(self.db, "a", self.catalog)

        def attempt(meal):
            try:
                return restaurant.give(self.db, "a", meal)
            except LookupError:
                return None

        for meal in (0, 4):
            with self.subTest(meal=meal), ThreadPoolExecutor(max_workers=4) as executor:
                results = list(executor.map(attempt, [meal] * 4))
            self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(self.resources()[0], (0, 0))
        self.assertEqual(dict(self.resources()[1])[54], 0)
        self.assertEqual(self.state("a")[0], 0.6)

    def test_decimal_increments_reach_full_without_creating_unneeded_wallet(self):
        self.seed_food(money=500_000_000)
        restaurant.details(self.db, "a", self.catalog)
        for _ in range(10):
            result = restaurant.give(self.db, "a", 0)
        self.assertEqual(result["manpuku_rate"], 0.8)
        self.assertEqual(self.resources()[0], (0, 1))
        with core.transaction(self.db, InventoryTransaction) as transaction:
            player_fixtures.remove_wallet(transaction, "a")
        self.set_fullness("a", 0.8)
        result = restaurant.give(self.db, "a", 1)
        self.assertIsNone(result["reward"])
        self.assertIsNone(self.resources()[0])

    def test_cross_day_exit_retry_does_not_reset_new_day(self):
        self.set_fullness("a", 0.9)
        restaurant.details(self.db, "a", self.catalog)
        later = self.now + timedelta(days=2)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: restaurant.exit_restaurant(self.db, "a", now=later), range(6)))
        self.assertEqual(results, [{}] * 6)
        before = self.state("a")
        self.assertEqual(before, (0.7, None, "2026-12-15 15:59:58", 0))
        tomorrow = later + timedelta(days=1)
        self.assertEqual(restaurant.exit_restaurant(self.db, "a", now=tomorrow), {})
        self.assertEqual(self.state("a"), before)
        self.assertTrue(restaurant.home(self.db, "a", False, now=tomorrow)["is_count_down"])

    def test_daily_full_reward_overflow_retry_and_concurrency(self):
        self.seed_food(anitama=restaurant.MAX_INT)
        self.set_fullness("a", 1)
        result = restaurant.details(self.db, "a", self.catalog)
        self.assertIsNone(result["reward"])
        self.assertFalse(result["is_reduce_gauge"])
        self.assertEqual(self.state("a")[0], 1)
        with core.transaction(self.db, RestaurantTransaction) as tx:
            wallet.change(tx, "a", anitama=-1)
        with ThreadPoolExecutor(max_workers=4) as pool:
            replies = list(pool.map(lambda _: restaurant.details(self.db, "a", self.catalog), range(6)))
        self.assertEqual(sum(r["is_reward_get"] for r in replies), 1)
        self.assertTrue(all(r["is_reward_get"] == (r["reward"] is not None) for r in replies))
        self.assertEqual(self.state("a")[0], 0.8)
        self.assertEqual(self.resources()[0][1], restaurant.MAX_INT)

    def test_visit_rollback_and_home_then_exit(self):
        self.seed_food()
        self.set_fullness("a", 1)
        with mock.patch.object(RestaurantTransaction, "update_restaurant_fullness",
                               side_effect=StorageConflict("rejected")):
            with self.assertRaises(StorageConflict):
                restaurant.details(self.db, "a", self.catalog)
        self.assertEqual(self.resources()[0], (0, 0))
        self.assertIsNone(restaurant.exit_restaurant(self.db, "a", now=self.now))
        self.assertTrue(restaurant.details(self.db, "a", self.catalog)["is_reward_get"])
        later = self.now + timedelta(days=2)
        self.assertTrue(restaurant.home(self.db, "a", False, now=later)["is_reduce_gauge"])
        with mock.patch.object(RestaurantTransaction, "put",
                               side_effect=StorageConflict("rejected")):
            with self.assertRaises(StorageConflict):
                restaurant.exit_restaurant(self.db, "a", now=later)
        self.assertIsNone(self.state("a")[2])
        self.assertEqual(restaurant.exit_restaurant(self.db, "a", now=later), {})
        self.assertEqual(self.state("a")[0], 0.6)
        self.assertEqual(self.resources()[0], (0, 1))

    def test_give_uses_configured_gain_and_rejects_zero_before_debit(self):
        self.seed_food()
        restaurant.details(self.db, "a", self.catalog)
        rules = database.definitions.read_rules(self.db, "economy_rules")
        rules["restaurant"]["fullness_gains"][2] = 0.17
        rules["restaurant"]["fullness_gains"][3] = 0
        definition_fixtures.save_rules(self.db, "economy_rules", rules)
        self.assertEqual(restaurant.give(self.db, "a", 2)["manpuku_rate"], 0.17)
        before = self.resources()
        with self.assertRaises(restaurant.InvalidMealRules):
            restaurant.give(self.db, "a", 3)
        self.assertEqual(self.resources(), before)
        self.assertEqual(self.state("a")[0], 0.17)

    def test_give_across_utc_midnight_uses_unsettled_days_and_keeps_visit(self):
        self.seed_food()
        self.set_fullness("a", 0.6)
        restaurant.details(self.db, "a", self.catalog)
        later = self.now + timedelta(days=2)
        with mock.patch("game.server_clock.unix_seconds", return_value=int(later.timestamp())):
            self.assertEqual(restaurant.give(self.db, "a", 1)["manpuku_rate"], 0.6)
            self.assertFalse(restaurant.home(self.db, "a", False, now=later)["is_count_down"])
            self.assertEqual(restaurant.give(self.db, "a", 1)["manpuku_rate"], 0.8)
            self.assertEqual(dict(self.resources()[1])[51], 0)
            self.assertEqual(restaurant.exit_restaurant(self.db, "a", now=later), {})
            self.assertIsNone(restaurant.give(self.db, "a", 4))

    def test_full_wallet_holds_fullness_until_next_entry(self):
        self.seed_food(anitama=wallet.MAX_INT)
        self.set_fullness("a", 0.9)
        restaurant.details(self.db, "a", self.catalog)
        self.assertEqual(restaurant.give(self.db, "a", 4),
                         dict(manpuku_rate=1.0, osyokujiType=4, reward=None))
        self.assertEqual(dict(self.resources()[1])[54], 1)
        with self.assertRaises(restaurant.AlreadyFull):
            restaurant.give(self.db, "a", 4)
        with core.transaction(self.db, RestaurantTransaction) as tx:
            wallet.change(tx, "a", anitama=-1)
        self.assertTrue(restaurant.details(self.db, "a", self.catalog)["is_reward_get"])
        self.assertEqual(self.state("a")[0], 0.8)
        self.assertEqual(self.resources()[0][1], wallet.MAX_INT)
        self.assertEqual(dict(self.resources()[1])[54], 1)

    def test_concurrent_fullness_crossing_cannot_debit_after_full(self):
        self.seed_food(num=4)
        restaurant.details(self.db, "a", self.catalog)
        restaurant.give(self.db, "a", 4)

        def attempt(_):
            try:
                return restaurant.give(self.db, "a", 4)
            except LookupError:
                return None

        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(attempt, range(4)))
        successes = [result for result in results if result is not None]
        self.assertEqual(len(successes), 2)
        self.assertEqual(sum(bool(result["reward"]) for result in successes), 1)
        self.assertEqual(self.resources()[0], (0, 1))
        self.assertEqual(dict(self.resources()[1])[54], 1)
        self.assertEqual(self.state("a")[0], 1.0)


if __name__ == "__main__":
    unittest.main()
