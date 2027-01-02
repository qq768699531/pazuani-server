from game.player import usable_item_count
from game import counters, orders
from game.friends import change_friendship
from game import draw_pools
from database.friends import Friends
from database.restaurant import RestaurantTransaction
from database.activities import Activities
import base64
import io
import json

from tests import inventory_fixtures, player_fixtures
from tools.audit_client_routes import REQUEST_PATHS
from client.network_response import NETWORK_RESPONSE_ID
import tempfile
import unittest
from tests.mysql_instance import seed_db, test_db
from email.message import Message
from types import SimpleNamespace
from unittest import mock
from urllib.parse import urlencode

from web import account_handler
from game import character_definitions
from game import character_collection, character_inventory
from database import core
import database.chara_boost
import game.player
from game import gacha
from game import missions
from game import mobage_account
from game import preferences
from client import service
from game import tutorial_catalog
from client import simulated_catalog
from game import wallet
from client import wire_protocol
from . import fixtures, test_character_definitions as definitions


class SignedRequestCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = test_db(temp.name)
        self.catalog = definitions.catalog()
        for unit in self.catalog.values():
            unit["param"]["cost"] = 10
        fixtures.publish_rarities(self.db, self.catalog)
        for i, user in enumerate(("1", "2", "guest")):
            character_inventory.acquire_starter(self.db, user, i, (41, 73, 89)[i], self.catalog)
        self.config = (b"local-cipher", b"local-signature", 63000)

    def open_raid(self, enemy=73):
        from game import raid_season, server_clock
        start = server_clock.unix_seconds() - 60
        self.enterContext(mock.patch.object(raid_season, "DISCOVERY", raid_season.Discovery(start, start + 14*86400, (enemy,))))

    def summon_raid(self, user="1"):
        from game import gifts, raid_season
        if raid_season.DISCOVERY is None:
            self.open_raid()
        with core.transaction(self.db, Activities) as tx:
            gifts.grant_item(tx, user, 10, 1)
        self.post("request_use_item", user, item_id=10, num=1)

    def give_costume_tickets(self, user="1", count=1):
        with core.transaction(self.db, Activities) as tx:
            tx.put(user, "costume_change_ticket", count)

    def post(self, action, user="1", *, expected=0, http=200, session_id="s", **args):
        h = object.__new__(account_handler.AccountHandler)
        h.server = SimpleNamespace(db=self.db,
                                   resource_catalog=getattr(self, "resource_catalog", None),
                                   tutorial_definitions=getattr(self, "tutorial_definitions", None),
                                   story_gift_catalog=getattr(self, "story_gift_catalog", {}),
                                   character_catalog=self.catalog, original_config=self.config)
        h.path = "/~app03/v63000/" + action + ".php"
        cipher, signing, _ = self.config
        text = json.dumps(dict(user_id=user, session_id=session_id, device_id="d", **args))
        if action == "request_useStamina":
            parsed = int(user)
            self.assertTrue(0 < parsed < 2**31)
            text = text[:-1] + ', "user_id": ' + str(parsed) + '}'
        body = urlencode({"signature": wire_protocol.sign(text, signing),
                          "data": base64.b64encode(wire_protocol.transform(text.encode(), cipher))}).encode()
        h.headers = Message()
        h.headers["Content-Length"] = str(len(body))
        h.headers["Content-Type"] = "application/x-www-form-urlencoded"
        h.rfile, h.wfile = io.BytesIO(body), io.BytesIO()
        h.signed_protocol_available = mock.Mock(return_value=True)
        h.send_response, h.send_header, h.end_headers = mock.Mock(), mock.Mock(), mock.Mock()
        h.respond = mock.Mock()
        h.do_POST()
        if http != 200:
            self.assertEqual(h.respond.call_args.args[0], http)
            return
        h.send_response.assert_called_once_with(200)
        signed = wire_protocol.transform(base64.b64decode(h.wfile.getvalue()), cipher).decode()
        sig, header, data = signed.split("\n", 2)
        self.assertEqual(sig, wire_protocol.sign(header + "\n" + data, signing))
        if expected is mock.ANY:
            self.assertNotEqual(json.loads(header)["id"], 0)
        elif isinstance(expected, tuple):
            self.assertIn(json.loads(header)["id"], expected)
        else:
            self.assertEqual(json.loads(header)["id"], expected)
        self.last_header = json.loads(header)
        return json.loads(data) if data else None


class PublishedRoutesTests(SignedRequestCase):
    def setUp(self):
        super().setUp()
        player_fixtures.mark_tutorial_complete(self.db, "1")

    def configure(self, **changes):
        from game import draw_settings as pool_forms
        before = pool_forms.gacha_config(self.db, "boss")
        return pool_forms.update_gacha_config(self.db, changes, before["revision"], "boss")

    def test_route_ownership_and_unhandled_requests(self):
        from client import signed_dispatch
        from client.signed_result import UNHANDLED
        with self.assertRaisesRegex(ValueError, "duplicate signed route"):
            service._route_owners({"first": [service.SAVE_CHECK_PATH], "second": [service.SAVE_CHECK_PATH]})
        self.assertEqual({p for p, owner in service.SIGNED_OWNERS.items() if owner == "save"},
                         {service.SAVE_CHECK_PATH, service.SAVE_CREATE_PATH})
        with self.assertRaisesRegex(ValueError, "not a save request"):
            service.save_request(self.db, service.USER_ITEM_PATH, {"user_id": "1"})
        self.post("request_unknown_route", http=404)
        with mock.patch.object(service, "save_request", side_effect=AssertionError("unexpected save")):
            with mock.patch.dict(signed_dispatch._ROUTES, player=mock.Mock(return_value=UNHANDLED)):
                self.post("request_user_item", http=503)
            with mock.patch.dict(service.SIGNED_OWNERS, {service.USER_ITEM_PATH: "missing"}):
                self.post("request_user_item", http=503)

    def test_star_change_preserves_existing_stock_and_home(self):
        from game import definition_edits as admin
        self.catalog = character_definitions.load(self.db)
        character_inventory.acquire_starter(self.db, "9", 0, 1, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "9")
        before = admin.character_detail(self.db, 1)
        old = self.catalog[1]["star_id"]
        other = self.catalog[2]["name"]
        with self.assertRaisesRegex(ValueError, "仍由 1 名玩家持有"):
            admin.update_characters(self.db, [
                dict(id=2, name="changed"),
                dict(id=1, star_id=7 if old != 7 else 2, expected=before["revision"])])
        self.catalog, _ = admin.update_characters(self.db, [dict(id=1, star_id=old)])
        self.assertEqual(self.catalog[2]["name"], other)
        for action in ("request_stock", "request_mypage_chara_stockchara",
                       "request_equip_data", "request_mypage"):
            self.post(action, "9")

    def test_details_require_public_definition_not_inventory_or_synthetic_text(self):
        from .test_character_detail import fixture
        state = character_collection.collection_state(self.db, "1")
        row = self.catalog[73]
        row["param"].update(fixture()[5]["status"])
        with mock.patch.object(character_inventory, "stock", side_effect=AssertionError("full inventory")):
            self.post("request_chara_description", em_id=41, http=404)
            self.post("request_chara_description", em_id=73, http=404)
            data = self.post("request_chara_status", em_id=73)
            self.assertFalse(data["has_description"])
            self.assertEqual(self.post("request_chara_status", "2", em_id=73), data)
            self.assertEqual(data["em_spat"], row["param"]["em_spat"])
            row["description"] = "verified fixture"
            self.assertEqual(self.post("request_chara_description", em_id=73),
                             {"name": row["param"]["em_name"], "description": "verified fixture"})
            self.assertTrue(self.post("request_chara_status", em_id=73)["has_description"])
            row["param"]["em_spat"]["em_geo"] = 100
            self.post("request_chara_status", em_id=73, http=404)
            self.catalog[41]["resource_only"] = True
            for key in (41, 300001, 999):
                for action in ("request_chara_description", "request_chara_status"):
                    self.post(action, em_id=key, http=404)
        self.assertEqual(character_collection.collection_state(self.db, "1"), state)

    def test_description_button_tracks_available_text_for_owned_character(self):
        # The actual detail window reads the inventory / collection flag
        # before it can send request_chara_description.
        row = self.catalog[41]
        row["param"]["has_description"] = True
        state = character_collection.collection_state(self.db, "1")

        def buttons():
            page = self.post("request_mypage_chara_stockchara")["stockCharaList"][0]["param"]
            stock = self.post("request_stock")["stock_array"][0]["param"]
            book = self.post("request_dukan")["chara_array"][0]["param"]
            direct = self.post("request_CharaParameter", em_id=41)
            return [r["has_description"] for r in (page, stock, book, direct)]

        self.assertEqual(buttons(), [False] * 4)
        row["description"] = "テスト用の説明"
        self.assertEqual(buttons(), [True] * 4)
        self.assertEqual(self.post("request_chara_description", em_id=41),
                         {"name": row["name"], "description": row["description"]})
        row["description"] = "  "
        self.assertEqual(buttons(), [False] * 4)
        self.post("request_chara_description", em_id=41, http=404)
        self.assertEqual(character_collection.collection_state(self.db, "1"), state)

    def test_access_policy(self):
        from client import signed_dispatch
        self.assertFalse(signed_dispatch.OPEN_PATHS - service.IMPLEMENTED_POST_PATHS)
        self.assertIn(service.SAVE_CREATE_PATH, signed_dispatch.OPEN_PATHS)
        self.assertIn(service.CHARACTER_SYNTHESIS_PATH, signed_dispatch.OPEN_PATHS)
        self.assertIn(service.SUPPORT_NOTICE_PATH, signed_dispatch.OPEN_PATHS)
        self.assertTrue({service.USE_BP_PATH, service.BIG_BOSS_RESULT_PATH} <= signed_dispatch.OPEN_PATHS)
        self.assertIn(service.ADV_PLAY_FLAG_PATH, signed_dispatch.OPEN_PATHS)
        self.assertEqual(self.post("request_savedata_check"), {"result": 1})
        self.post("request_savedata_create", user="new", character_id=0, inviteCode="", http=503)
        self.assertFalse(game.player.save_exists(self.db, "new"))
        before = self.post("request_stock")
        for path in service.IMPLEMENTED_POST_PATHS - signed_dispatch.OPEN_PATHS:
            action = path.split("/")[-1].removesuffix(".php")
            with self.subTest(action=action):
                self.post(action, expected=400)
                self.assertEqual(self.last_header["description"], "Feature disabled")
        self.assertEqual(self.post("request_stock"), before)
        self.post("request_dukan")

    def test_signed_restaurant_home_requires_boolean_and_uses_saved_leader(self):
        action = "request_restaurant_home"
        self.post(action, http=400)
        self.post(action, is_realtime_countdown_end=1, http=400)
        self.post(action, "missing", is_realtime_countdown_end=False, http=409)
        with core.transaction(self.db, RestaurantTransaction) as tx:
            tx.update_restaurant_fullness("1", 0.7)
            tx.put("1", "meal.day", 20000)
        from datetime import datetime, timezone
        with mock.patch("game.server_clock.utc_now", return_value=datetime.fromtimestamp(20002 * 86400, timezone.utc)):
            result = self.post(action, is_realtime_countdown_end=True)
            self.assertEqual(result, dict(is_reduce_gauge=True, reduce_gauge_rate=0.2,
                                          manpuku_rate=0.7, is_count_down=True, is_event=False,
                                          server_date="2024-10-06 00:00:00"))
            self.assertEqual(self.post(action, is_realtime_countdown_end=False),
                             dict(result, manpuku_rate=0.5, is_reduce_gauge=False, reduce_gauge_rate=0.0))
            self.assertEqual(self.post(action, "2", is_realtime_countdown_end=False)["manpuku_rate"], 0)
        self.post("request_restaurant_give", osyokuji_type=0, http=409)

    def test_signed_restaurant_visit_and_exit(self):
        enter, leave = "request_restaurant", "request_restaurant_exit"
        self.post(leave, http=409)
        self.post(enter, "missing", http=409)
        with core.transaction(self.db, RestaurantTransaction) as tx:
            tx.update_restaurant_fullness("1", 0.7)
        detail = self.post(enter)
        self.assertEqual(detail["model_id"], 16)
        self.assertEqual(detail["chara_name"], self.catalog[41]["name"])
        self.assertEqual(detail["manpuku_rate"], 0.7)
        self.assertEqual(detail["add_param"], dict(hp_max=5, attack_max=5, recovery_max=5))
        self.assertEqual(detail["odango_price"], 50_000_000)
        self.post(leave, "2", http=409)
        self.assertEqual(self.post(leave), {})
        self.assertEqual(self.post(leave), {})
        self.post("request_restaurant_give", osyokuji_type=0, http=409)

    def test_signed_meals_use_saved_inventory_and_share_full_reward(self):
        action = "request_restaurant_give"
        self.post(action, http=400)
        for invalid in (True, "1", -1, 5, 1.0):
            self.post(action, osyokuji_type=invalid, http=400)
        player_fixtures.put_item(self.db, "1", 54, 2, 51, "meal", "", 0, 0)
        with core.transaction(self.db, RestaurantTransaction) as tx:
            tx.update_wallet_balance("1", 50_000_000, 0)
        self.post(action, osyokuji_type=4, http=409)
        self.post("request_restaurant")
        items = self.post("request_user_item")["user_items"]
        self.assertEqual(next(i["num"] for i in items if i["item_id"] == 54), 2)
        self.post(action, osyokuji_type=1, http=409)
        self.assertEqual(self.post(action, osyokuji_type=0),
                         dict(manpuku_rate=0.1, osyokujiType=0, reward=None))
        self.post(action, osyokuji_type=0, http=409)
        self.assertEqual(self.post(action, osyokuji_type=4)["manpuku_rate"], 0.6)
        items = self.post("request_user_item")["user_items"]
        self.assertEqual(next(i["num"] for i in items if i["item_id"] == 54), 1)
        self.assertEqual(self.post(action, osyokuji_type=4), dict(
            manpuku_rate=0.8, osyokujiType=4,
            reward=dict(name="あに玉", num=1, icon_id=183, isAnitama=True)))
        self.assertEqual(wallet.balance(self.db, "1"), dict(money=0, anitama=1))
        items = self.post("request_user_item")["user_items"]
        self.assertEqual(next(i["num"] for i in items if i["item_id"] == 54), 0)
        self.assertIsNone(self.post("request_restaurant")["reward"])
        self.assertEqual(self.post("request_restaurant_exit"), {})

    def test_signed_story_queries_use_selection_and_saved_unlocks_without_progress(self):
        action = "request_adv_part_data"
        rows = definitions.tutorial_rows()
        self.tutorial_definitions = tutorial_catalog.parse(rows, self.catalog)
        for index, user in enumerate(("1", "2", "guest")):
            result = self.post(action, user, adv_part_id=6, area_id=-1)
            self.assertEqual(result, rows[index]["stories"][0]["response"])
            self.assertEqual(game.player.played_story_events(self.db, user), [])
        self.post(action, "2", adv_part_id=101, area_id=101, http=404)
        self.post(action, adv_part_id=0, area_id=1, http=404)
        self.post(action, adv_part_id=101, area_id=102, http=404)
        self.post(action, adv_part_id=101, area_id=True, http=400)
        self.post(action, "missing", adv_part_id=101, area_id=-1, http=409)
        first = self.post(action, adv_part_id=101, area_id=101)
        self.assertEqual(first, dict(advPartId=101, area_id=101, top_event_id=0,
                                     start_event_id=101, end_event_id=0, home_event_id=0))
        self.assertEqual(self.post(action, adv_part_id=101, area_id=-1), first)
        self.post(action, adv_part_id=102, area_id=-1, http=404)
        self.assertEqual(game.player.played_story_events(self.db, "1"), [])
        game.player.record_story_played(self.db, "1", 101, 1)
        self.assertEqual(self.post(action, adv_part_id=102, area_id=-1)["start_event_id"], 102)
        self.assertEqual(game.player.played_story_events(self.db, "1"), [(101, 1)])
        self.assertIsNone(self.post("request_set_adv_part_play_flag", adv_part_id=102, event_type=1))
        self.assertEqual(self.post(action, adv_part_id=103, area_id=-1)["start_event_id"], 103)

    def test_signed_level_table_uses_defined_stars_and_cumulative_thresholds(self):
        action = "request_lvup_param"
        self.post(action, user="missing", http=409)
        before = self.post("request_stock")
        data = self.post(action)
        self.assertEqual(self.post(action, user="2"), data)
        self.assertEqual(self.post("request_stock"), before)
        star, = data["rarity"]
        table, = data["lvupNew"]
        self.assertEqual((star["rarity_id"], star["rarity_name"]), (2, "★3"))
        self.assertEqual(star["em_uptableid"], table["em_uptableid"])
        thresholds = table["exp_array"]
        self.assertEqual(len(thresholds), 50)
        self.assertEqual(thresholds[:3], [100, 218, 353])
        self.assertEqual(thresholds[7] - thresholds[6], 220)
        self.assertTrue(all(a < b for a, b in zip(thresholds, thresholds[1:])))

    def test_level_table_rejects_inconsistent_or_unrepresentable_configuration(self):
        action = "request_lvup_param"
        with mock.patch.dict(self.catalog[41], star_level=4):
            self.post(action, http=503)
        with mock.patch.dict(self.catalog[41]["param"], em_maxlv=10001):
            self.post(action, http=503)
        self.catalog.clear()
        self.post(action, http=503)

    def test_equip_data_preserves_saved_tables_positions_and_instances(self):
        action = "request_equip_data"
        second = character_definitions.stock_character(self.catalog, 73, 8, db=self.db)
        inventory_fixtures.grant(self.db, "1", second)
        inventory_fixtures.save_formation(self.db, "1", 1, [
            {"tblId": 1, "slotList": [{"id": 73, "sn": 8}, None, {"id": 41, "sn": 0}]},
        ])
        before = self.post("request_stock")
        equip = self.post(action)["equipData"]
        self.assertEqual(self.post(action), {"equipData": equip})
        self.assertEqual(equip["equip_tbl_id"], 1)
        first, active = equip["tbl_list"]
        self.assertEqual((first["tbl_id"], active["tbl_id"]), (0, 1))
        self.assertEqual([c["char_id"] for c in first["charaList"]], [41, -1, -1, -1, -1])
        self.assertEqual([c["char_id"] for c in active["charaList"]], [73, -1, 41, -1, -1])
        leader = active["charaList"][0]
        self.assertEqual((leader["serial_no"], leader["uid"], leader["param"]["model_id"]), (8, 28, 27))
        self.assertEqual(self.post("request_stock"), before)
        other = self.post(action, user="2")["equipData"]
        self.assertEqual(other["equip_tbl_id"], 0)
        self.assertEqual(other["tbl_list"][0]["charaList"][0]["serial_no"], 0)

    def test_equip_data_rejects_missing_or_invalid_formation_without_rebuilding(self):
        action = "request_equip_data"
        self.post(action, user="", http=400)
        self.post(action, user="missing", http=409)
        player_fixtures.create_save(self.db, "uninitialized", 41)
        self.post(action, user="uninitialized", http=409)
        self.assertFalse(character_inventory.starter_inventory_initialized(self.db, "uninitialized"))
        with database.core.connect(self.db) as db:
            db.execute("DELETE FROM character_formation WHERE user_id='1'")
            db.execute("UPDATE character_formation_slots SET serial_no=99 WHERE user_id='2' AND position=0")
            db.execute("UPDATE character_formation_slots SET position=5 WHERE user_id='guest' AND position=0")
            db.commit()
        for user in ("1", "2", "guest"):
            self.post(action, user=user, http=409)
            self.assertEqual(character_inventory.count(self.db, user), 1)

    def test_boost_schedule_is_global_and_uses_half_open_intervals(self):
        action = "request_chara_boost_data"
        self.post(action, user="missing", http=409)
        self.post(action, user="", http=400)
        self.assertEqual(self.post(action), {"boost_list": []})
        before = self.post("request_stock")
        first = dict(chara_id=89, start_date=100, end_date=200, atk_rate=1.25,
                     normal_stage=True, bigboss_stage=False, survival_stage=False, tough_enemy_stage=True)
        second = dict(first, start_date=200, end_date=300, atk_rate=2, normal_stage=False,
                      bigboss_stage=True, survival_stage=True)
        other = dict(first, chara_id=73)
        _, expected = database.chara_boost.read(self.db)
        database.chara_boost.save(self.db, [second, first, other], expected)
        for now, rows in ((99, []), (100, [other, first]), (199, [other, first]),
                          (200, [second]), (300, [])):
            with self.subTest(now=now), mock.patch("game.server_clock.unix_seconds", return_value=now):
                expected_rows = [dict(row, awake_stage=False, sugoroku_dice=False, sugoroku_dice_weak=0,
                                      quest_move=False, quest_encount=False, quest_boss_kill=False,
                                      quest_poison_damage=False, quest_magma_damage=False, medal=False)
                                 for row in rows]
                for user in ("1", "2", "guest"):
                    self.assertEqual(self.post(action, user=user), {"boost_list": expected_rows})
        self.assertEqual(self.post("request_stock"), before)
        self.catalog[89]["resource_only"] = True
        with mock.patch("game.server_clock.unix_seconds", return_value=101):
            self.post(action, http=503)

    def test_my_friend_data_reads_only_accepted_friends_and_their_settings(self):
        action = "request_my_friend_data"
        with core.transaction(self.db, Friends) as tx:
            _, settings = tx.home_settings("2")
            tx.update_home_settings("2", "名前", settings)
            change_friendship(tx, "guest", "2", "request_friend", 1)
            change_friendship(tx, "1", "2", "request_friend", 2)
        empty = {"userName": "名前", "friendList": []}
        self.assertEqual(self.post(action, "2"), empty)
        with database.core.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM friend_ids").fetchone()[0], 0)
        with core.transaction(self.db, Friends) as tx:
            self.assertTrue(change_friendship(tx, "2", "guest", "approval_friend", 3))
        with database.core.connect(self.db) as db:
            ids = dict(db.execute("SELECT user_id, public_id FROM friend_ids"))
        self.assertEqual(set(ids), {"2", "guest"})
        defaults = dict.fromkeys(preferences.REMOTE_FIELDS, 0)
        self.assertEqual(self.post(action, "guest")["friendList"], [{"id": 2, **defaults}])
        flags = dict(defaults, rem_gacha=1, rem_help=1, rem_evo=1)
        preferences.set_remote(self.db, "guest", flags)
        for _ in range(2):
            self.assertEqual(self.post(action, "2"), {
                "userName": "名前", "friendList": [{"id": ids["guest"], **flags}]})
        self.assertEqual(self.post(action, "1")["friendList"], [])
        with core.transaction(self.db, Friends) as tx:
            self.assertEqual(tx.incoming("2"), ["1"])
            change_friendship(tx, "guest", "2", "delete_friend", 4)
        self.assertEqual(self.post(action, "2"), empty)

    def test_my_friend_data_rejects_missing_state_without_creating_it(self):
        action = "request_my_friend_data"
        self.post(action, user="", http=400)
        self.post(action, user="missing", http=409)
        with database.core.connect(self.db) as db:
            db.execute("INSERT INTO friendships(first_id, second_id, since) VALUES ('1', '2', 1)")
            db.execute("UPDATE player_home_settings SET display_name=NULL WHERE user_id='guest'")
            db.commit()
        self.post(action, user="1", http=409)
        self.post(action, user="guest", http=409)
        with database.core.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM friend_ids").fetchone()[0], 0)
            self.assertIsNone(db.execute(
                "SELECT display_name FROM player_home_settings WHERE user_id='guest'").fetchone()[0])

    def test_new_tutorial_reads_pending_save_without_granting_or_completing(self):
        def read():
            return self.post("request_new_tutorial", user="2", cam_mode=False)

        stock = self.post("request_stock", user="2")
        balance = wallet.balance(self.db, "2")
        battle = read()
        self.assertEqual(battle, read())
        self.assertEqual(battle["chara_id"], 1)
        self.assertEqual(battle["friendChara"]["char_id"], 73)
        area = battle["areaParam"]
        self.assertEqual((area["area_id"], area["area_name"]), (1, "チュートリアル"))
        self.assertEqual([r["bg_id"] for r in area["battle_array"]], [1, 1, 1, 1])
        sequence = battle["battleSeq"]
        self.assertIsNone(sequence["puzzle_mission"])
        self.assertEqual([len(row["block_x"]) for row in sequence["block_y"]], [6] * 5)
        self.assertEqual(len(sequence["battle_sequence"]), 4)
        wave = sequence["battle_sequence"][0]
        enemy, = wave["slot_array"]
        self.assertEqual(enemy["chara_id"], 89)
        # The signed response converts model file 52 to client index 51.
        self.assertEqual(enemy["param"], dict(self.catalog[89]["param"], model_id=51, costume_change_id=-1,
                         em_race=1, em_cnt=4, em_atmini=1, em_atmax=1, em_hpmini=1,
                         em_hpmax=1, em_hpnow=1, em_def=0, atk_num=1, em_money=0, em_exp=0))
        self.assertEqual(self.post("request_stock", user="2"), stock)
        self.assertEqual(wallet.balance(self.db, "2"), balance)
        self.assertEqual(game.player.tutorial_character(self.db, "2"), 73)

    def test_new_tutorial_rejects_unsupported_state_mode_and_missing_enemy(self):
        self.post("request_new_tutorial", user="missing", cam_mode=False, http=409)
        for fields in ({}, {"cam_mode": 0}, {"cam_mode": True}):
            self.post("request_new_tutorial", user="2", http=400, **fields)
        self.catalog = {73: self.catalog[73]}
        self.post("request_new_tutorial", user="2", cam_mode=False, http=503)
        self.assertEqual(game.player.tutorial_character(self.db, "2"), 73)

    def test_boss_overflow_does_not_expand_home_capacity(self):
        args = dict(chara_id=73, area_id=1, chara_lv=1)
        draw_pools.save_pools(self.db, "boss", [{"id": 73, "weight": 1}], 0, set(self.catalog))
        self.configure(price=0, stock=17, enabled=True)
        with mock.patch("game.shop_limits.INITIAL_STORAGE", 1):
            first = self.post("request_boss_gacha", **args, local_request_id="full")
            self.assertEqual(self.post("request_boss_gacha", **args, local_request_id="full"), first)
            self.configure(price=120)
            receipt = self.post("create_bill_boss_gacha", **args)["id"]
            paid = self.post("apply_bill_boss_gacha", transaction_id=receipt)
            self.assertEqual(self.post("apply_bill_boss_gacha", transaction_id=receipt), paid)
            page = self.post("request_mypage")
            self.assertEqual((page["numStockChara"], page["user_status"]["storage"]), (3, 1))
            with core.transaction(self.db, Activities) as tx:
                tx.put("1", "capacity", 1)
            self.assertEqual(self.post("request_mypage")["user_status"]["storage"], 2)

    def test_boss_config_and_weighted_draw(self):
        from game import draw_settings as pool_forms
        args = dict(chara_id=73, area_id=1, chara_lv=1)
        panel = "request_boss_get_gacha_param"
        self.post(panel, **args, expected=400)
        self.assertIn("not configured", self.last_header["description"])
        draw_pools.save_pools(self.db, "boss", [{"id": 73, "weight": 4}, {"id": 89, "weight": 7}],
                                  0, set(self.catalog))
        for invalid in (dict(enabled=True), dict(price=True), dict(stock=-1), dict(price=2**31)):
            with self.assertRaises(ValueError):
                self.configure(**invalid)
        first = self.configure(price=0)
        self.configure(stock=17, enabled=True)
        with self.assertRaises(ValueError):
            pool_forms.update_gacha_config(self.db, {"stock": 1}, first["revision"], "boss")
        self.assertEqual(self.post(panel, **args), dict(cost=0, stock=17, web_page_view_chara_id=73))
        self.post(panel, chara_id=41, expected=400)
        self.post("create_bill_boss_gacha", **args, expected=400)
        with mock.patch("game.gacha.random.choices", return_value=[89]) as pick:
            result = self.post("request_boss_gacha", **args, local_request_id="first")
            self.assertFalse(result["boss_get"])
            self.assertEqual(result["get_chara"]["char_id"], 89)
            self.assertEqual(result, self.post("request_boss_gacha", **args, local_request_id="first"))
            pick.assert_called_once()
            self.post("request_boss_gacha", chara_id=89, local_request_id="first", expected=400)
            self.assertEqual(dict(zip(pick.call_args.args[0], pick.call_args.kwargs["weights"])), {73: 4, 89: 7})
        self.configure(price=120)
        self.assertEqual(self.post(panel, **args)["cost"], 120)
        self.post("request_boss_gacha", **args, expected=400)
        balance = wallet.balance(self.db, "1")
        order = self.post("create_bill_boss_gacha", **args)["id"]
        self.assertEqual(self.post("create_bill_boss_gacha", **args)["id"], order)
        self.assertEqual(wallet.balance(self.db, "1"), balance)
        self.assertEqual(character_inventory.count(self.db, "1"), 2)
        with mock.patch("game.gacha.random.choices", return_value=[73]) as pick:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=2) as pool:
                hits = list(pool.map(lambda _: self.post("apply_bill_boss_gacha", transaction_id=order), range(2)))
            hit = hits[0]
            self.assertEqual(hits[1], hit)
            self.assertTrue(hit["boss_get"])
            with mock.patch.object(Activities, "order_details", autospec=True, side_effect=Activities.order_details) as lookup:
                self.assertEqual(hit, self.post("apply_bill_boss_gacha", transaction_id=order))
                lookup.assert_called_once_with(mock.ANY, "1", order, "boss_gacha", orders.CANCELED)
            pick.assert_called_once()
        self.assertEqual(wallet.balance(self.db, "1"), balance)
        from client import mobage_bank
        canceled = self.post("create_bill_boss_gacha", **args)["id"]
        other_balance = wallet.balance(self.db, "2")
        self.post("apply_bill_boss_gacha", user="2", transaction_id=canceled, expected=400)
        self.assertEqual(wallet.balance(self.db, "2"), other_balance)
        self.assertEqual(character_inventory.count(self.db, "2"), 1)
        mobage_bank.handle(self.db, "1", mobage_bank.CANCEL, {"transaction_id": canceled})
        self.post("apply_bill_boss_gacha", transaction_id=canceled, expected=400)
        self.assertEqual(wallet.balance(self.db, "1"), balance)
        next_order = self.post("create_bill_boss_gacha", **args)["id"]
        self.assertNotEqual(canceled, next_order)
        self.assertNotEqual(order, next_order)
        self.configure(price=121)
        self.post("apply_bill_boss_gacha", transaction_id=next_order, expected=400)
        self.assertEqual(wallet.balance(self.db, "1"), balance)
        self.assertEqual(self.post(panel, **args)["stock"], 17)
        self.assertEqual(character_inventory.count(self.db, "1"), 3)
        self.configure(enabled=False)
        self.post(panel, **args, expected=400)
        self.assertIn("closed", self.last_header["description"])


def configure_ordinary_area(db):
    area = dict(stage_id=1, area_id=1, stage_name="Test stage", area_name="Test area", adv_part_id=0,
                requires=[], area_consumption=1, money=50, exp=10, bg_id=1,
                bgm_id=1, boss_bgm_id=1, game_time=60, enemies=[dict(chara_id=73, lv=1)])
    fixtures.publish_campaign(db, [area])


class SimulationTests(SignedRequestCase):
    """Exercise archived handlers in isolation. PublishedRoutesTests covers public access."""

    def setUp(self):
        # Story and battle suites also reuse this fixture as an unbound method.
        SignedRequestCase.setUp(self)
        configure_ordinary_area(self.db)
        self.enterContext(mock.patch("client.signed_dispatch.OPEN_PATHS", service.IMPLEMENTED_POST_PATHS))
        self.enterContext(mock.patch("game.gacha.published_pool", return_value=True))

    def test_raid_uses_public_character_snapshot_discovers_only_at_battle_start(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.catalog[89]["resource_only"] = True
        self.catalog[73]["param"].update(em_name="武将73", em_attribute=2)
        stock = self.post("request_stock")
        collection = self.post("request_dukan")
        self.summon_raid()
        boss = self.post("request_bigboss_list", page_no=1)["bossList"][0]
        self.assertEqual((boss["name"], boss["modelID"], boss["hp"]), ("武将73", 27, 500))
        self.catalog[73]["param"].update(em_name="改名", model_id=99, em_attribute=4)
        target = dict(uid=boss["uniqueID"], finder_id=boss["finderID"], lv=boss["lv"])
        self.assertEqual(self.post("request_dukan"), collection)
        start = dict(**target, use_bp=1, helper_id=0)
        seq = self.post("request_bigboss_battleSeq", **start)
        self.assertEqual(seq, self.post("request_bigboss_battleSeq", **start))
        slot = seq["seq"]["battle_sequence"][0]["slot_array"][0]
        param = slot["param"]
        self.assertEqual((slot["chara_id"], param["em_id"], param["model_id"]), (73, 73, 27))
        self.assertEqual((param["em_name"], param["em_attribute"]), ("武将73", 2))
        self.assertEqual((param["em_atmini"], param["em_def"]), (10, 0))
        result = self.post("request_bigboss_result", damage=500)
        self.assertEqual(result["ryo"], 100)
        self.assertEqual(result, self.post("request_bigboss_result", damage=500))
        self.assertEqual(self.post("request_stock"), stock)
        rows = self.post("request_dukan")["chara_array"]
        self.assertEqual(len(rows), len(collection["chara_array"]) + 1)
        found = next(row for row in rows if row["param"]["em_id"] == 73)
        self.assertTrue(found["find_flag"])
        self.assertFalse(found["got_flag"])

    def test_meal_bonus_applies_only_to_battle_copy_and_never_stacks(self):
        definitions.add_tutorial_soldiers(self.catalog)
        with core.transaction(self.db, RestaurantTransaction) as tx:
            tx.update_restaurant_fullness("1", 0.6)
        stock = self.post("request_stock")
        for _ in range(2):
            data = self.post("request_battle_compo", help=0, discovery=0, big_boss=False)
            param = data["equip_array"][0]["param"]
            for field in ("em_hpmini", "em_hpmax", "em_atmini", "em_atmax", "em_remini", "em_remax"):
                self.assertEqual(param[field], 103)
        self.assertEqual(self.post("request_stock"), stock)

    def test_builtin_helpers_are_persistent_wanderers_not_friends(self):
        catalog = character_definitions.load(self.db)
        self.catalog.update({key: catalog[key] for key in (1, 5, 9, 13, 17)})
        player_fixtures.mark_tutorial_complete(self.db, "1")
        inventory_fixtures.initialize_helpers(self.db, self.catalog)
        rows = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        self.assertEqual([row["param"]["equip"]["char_id"] for row in rows], [1, 5, 9, 13, 17])
        self.assertTrue(all(row["wanderer"] and not row["param"]["approval"] for row in rows))
        self.assertEqual(len({row["param"]["name"] for row in rows}), 5)
        self.assertEqual(len({row["param"]["friend_id"] for row in rows}), 5)
        inventory_fixtures.initialize_helpers(self.db, self.catalog)
        self.assertEqual(self.post("request_battle_friend_list", big_boss=False)["drawList"], rows)
        self.assertEqual(self.post("request_stock_friend")["friends"], [])
        self.assertEqual(len(self.post("request_battle_friend_list", "helper-05", big_boss=False)["drawList"]), 4)
        target = rows[1]["param"]["friend_id"]
        for boss in (False, True):
            compo = self.post("request_battle_compo", help=target, discovery=0, big_boss=boss)
            self.assertEqual(compo["equip_array"][5]["char_id"], 5)
        borrowed = next(row for row in self.post("request_dukan")["chara_array"]
                        if row["param"]["em_id"] == 5)
        self.assertTrue(borrowed["find_flag"])
        self.assertFalse(borrowed["got_flag"])
        bonus = dict(tgtId=target, myId=1, isFriend=False, point=rows[1]["point"])
        self.post("request_support_bonus", **bonus, expected=400)
        self.post("request_battleSeq", area_id=1, cam_mode=False, help_user_id=target)
        self.post("request_useStamina", area_id=1, cam_mode=False, use_stamina=1)
        self.post("request_battle_clr", btlclr_json='{"area_id":1}')
        self.assertEqual(self.post("request_support_bonus", **bonus)["friend_p_add"], 5)
        self.post("request_support_bonus", **bonus, expected=400)
        notice = self.post("request_support_notice", "helper-05")
        self.assertEqual((notice["friendNum"], notice["wandererNum"]), (0, 1))
        self.assertEqual(self.post("request_support_notice", "helper-05")["wandererNum"], 0)
        self.assertEqual(self.post("request_support_notice")["wandererNum"], 0)
        used = self.post("request_battle_friend_list", big_boss=False)["drawList"][1]
        self.assertEqual((used["point"], used["useCount"]), (0, 1))
        self.assertEqual(self.post("request_battle_friend_list", "2", big_boss=False)["drawList"][1]["useCount"], 0)
        self.summon_raid()
        boss = self.post("request_bigboss_list")["bossList"][0]
        self.post("request_bigboss_battleSeq", uid=boss["uniqueID"], finder_id=boss["finderID"],
                  lv=boss["lv"], use_bp=1, helper_id=target)

    def test_existing_player_with_helper_name_is_never_adopted(self):
        character_inventory.acquire_starter(self.db, "helper-01", 1, 73, self.catalog)
        self.catalog.update(character_definitions.load(self.db))
        inventory_fixtures.initialize_helpers(self.db, self.catalog)
        rows = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        self.assertEqual(len(rows), 4)
        self.assertEqual(game.player.tutorial_character(self.db, "helper-01"), 73)
        self.assertTrue(player_fixtures.delete_save(self.db, "helper-05"))
        character_inventory.acquire_starter(self.db, "helper-05", 1, 73, self.catalog)
        self.assertEqual(len(self.post("request_battle_friend_list", big_boss=False)["drawList"]), 3)

    def test_friend_lifecycle(self):
        self.assertEqual(self.post("request_stock_friend"), {"friends": [], "friend_req": [], "friendUseList": []})
        self.post("request_stock_friend", "missing", http=409)
        self.post("request_stock_friend", "", http=400)
        self.post("request_request_friend", tgt_id=True, http=400)
        self.assertIsNone(self.post("request_check_friend", tgt_id=1))
        self.assertEqual(self.post("request_check_friend", tgt_id=2)["equip"]["char_id"], 73)
        self.assertFalse(self.post("request_approval_friend", tgt_id=2)["status"])
        for _ in range(2):
            self.assertTrue(self.post("request_request_friend", tgt_id=2)["status"])
        self.assertEqual(self.post("request_friend_top", "2")["num_friend_request"], 1)
        self.assertEqual(self.post("request_friend_pending")["pending_list"][0]["friend_id"], 2)
        self.post("request_friend_pending_delete", friend_id=2)
        self.assertEqual(self.post("request_friend_top", "2")["num_friend_request"], 0)
        self.post("request_request_friend", tgt_id=2)
        row = self.post("request_stock_friend", "2")["friend_req"][0]
        self.assertEqual((row["friend_id"], row["equip"]["char_id"]), (1, 41))
        self.assertTrue(self.post("request_approval_friend", "2", tgt_id=1)["status"])
        self.assertEqual(self.post("request_stock_friend")["friends"][0]["friend_id"], 2)
        self.assertEqual(self.post("request_my_friend_data", "2")["friendList"][0]["id"], 1)
        self.assertEqual(self.post("request_battle_friend_list", big_boss=False)["drawList"][0]["param"]["friend_id"], 2)
        self.assertEqual(self.post("request_teaminfo", tgt_user_id=2)["equip_array"][0]["char_id"], 73)
        self.post("request_delete_friend", "2", tgt_id=1)
        self.assertEqual(self.post("request_stock_friend")["friends"], [])
        alias = self.post("request_invite_code", "guest")["user_id"]
        self.assertEqual(self.post("request_check_friend", tgt_id=alias)["equip"]["char_id"], 89)

    def test_login_equipment_uses_resource_uid_even_for_legacy_saves(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        with database.core.connect(self.db) as db:
            db.execute("UPDATE character_instance_nodes SET value='6442450944' WHERE field='uid'")
            db.commit()
        self.post("request_mypage")
        self.post("request_my_friend_data")
        equip = self.post("request_equip_data")["equipData"]["tbl_list"][0]["charaList"]
        self.assertEqual((equip[0]["char_id"], equip[0]["uid"]), (41, 17))
        self.assertTrue(all(0 <= u["uid"] < 2**31 for u in equip))
        self.assertEqual(self.post("request_stock")["stock_array"][0]["uid"], 17)

    def test_stock_identity_across_draws_and_storage(self):
        fixtures.open_pool(self.db, "friend", self.catalog)
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "friend", 1000)
        with mock.patch.object(gacha.random, "choices", return_value=[73, 89] * 5):
            draws = self.post("request_friend_gacha", gacha_id=1, num=10, app_time=-1, use_item=0)["chara_array"]
        units = self.post("request_mypage_chara")["stockCharaList"]
        by_id = {(u["char_id"], u["serial_no"]): u for u in units}
        self.assertEqual(len(by_id), 11)
        other = self.post("request_mypage_chara", "2")["stockCharaList"]
        self.assertEqual([(u["char_id"], u["serial_no"], u["param"]["model_id"] + 1)
                          for u in other], [(73, 0, 28)])
        self.assertTrue(all(u["uid"] == u["param"]["model_id"] + 1 for u in units + draws))
        self.assertTrue(all(u["costume_change_id"] == -1 for u in units + draws))
        for i, unit in enumerate(draws):
            saved = by_id[unit["char_id"], unit["serial_no"]]
            expected = (73, 89)[i % 2]
            self.assertEqual((saved["char_id"], saved["param"]["em_id"], saved["serial_no"]),
                             (expected, expected, i // 2))
            self.assertEqual(saved["param"]["model_id"] + 1, self.catalog[expected]["model_id"])
        key = dict(chara_id=73, serial_no=0, uid=draws[0]["uid"])
        wrong = json.dumps([{**key, "uid": draws[1]["uid"]}])
        self.post("request_stock_sell", chara_list=wrong, expected=400)
        self.post("request_send_chara_storage_room", chara_list=json.dumps([key]))
        stored = self.post("request_mypage_chara_storage_room_chara")["stockCharaList"]
        self.assertEqual([u["uid"] for u in stored], [key["uid"]])
        self.post("request_return_chara_wating_room", chara_list=json.dumps([key]))
        self.post("request_stock_sell", chara_list=json.dumps([key]))
        remaining = self.post("request_mypage_chara_stockchara")["stockCharaList"]
        self.assertEqual({(u["char_id"], u["serial_no"]) for u in remaining}, set(by_id) - {(73, 0)})

    def test_avatar_and_portrait_follow_actual_inventory(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.catalog.update(definitions.parse_rows([definitions.definition(2968, 2968, 2398)]))
        fixtures.publish_rarities(self.db, self.catalog)
        fixtures.open_pool(self.db, "friend", [2968])
        with mock.patch.object(gacha.random, "choices", return_value=[2968]):
            self.post("request_friend_gacha", gacha_id=1, num=1, app_time=-1, use_item=0)
        for action, field in (("request_mypage_chara", "stockCharaList"),
                              ("request_stock", "stock_array")):
            rows = self.post(action)[field]
            self.assertEqual({u["char_id"]: u["param"]["model_id"] + 1 for u in rows},
                             {41: 17, 2968: 2968})
            self.assertTrue(all(u["costume_change_id"] == -1 for u in rows))
        self.assertEqual(self.post("request_home_param", vc="63000")["pp"][0]["iImageNo"], 16)
        self.assertEqual(self.catalog[2968]["param"]["model_id"], 2968)

    def test_costume_list_change_and_cancel_use_wire_indices(self):

        self.give_costume_tickets()
        self.catalog[41]["costume_model_id"] = 300017
        server = SimpleNamespace(resource_catalog=SimpleNamespace(complete_models={17, 28, 52, 300017}),
                                 preview_catalog=SimpleNamespace(configured=False))
        server.character_catalog = character_collection.project(self.catalog, server.resource_catalog)
        self.catalog = server.character_catalog
        target = dict(em_id=41, serial_no=0)
        def options():
            return self.post("request_chara_costume_list", **target, awake=0)
        self.assertEqual(options()["modelIdList"], [16, 300016])
        self.assertEqual(options()["costume_change_id"], -1)
        # UICommonCharaList disables an unawakened first copy in mode 12
        # when is_first is true. A configured appearance must be selectable.
        self.assertFalse(self.post("request_stock")["stock_array"][0]["is_first"])
        self.assertFalse(self.post("request_mypage_chara_stockchara")["stockCharaList"][0]["is_first"])
        self.post("request_costume_change", **target, costume_change_id=300027, expected=400)
        self.post("request_costume_change", **target, costume_change_id=300016)
        self.assertEqual(options()["costume_change_id"], 300016)
        unit = self.post("request_stock")["stock_array"][0]
        self.assertEqual((unit["char_id"], unit["param"]["model_id"], unit["costume_change_id"]),
                         (41, 16, 300016))
        entries = self.post("request_dukan")["chara_array"]
        self.assertEqual([e["param"]["em_id"] for e in entries], [41])
        self.post("request_costume_change_cancel", **target)
        self.assertEqual(options()["costume_change_id"], -1)

    def test_draw_store_retrieve_protect_and_sell(self):
        fixtures.open_pool(self.db, "friend", self.catalog)
        fixtures.open_pool(self.db, "box", self.catalog)
        def check_collection(owned, discovered):
            entries = self.post("request_dukan")["chara_array"]
            self.assertEqual({e["param"]["em_id"] for e in entries if e["got_flag"]}, owned)
            self.assertEqual({e["param"]["em_id"] for e in entries}, discovered)
            self.assertTrue(all(e["find_flag"] for e in entries))

        check_collection({41}, {41})
        self.catalog[73]["param"]["em_name"] = "武将73"
        self.post("request_chara_description", em_id=73, http=404)
        check_collection({41}, {41})
        with mock.patch.object(gacha.random, "sample", return_value=[41, 89, 73]):
            result = self.post("request_campaign_gacha", gacha_id=32, local_request_id="campaign")
        self.assertEqual(result["first_flag"], [1])
        self.assertEqual(result, self.post("request_campaign_gacha", gacha_id=32, local_request_id="campaign"))
        unit = {"chara_id": 73, "serial_no": 0}
        rows = json.dumps([unit])
        self.post("request_update_newflag_user_stock", chara_list=rows, isStorageRoom=False)
        self.post("request_send_chara_storage_room", chara_list=rows)
        stored = self.post("request_mypage_chara_storage_room_chara")["stockCharaList"]
        self.assertFalse(stored[0]["new_flag"])
        from .test_character_detail import fixture
        self.catalog[73]["param"].update(fixture()[5]["status"])
        self.assertEqual(self.post("request_chara_status", em_id=73)["em_spat"],
                         self.catalog[73]["param"]["em_spat"])
        check_collection({41, 73}, {41, 73})
        self.assertEqual(character_inventory.count(self.db, "1"), 1)
        self.post("request_stock_sell", chara_list=rows, expected=400)
        self.post("request_return_chara_wating_room", chara_list=json.dumps([dict(unit, uid=stored[0]["uid"])]))
        check_collection({41, 73}, {41, 73})
        self.post("request_update_favorites_user_stock", chara_list=json.dumps([{**unit, "favorites": 1}]),
                  isStorageRoom=False)
        self.post("request_stock_sell", chara_list=rows, expected=NETWORK_RESPONSE_ID.RETCODE_FAVORITE_ERROR)
        self.post("request_update_favorites_user_stock", chara_list=json.dumps([{**unit, "favorites": 0}]),
                  isStorageRoom=False)
        before = wallet.balance(self.db, "1")
        self.post("request_stock_sell", chara_list=json.dumps([unit, {"chara_id": 41, "serial_no": 0}]),
                  expected=400)
        self.assertEqual(wallet.balance(self.db, "1"), before)
        sale = self.post("request_stock_sell", chara_list=rows)
        check_collection({41}, {41, 73})
        self.assertEqual(sale["new_ryo"], before["money"] + sale["ryo"])
        self.assertEqual(character_inventory.count(self.db, "1"), 1)
        self.post("request_stock_sell", chara_list=rows, expected=400)
        self.assertEqual(wallet.balance(self.db, "1")["money"], sale["new_ryo"])
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "friend", 1000)
        with mock.patch.object(gacha.random, "choices", return_value=[73] * 10):
            draw = self.post("request_friend_gacha", gacha_id=1, num=10, app_time=-1, use_item=0)
        self.assertEqual([unit["serial_no"] for unit in draw["chara_array"]], list(range(1, 11)))
        self.assertEqual(draw["first_flag"], [0] * 10)
        check_collection({41, 73}, {41, 73})
        self.post("request_stock_sell", chara_list=rows, expected=400)
        self.assertEqual(character_inventory.count(self.db, "1"), 11)

    def test_daily_and_unconfigured_gifts(self):
        from game import login_rewards
        player_fixtures.mark_tutorial_complete(self.db, "1")
        rows = [dict(kind="money", amount=n) for n in range(100, 1650, 50)]
        login_rewards.save(self.db, "1970-01", rows, "")
        before = wallet.balance(self.db, "1")["money"]
        def login(mode=0):
            return self.post("request_loginbonus_itemget", rmode=mode)
        with mock.patch("game.server_clock.unix_seconds", return_value=86399):
            self.assertIsNone(login(1)["getItemLogin"])
            self.assertEqual(login()["getItemLogin"]["itemGetNum"], 100)
            self.assertEqual(login()["usedSheetNo"], -1)
            self.assertEqual(login(1)["nextDaySec"], 1)
        with mock.patch("game.server_clock.unix_seconds", return_value=86400):
            self.assertEqual(login()["countLoginTotal"], 2)
        self.assertFalse(self.post("request_gift_param_list")["allGiftList"])
        self.assertEqual(wallet.balance(self.db, "1")["money"], before+250)

    def test_normal_battles_do_not_implicitly_activate_campaign(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.assertFalse(self.post("request_chara_boost_data")["boost_list"])
        for _ in range(3):
            self.post("request_battleSeq", area_id=1, cam_mode=False, help_user_id=0)
            self.post("request_useStamina", area_id=1, cam_mode=False, use_stamina=-1)
            self.post("request_battle_clr", btlclr_json='{"area_id":1}')
        with mock.patch("game.server_clock.unix_seconds", return_value=604799):
            self.assertEqual(self.post("request_chara_boost_data"), {"boost_list": []})
            self.assertEqual(self.post("request_syn_cam")["rate"], 1.0)

    def test_enemy_preview_retry_and_no_implicit_grant(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        args = dict(area_id=1, cam_mode=False)
        preview = self.post("request_mypage_battle_start", **args)["area_param"]
        self.assertEqual(preview["battle_array"][0]["target_id"], 73)
        seq = self.post("request_battleSeq", **args, help_user_id=0)
        self.assertEqual(seq, self.post("request_battleSeq", **args, help_user_id=0))
        slot = seq["battle_sequence"][0]["slot_array"][0]
        self.assertEqual((slot["chara_id"], slot["param"]["em_id"]), (73, 73))
        self.assertEqual(slot["param"]["model_id"] + 1, self.catalog[73]["model_id"])
        self.post("request_useStamina", **args, use_stamina=-1)
        clear = self.post("request_battle_clr", btlclr_json='{"area_id":1,"chara_id":41}')
        self.assertEqual(clear["chara_array"], [])
        self.assertEqual(clear["get_money"], preview["area_ryo"])
        for row in seq["block_y"]:
            colors = row["block_x"]
            self.assertFalse(any(a == b == c for a,b,c in zip(colors, colors[1:], colors[2:])))
        self.assertEqual(character_inventory.count(self.db, "1"), 1)

    def test_reward_skill_is_server_selected_and_frozen_at_sequence_creation(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        skill = self.catalog[41]["param"]["em_cnat"]
        skill.update(em_cnattypeid=43, em_cnat_cf=1.5)
        params = dict(area_id=1, cam_mode=False)
        before = wallet.balance(self.db, "1")["money"]
        self.post("request_battleSeq", **params, help_user_id=0)
        self.post("request_useStamina", **params, use_stamina=1)
        skill.update(em_cnattypeid=21, em_cnat_cf=2.0)
        self.post("request_battleSeq", **params, help_user_id=0)
        result = self.post("request_battle_clr", btlclr_json=json.dumps(
            {"area_id": 1, "skill_rates": {"money": 999999}}))
        self.assertEqual((result["get_money"], result["get_exp"]), (75, 10))
        self.assertEqual(wallet.balance(self.db, "1")["money"], before + 75)
        self.post("request_battleSeq", **params, help_user_id=0)
        self.post("request_useStamina", **params, use_stamina=1)
        self.assertEqual(self.post("request_battle_clr", btlclr_json='{"area_id":1}')["get_exp"], 20)

    def test_mobage_largest_generated_id_can_confirm_training(self):
        mobage_account.login(self.db, "other", "Other", "999999998")
        user = mobage_account.login(self.db, "phone", "Player")["user_id"]
        self.assertEqual(user, "999999999")
        character_inventory.acquire_starter(self.db, user, 0, 41, self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, user)
        start = dict(area_id=1, cam_mode=False)
        self.post("request_mypage_battle_start", user, **start)
        self.post("request_battleSeq", user, **start, help_user_id=0)
        self.post("request_useStamina", user, **start, use_stamina=-1)
        result = self.post("request_battle_clr", user, btlclr_json='{"area_id":1}')
        self.assertEqual((result["now_stamina"], result["now_bp"]), (14, 3))

    def test_training_uses_normal_battle_and_accepts_stamina_confirmation(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        start = dict(area_id=1, cam_mode=False)
        for entry in self.catalog.values():
            entry["param"]["em_race"] = 2
        seq = self.post("request_battleSeq", **start, help_user_id=0)
        slot = seq["battle_sequence"][0]["slot_array"][0]
        self.assertEqual(slot["param"]["em_race"], 1)
        self.assertEqual(self.catalog[slot["chara_id"]]["param"]["em_race"], 2)
        self.assertFalse(seq["boss_get_info"]["get_flag"])
        self.post("request_useBp", expected=2008)
        for cost in (-2, 0, 2, True, -1.0, "-1", None):
            with self.subTest(cost=cost):
                self.post("request_useStamina", **start, use_stamina=cost, http=400)
        for _ in range(2):
            self.post("request_useStamina", **start, use_stamina=-1)
        self.assertEqual(seq, self.post("request_battleSeq", **start, help_user_id=0))
        result = self.post("request_battle_clr", btlclr_json='{"area_id":1}')
        self.assertEqual((result["now_stamina"], result["now_bp"]), (14, 3))

    def test_training_spends_and_settles_once(self):
        params = {"cam_mode": False, "adv_event_mode": False}
        self.assertEqual(self.post("request_mypage_stage", **params)["stage_array"], [])
        player_fixtures.mark_tutorial_complete(self.db, "1")
        stage = self.post("request_mypage_stage", **params)["stage_array"][0]
        area = self.post("request_mypage_area", stage_id=stage["stage_id"], cam_mode=False)["area_array"][0]
        start = dict(area_id=area["area_id"], cam_mode=False)
        self.assertEqual(self.post("request_mypage_battle_start", **start)["area_param"]["area_consumption"], 1)
        self.post("request_battle_compo", help=0, discovery=0, big_boss=False)
        before = wallet.balance(self.db, "1")["money"]
        seq = self.post("request_battleSeq", **start, help_user_id=0)
        self.post("request_useStamina", **start, use_stamina=1)
        self.assertIsNone(seq["puzzle_mission"])
        self.assertTrue(self.post("request_battle_return_check", return_key=seq["return_key"])["battle"])
        self.assertEqual(seq, self.post("request_battleSeq", **start, help_user_id=0))
        clear = json.dumps({"area_id": 1, "money": 999999})
        result = self.post("request_battle_clr", btlclr_json=clear)
        self.assertEqual((result["get_money"], result["get_exp"], result["now_stamina"]), (50, 10, 14))
        self.post("request_battle_clr", btlclr_json=clear, expected=400)
        self.assertEqual(wallet.balance(self.db, "1")["money"], before + 50)
        self.assertEqual(self.post("request_mypage_stage", **params)["stage_array"][0]["clr_flag"], 1)

    def test_shop_refresh_cannot_claim_any_displayed_product(self):
        products = self.post("request_mypage")["shop_items"]
        self.assertTrue(products)
        for _ in range(2):
            self.assertEqual(self.post("request_shop_item")["shop_items"], products)
            self.assertEqual(self.post("request_shop_lucky_bag")["m_bag_list"][0]["purchase_num"], 0)
            self.post("request_shop_lucky_bag_contents", bag_id=1, expected=400)
            self.assertEqual(self.post("request_user_item")["user_items"], [])

    def positive_boss_price(self):
        from game import draw_settings as pool_forms
        fixtures.open_pool(self.db, "boss", self.catalog)
        row = pool_forms.gacha_config(self.db, "boss")
        pool_forms.update_gacha_config(self.db, {"price": 120}, row["revision"], "boss")

    def test_receipt_retry_window_and_concurrent_orders(self):
        from concurrent.futures import ThreadPoolExecutor
        self.positive_boss_price()
        before = wallet.balance(self.db, "1")
        with mock.patch("game.server_clock.unix_seconds", return_value=100):
            with ThreadPoolExecutor(max_workers=4) as pool:
                ids = list(pool.map(lambda _: self.post("create_bill_boss_gacha", chara_id=73)["id"], range(6)))
        self.assertEqual(len(set(ids)), 1)
        with mock.patch("game.server_clock.unix_seconds", return_value=160):
            self.assertNotEqual(self.post("create_bill_boss_gacha", chara_id=73)["id"], ids[0])
        self.assertEqual(wallet.balance(self.db, "1"), before)
        self.assertEqual(character_inventory.count(self.db, "1"), 1)

    def test_item_or_unity_confirmation_cannot_convert_a_boss_receipt(self):
        self.positive_boss_price()
        args = dict(chara_id=73, local_request_id="explicit-order")
        order = self.post("create_bill_boss_gacha", **args)
        for endpoint in ("apply_bill_item", "apply_bill_item_unity", "apply_bill_gacha", "apply_bill_stepup_gacha"):
            for _ in range(2):
                self.post(endpoint, transaction_id=order["id"], expected=400)
        self.assertEqual(self.post("request_user_item")["user_items"], [])
        self.assertEqual(self.post("create_bill_boss_gacha", **args), order)
        self.post("create_bill_boss_gacha", **dict(args, chara_id=89), expected=400)
        self.assertEqual(character_inventory.count(self.db, "1"), 1)

    def test_deleted_saves_lose_grant_receipts(self):
        fixtures.open_pool(self.db, "paid", self.catalog)
        fixtures.open_pool(self.db, "stepup", self.catalog)
        self.positive_boss_price()
        old = wallet.balance(self.db, "1")
        for sale, sub in ((0, -1), (1, 2), (60, 1), (60, 99), (61, 1), (63, 0)):
            self.post("create_bill_item", sale_id=sale, quantity=1, sub_id=sub, expected=400)
        item = self.post("create_bill_item", sale_id=1, quantity=1, sub_id=-1)
        self.post("create_bill_gacha", gacha_id=1, num=10, expected=400)
        self.post("create_bill_stepup_gacha", gacha_id=1, real_gacha_id=1,
                  select_stepup=True, isUseItem=False)
        self.assertEqual(self.post("request_user_item")["user_items"], [])
        self.assertEqual(self.post("request_shop_lucky_bag")["m_bag_list"][0]["purchase_num"], 0)
        receipt = self.post("create_bill_boss_gacha", chara_id=73)["id"]
        self.assertRegex(receipt, r"^local-[0-9a-f]{32}$")
        result = self.post("apply_bill_boss_gacha", transaction_id=receipt)
        self.assertEqual(result, self.post("apply_bill_boss_gacha", transaction_id=receipt))
        self.assertEqual(character_inventory.count(self.db, "1"), 2)
        self.assertEqual(wallet.balance(self.db, "1"), old)
        self.assertTrue(player_fixtures.delete_save(self.db, "1"))
        character_inventory.acquire_starter(self.db, "1", 0, 41, self.catalog)
        self.post("apply_bill_boss_gacha", transaction_id=receipt, expected=400)
        self.post("apply_bill_item", transaction_id=item["id"], expected=400)

    def enable_tab(self, kind, key):
        from game import draw_settings as pool_forms
        fixtures.open_pool(self.db, kind, [key])
        current = pool_forms.gacha_config(self.db, kind)
        pool_forms.update_gacha_config(self.db, dict(title=kind), current["revision"], kind)

    def test_empty_panels_and_clear_close_all_draw_paths(self):
        panel = self.post("request_gacha_param2")
        self.assertFalse(panel["gachaPossible"])
        self.assertEqual(panel["friend"]["numExec"], 0)
        self.assertIsNone(panel["stepup"])
        self.post("request_friend_gacha", gacha_id=1, use_item=0, num=1, app_time=-1, http=409)
        self.post("create_bill_gacha", gacha_id=1, num=1, expected=400)
        fixtures.open_pool(self.db, "box", [41, 73])
        draw = self.post("request_campaign_gacha", gacha_id=32, local_request_id="before")
        pool = draw_pools.pools_for(self.db, "box")
        draw_pools.save_pools(self.db, "box", [], pool["revision"], {41, 73})
        self.assertFalse(self.post("request_gacha_param2")["gachaPossible"])
        self.post("request_campaign_gacha", gacha_id=32, expected=400)
        self.post("request_box_gacha_reset", vc="63000", expected=400)
        self.assertEqual(draw, self.post("request_campaign_gacha", gacha_id=32, local_request_id="before"))

    def grant_material(self, kind, amount):
        with core.transaction(self.db, Activities) as tx:
            cost = draw_pools.draw_cost(tx.connection, kind)
            player_fixtures.grant_item(tx, "1", cost.item, cost.material, amount, 57 + cost.item - 14)

    def test_friend_shortage_after_free_draw_and_balance_changes(self):
        self.enable_tab("friend", 41)
        args = dict(gacha_id=1, use_item=0, app_time=-1)
        def check(balance, count, free=False):
            tab = self.post("request_gacha_param2")["friend"]
            self.assertEqual((tab["num"], tab["numExec"], tab["lunch"]), (balance, count, free))
            self.assertEqual((tab["defCost"], tab["nowCost"]), (100, 0 if free else 100))
            costs = self.post("request_gacha_param")["cost"]
            self.assertEqual((costs["friendDef"], costs["friendNow"], costs["lunch"]),
                             (100, tab["nowCost"], free))

        with mock.patch("game.server_clock.unix_seconds", return_value=1800000000):
            check(0, 1, True)
            self.post("request_friend_gacha", **args, num=10, expected=2002)
            check(0, 1, True)
            first = self.post("request_friend_gacha", **args, num=1, local_request_id="free")
            check(0, 0)
            self.assertEqual(first, self.post("request_friend_gacha", **args, num=1, local_request_id="free"))
            self.post("request_friend_gacha", **args, num=1, expected=2002)
            with core.transaction(self.db, Activities) as tx:
                tx.put("1", "friend", 99)
            check(99, 0)
            self.post("request_friend_gacha", **args, num=1, expected=2002)
            check(99, 0)
            self.assertEqual(character_inventory.count(self.db, "1"), 2)
            with core.transaction(self.db, Activities) as tx:
                tx.put("1", "friend", 1100)
            check(1100, 10)
            self.post("request_friend_gacha", **args, num=10)
            check(100, 1)
            self.post("request_friend_gacha", **args, num=1)
            check(0, 0)

    def test_campaign_shortages_disable_draws_without_spending(self):
        self.catalog[73]["star_level"] = 6
        self.catalog[73]["name"] = self.catalog[73]["param"]["em_name"] = "武将＋"
        for kind, group, batch in (("gold", 16, 999999), ("silver", 17, 999998), ("black", 24, 999997),
                                   ("limited_friend", 33, 999995)):
            self.enable_tab(kind, 73)
            def panel():
                return self.post("request_gacha_param2")["friend" if group == 33 else kind]
            self.assertEqual(panel()["numExec"], 0)
            self.post("request_campaign_gacha", gacha_id=group, expected=2002)
            def grant(n):
                if kind == "limited_friend":
                    with core.transaction(self.db, Activities) as tx:
                        counters.add(tx, "1", "friend", n * 100)
                else:
                    self.grant_material(kind, n)
            grant(9)
            before = panel()
            self.assertEqual(before["numExec"], 1)
            self.post("request_campaign_gacha", gacha_id=batch, expected=2002)
            self.assertEqual(panel(), before)
            grant(1)
            self.assertEqual(panel()["numExec"], 10)
            self.post("request_campaign_gacha", gacha_id=batch)
            self.assertEqual(panel()["numExec"], 0)

    def set_daily_free(self, kind, count):
        from game import draw_settings as pool_forms
        config = pool_forms.gacha_config(self.db, kind)
        return pool_forms.update_gacha_config(self.db, {"daily_free": count}, config["revision"], kind)

    def test_daily_free_limit_is_independent_of_price_and_scoped_to_user_pool_day(self):
        self.enable_tab("wonder", 89)
        self.grant_material("wonder", 99)
        self.enable_tab("gold", 73)
        self.set_daily_free("gold", 1)
        self.set_daily_free("wonder", 2)

        def check(free, stock=99):
            panel = self.post("request_gacha_param2")["wonder"]
            self.assertEqual((panel["defCost"], panel["nowCost"], panel["num"]), (100, 0 if free else 100, stock))
            self.assertEqual(panel["numExec"], int(free or stock >= 100))

        with mock.patch("game.server_clock.unix_seconds", return_value=1800000000):
            check(True)
            args = dict(gacha_id=25, local_request_id="repeat")
            result = self.post("request_campaign_gacha", **args)
            self.assertEqual(result, self.post("request_campaign_gacha", **args))
            check(True)
            self.set_daily_free("wonder", 1)
            check(False)
            self.set_daily_free("wonder", 2)
            self.post("request_campaign_gacha", gacha_id=25)
            check(False)
            self.post("request_campaign_gacha", gacha_id=25, expected=2002)
            self.post("request_campaign_gacha", user="2", gacha_id=25)
            self.post("request_campaign_gacha", gacha_id=16)
            self.grant_material("wonder", 1)
            check(False, 100)
            self.post("request_campaign_gacha", gacha_id=25)
            check(False, 0)
        with mock.patch("game.server_clock.unix_seconds", return_value=1800086400):
            check(True, 0)

    def test_zero_limit_disables_free_friend_draw_but_box_cost_stays_zero(self):
        self.enable_tab("friend", 41)
        self.enable_tab("box", 89)
        # GACHA_TYPE.FRIEND is sent to request_friend_gacha. It must not
        # select EGachaId.BOX on the campaign endpoint.
        before = self.post("request_num_stock_chara")
        self.post("request_campaign_gacha", gacha_id=1, expected=400)
        self.assertEqual(self.post("request_num_stock_chara"), before)
        self.assertEqual(self.post("request_gacha_param2")["box"]["numRemain"], 1)
        self.set_daily_free("friend", 0)
        with self.assertRaises(ValueError):
            self.set_daily_free("box", 1)
        panel = self.post("request_gacha_param2")
        self.assertEqual((panel["friend"]["nowCost"], panel["friend"]["lunch"]), (100, False))
        self.assertEqual(panel["box"]["nowCost"], 0)
        self.post("request_friend_gacha", gacha_id=1, num=1, use_item=0, app_time=-1, expected=2002)
        self.post("request_campaign_gacha", gacha_id=32)

    def test_free_singles_do_not_pay_for_batches_or_orders(self):
        self.enable_tab("gold", 73)
        self.set_daily_free("gold", 1)
        self.grant_material("gold", 10)
        self.post("request_campaign_gacha", gacha_id=999999)
        self.post("request_campaign_gacha", gacha_id=16)
        self.post("request_campaign_gacha", gacha_id=16, expected=2002)
        self.enable_tab("rare", 41)
        self.set_daily_free("rare", 1)
        self.post("create_bill_gacha", gacha_id=3, num=1, expected=400)
        self.assertEqual(self.post("request_gacha_param2")["rare"]["num"], 1)
        self.post("request_friend_gacha", gacha_id=3, num=1, use_item=1, app_time=-1)
        self.assertEqual(self.post("request_gacha_param2")["rare"]["num"], 0)
        with core.transaction(self.db, Activities) as tx:
            self.assertEqual(usable_item_count(tx, "1", 3), 0)

    def test_gold_ticket_ten_draw_without_optional_daruma_types(self):
        self.enable_tab("gold", 73)
        before = len(self.post("request_stock")["stock_array"])
        self.grant_material("gold", 9)
        self.post("request_campaign_gacha", gacha_id=999999, expected=2002)
        self.assertEqual(self.post("request_gacha_param2")["gold"]["num"], 9)
        self.grant_material("gold", 1)
        result = self.post("request_campaign_gacha", gacha_id=999999)
        self.assertEqual(self.post("request_gacha_param2")["gold"]["num"], 0)
        units = result["chara_array"]
        self.assertEqual([u["char_id"] for u in units], [73] * 10)
        self.assertEqual(len({u["serial_no"] for u in units}), 10)
        self.assertEqual(result["first_flag"], [1] + [0] * 9)
        self.assertIsNone(result["daruma_type"])
        self.assertEqual(len(self.post("request_stock")["stock_array"]), before + 10)

    def test_visible_normal_draw_periods_replace_the_prefab_dates_without_resetting_the_box(self):
        from game import draw_settings as pool_forms

        fixtures.open_pool(self.db, "box", self.catalog)
        fixtures.open_pool(self.db, "limited_friend", self.catalog)
        edge = 3000 * 604800
        with mock.patch("game.server_clock.unix_seconds", return_value=edge - 1) as clock:
            panels = self.post("request_gacha_param2")
            for key in ("box", "friend"):
                self.assertEqual((panels[key]["start_date"], panels[key]["end_date"]), (edge - 604800, edge))
            self.post("request_campaign_gacha", gacha_id=32)
            clock.return_value = edge
            box = self.post("request_gacha_param2")["box"]
            self.assertEqual((box["start_date"], box["end_date"], box["numRemain"]), (edge, edge + 604800, 2))
            current = pool_forms.gacha_config(self.db, "box")
            pool_forms.update_gacha_config(self.db, dict(starts_at=edge - 60, ends_at=edge + 120),
                                             current["revision"], "box")
            box = self.post("request_gacha_param2")["box"]
            self.assertEqual((box["start_date"], box["end_date"]), (edge - 60, edge + 120))
            clock.return_value = edge + 120
            self.post("request_box_gacha_reset", vc="63000", expected=400)

    def test_shared_panel_switch_requires_current_confirmation(self):
        from game import draw_settings as pool_forms

        def config(kind):
            return pool_forms.gacha_config(self.db, kind)

        def save(kind, **changes):
            return pool_forms.update_gacha_config(self.db, changes, config(kind)["revision"], kind)

        for kind in ("medal", "tough_medal", "box"):
            draw_pools.save_pools(self.db, kind, [{"id": 73, "weight": 1}], 0, {73})
        with mock.patch("game.server_clock.unix_seconds", return_value=100):
            save("medal", enabled=True)
            target = config("tough_medal")
            self.assertEqual(target["conflicts"], {"medal": config("medal")["values"]["title"]})
            with self.assertRaisesRegex(ValueError, "重叠"):
                save("tough_medal", enabled=True)
            save("medal", ends_at=200)
            save("box", enabled=True, starts_at=200)
            save("tough_medal", ends_at=200)
            with self.assertRaisesRegex(ValueError, "重新确认"):
                save("tough_medal", enabled=True, switch_token=target["switch_token"])
            self.assertTrue(config("medal")["values"]["enabled"])
            self.assertFalse(config("tough_medal")["values"]["enabled"])
            result = save("tough_medal", enabled=True, switch_token=config("tough_medal")["switch_token"])
            self.assertEqual(result["closed"], ["medal"])
            self.assertTrue(result["values"]["enabled"])
            self.assertFalse(config("medal")["values"]["enabled"])
            self.assertTrue(config("box")["values"]["enabled"])
            self.assertEqual(self.post("request_gacha_param2")["box"]["medalName"], "強敵幻玉")
        with mock.patch("game.server_clock.unix_seconds", return_value=200):
            self.assertEqual(self.post("request_gacha_param2")["box"]["boxMode"], 0)

    def test_medal_pools_use_weights_and_materials_without_boxes(self):
        from game import draw_settings as pool_forms

        def toggle(kind, enabled):
            state = pool_forms.gacha_config(self.db, kind)
            pool_forms.update_gacha_config(self.db, {"enabled": enabled}, state["revision"], kind)

        for kind, key in (("medal", 73), ("tough_medal", 89)):
            draw_pools.save_pools(self.db, kind, [{"id": key, "weight": 7}], 0, {key})
        panel = self.post("request_gacha_param2")
        self.assertFalse(panel["gachaPossible"])
        self.assertEqual(panel["box"]["numExec"], 0)
        for group in (32, 999996):
            self.post("request_campaign_gacha", gacha_id=group, expected=400)
        self.post("request_box_gacha_reset", vc="63000", expected=400)
        def check_panel(name, balance, count):
            panel = self.post("request_gacha_param2")["box"]
            self.assertEqual((panel["boxMode"], panel["boxReset"]), (1, 0))
            self.assertEqual((panel["numRemain"], panel["soldOut"]), (0, 0))
            self.assertEqual((panel["medalName"], panel["num"], panel["numExec"]), (name, balance, count))

        toggle("medal", True)
        with self.assertRaisesRegex(ValueError, "重叠"):
            toggle("tough_medal", True)
        check_panel("幻玉", 0, 0)
        self.post("request_box_gacha_reset", vc="63000", expected=400)
        self.grant_material("medal", 1100)
        self.grant_material("tough_medal", 200)
        check_panel("幻玉", 1100, 10)
        args = dict(gacha_id=999996, local_request_id="medal-ten")
        with mock.patch.object(gacha.random, "choices", wraps=gacha.random.choices) as choose:
            result = self.post("request_campaign_gacha", **args)
            choose.assert_called_once_with([73], weights=[7], k=10)
        self.assertEqual([c["char_id"] for c in result["chara_array"]], [73] * 10)
        self.assertEqual(self.post("request_campaign_gacha", **args), result)
        check_panel("幻玉", 100, 1)
        self.post("request_campaign_gacha", gacha_id=999996, expected=2002)
        self.assertEqual(self.post("request_campaign_gacha", gacha_id=32)["chara_array"][0]["char_id"], 73)
        check_panel("幻玉", 0, 0)
        self.post("request_campaign_gacha", gacha_id=32, expected=2002)
        toggle("medal", False)
        toggle("tough_medal", True)
        check_panel("強敵幻玉", 200, 1)
        self.post("request_box_gacha_reset", vc="63000", expected=400)
        for _ in range(2):
            self.assertEqual(self.post("request_campaign_gacha", gacha_id=32)["chara_array"][0]["char_id"], 89)
        check_panel("強敵幻玉", 0, 0)
        with core.transaction(self.db, Activities) as tx:
            for kind in ("medal", "tough_medal", "box"):
                self.assertIsNone(tx.snapshot("1", kind))

    def test_campaign_tabs_keep_box_and_friend_separate(self):
        self.catalog[73]["star_level"] = 6
        self.catalog[41]["name"] = self.catalog[41]["param"]["em_name"] = "武将＋"
        self.post("request_campaign_gacha", gacha_id=16, expected=400)
        self.post("request_campaign_gacha", gacha_id=12345, expected=400)
        self.enable_tab("friend", 41)
        self.enable_tab("box", 89)
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "friend", 100)
        for kind, amount in (("gold", 11), ("silver", 1), ("black", 1), ("wonder", 100)):
            self.grant_material(kind, amount)
        for group, kind, key in [(16, "gold", 73), (17, "silver", 41), (25, "wonder", 89),
                                 (24, "black", 73), (33, "limited_friend", 89)]:
            self.enable_tab(kind, key)
            panel = self.post("request_gacha_param2")
            self.assertEqual(panel["friend" if group == 33 else kind]["title"], kind)
            args = dict(gacha_id=group, local_request_id="same")
            draw = self.post("request_campaign_gacha", **args)
            self.assertEqual(draw["chara_array"][0]["char_id"], key)
            self.assertIsNone(draw["daruma_type"])
            self.assertEqual(draw, self.post("request_campaign_gacha", **args))
        self.assertEqual(panel["friend"]["limited"], 1)
        self.catalog[73]["resource_only"] = True
        self.assertEqual(self.post("request_gacha_param2")["gold"]["num"], 0)
        self.post("request_campaign_gacha", gacha_id=16, expected=400)
        self.assertEqual(self.post("request_campaign_gacha", gacha_id=16,
                                   local_request_id="same")["chara_array"][0]["char_id"], 73)
        self.catalog[73]["resource_only"] = False
        self.assertEqual(panel["box"]["numRemain"], 1)
        self.assertEqual(self.post("request_friend_gacha", gacha_id=1, num=1, use_item=0,
                                   app_time=-1)["chara_array"][0]["char_id"], 41)
        self.assertEqual(len(self.post("request_campaign_gacha", gacha_id=999999)["chara_array"]), 10)
        self.post("request_campaign_gacha", gacha_id=32)
        self.assertEqual(self.post("request_gacha_param2")["box"]["numRemain"], 0)

    def test_coin_tabs_bind_orders_and_tickets_to_tab(self):
        self.catalog[41]["star_level"] = 5
        self.post("create_bill_gacha", gacha_id=3, num=1, expected=400)
        self.post("create_bill_gacha", gacha_id=99, num=1, expected=400)
        for group, kind, count, key, ticket in [
                (3, "rare", 1, 73, 3), (5, "rare_10", 11, 41, 4), (26, "absolute", 1, 89, None),
                (28, "sengoku", 3, 41, 24), (30, "sengoku10", 11, 73, 29)]:
            if kind == "rare_10":
                self.post("create_bill_gacha", gacha_id=group, num=1, expected=400)
            self.enable_tab(kind, key)
            if kind == "rare_10":
                self.assertEqual(draw_pools.pools_for(self.db, "rare")["entries"], [{"id": key, "weight": 1}])
            args = dict(gacha_id=group, num=1)
            self.post("create_bill_gacha", **args, expected=400)
            if ticket:
                with core.transaction(self.db, Activities) as tx:
                    player_fixtures.grant_item(tx, "1", ticket, "券", 1, 48)
                self.assertEqual(self.post("request_gacha_param2")[kind]["num"], 1)
                args.update(use_item=1, app_time=-1, local_request_id="ticket")
                result = self.post("request_friend_gacha", **args)
                self.assertEqual(result, self.post("request_friend_gacha", **args))
                self.assertEqual([unit["char_id"] for unit in result["chara_array"]], [key] * count)
                self.assertEqual(self.post("request_gacha_param2")[kind]["num"], 0)
                self.post("request_friend_gacha", **dict(args, local_request_id="empty"), expected=2002)
        self.post("create_bill_gacha", gacha_id=3, num=10, expected=400)

    def test_extra_steps_are_independent(self):
        fixtures.open_pool(self.db, "stepup", self.catalog)
        self.enable_tab("stepup2", 73)
        self.enable_tab("stepup3", 89)
        self.grant_material("stepup", 2)
        args = dict(gacha_id=2, real_gacha_id=2, select_stepup=True, isUseItem=True)
        result = self.post("request_stepup_gacha", **args)
        self.assertEqual(result["gacha_result"]["chara_array"][0]["char_id"], 73)
        args.update(gacha_id=3, real_gacha_id=3)
        self.post("create_bill_stepup_gacha", **dict(args, isUseItem=False))
        result = self.post("request_stepup_gacha", **args)
        self.assertEqual(result["gacha_result"]["chara_array"][0]["char_id"], 89)
        steps = self.post("request_gacha_param2")["stepup"]
        self.assertEqual([(tab["gacha_id"], tab["step"]) for tab in steps], [(1, 0), (2, 1), (3, 1)])
        from game import draw_settings as pool_forms
        current = pool_forms.gacha_config(self.db, "stepup")
        pool_forms.update_gacha_config(self.db, dict(enabled=False), current["revision"], "stepup")
        self.assertEqual(self.post("request_get_select_stepup_gacha")["select_step_up_gacha_id"], 2)
        self.assertEqual(self.post("request_gacha_param2")["stepup"][0]["gacha_id"], 2)

    def test_independent_dynamic_stepup_orders_and_panels(self):
        for group, key in ((4, 73), (5, 89)):
            kind = draw_pools.create_pool(self.db, f"Special {group}", "stepup")["kind"]
            self.assertEqual(kind, f"stepup{group}")
            fixtures.open_pool(self.db, kind, [key])

        def panels():
            return {tab["gacha_id"]: (tab["title"], tab["step"])
                    for tab in self.post("request_gacha_param2")["stepup"]}

        self.assertEqual(panels(), {4: ("Special 4", 0), 5: ("Special 5", 0)})
        self.grant_material("stepup", 2)
        for group, key in ((5, 89), (4, 73)):
            args = dict(gacha_id=group, real_gacha_id=group, isUseItem=True, select_stepup=True,
                        local_request_id="shared")
            result = self.post("request_stepup_gacha", **args)
            self.assertEqual(result["gacha_result"]["chara_array"][0]["char_id"], key)
            self.assertEqual(self.post("request_stepup_gacha", **args), result)
            self.assertEqual(panels()[group][1], 1)
            if group == 5:
                self.assertEqual(panels()[4][1], 0)
        draw_pools.delete_pool(self.db, "stepup4")
        self.assertEqual(panels(), {5: ("Special 5", 1)})
        self.post("create_bill_stepup_gacha", gacha_id=4, real_gacha_id=4, expected=400)

    def test_stepup_preview_uses_distinct_verified_forms_without_changing_pool(self):
        for model, stars, name in ((179, 5, "徳川家康"), (180, 6, "征夷大将軍・徳川家康"), (181, 7, "東照大権現")):
            row = definitions.definition(model, model, model - 20)
            row.update(name=name, star_id=stars)
            row["param"].update(em_name=name, rarity_id=stars)
            self.catalog.update(definitions.parse_rows([row]))
            self.catalog[model]["star_level"] = stars
        fixtures.publish_rarities(self.db, self.catalog)
        fixtures.open_pool(self.db, "stepup", [181])
        panel = self.post("request_gacha_param2")["stepup"][0]
        self.assertEqual((panel["rarity_id"], panel["chara_model_id"], panel["evoCharaModelIdList"]),
                         (5, 178, [179, 180]))
        with core.transaction(self.db, Activities, write=False) as tx:
            self.assertEqual(gacha.configured_pool(tx, self.catalog, "stepup")[0], [181])
        self.catalog[180]["resource_only"] = True
        panel = self.post("request_gacha_param2")["stepup"][0]
        self.assertEqual((panel["chara_model_id"], panel["evoCharaModelIdList"]), (180, [180]))

    def test_ticket_page_preview_and_empty_pool(self):
        fixtures.open_pool(self.db, "stepup", self.catalog)
        fixtures.open_pool(self.db, "box", self.catalog)
        before = self.post("request_stock")
        for key, row in self.catalog.items():
            row["resource_only"] = key != 73
        params = self.post("request_gacha_param2")
        self.assertTrue(params["gachaPossible"])
        panel = params["stepup"][0]
        self.assertEqual(panel["items"], ["銅ダルマの鍵×1", "", "", "", ""])
        self.assertEqual(panel["chara_model_id"], 27)
        self.assertEqual(panel["evoCharaModelIdList"][0], 27)
        self.assertEqual(self.catalog[73]["model_id"], 28)
        self.assertEqual(params, self.post("request_gacha_param2"))
        self.catalog[73]["resource_only"] = True
        empty = self.post("request_gacha_param2")
        self.assertIsNone(empty["stepup"])
        self.assertFalse(empty["gachaPossible"])
        self.assertEqual(empty["box"]["numRemain"], 0)
        self.assertEqual(self.post("request_stock"), before)

    def test_draw_schedules_are_independent(self):
        fixtures.open_pool(self.db, "friend", self.catalog)
        fixtures.open_pool(self.db, "paid", self.catalog)
        fixtures.open_pool(self.db, "boss", self.catalog)
        fixtures.open_pool(self.db, "stepup", self.catalog)
        fixtures.open_pool(self.db, "box", self.catalog)
        from game import draw_settings as pool_forms

        def schedule(kind, **changes):
            row = pool_forms.gacha_config(self.db, kind)
            pool_forms.update_gacha_config(self.db, changes, row["revision"], kind)

        schedule("stepup", title="Step", description="Steps", ends_at=1)
        schedule("box", title="Box", description="Boxes")
        panel = self.post("request_gacha_param2")
        self.assertIsNone(panel["stepup"])
        self.assertEqual(panel["box"]["title"], "Box")
        self.assertEqual(self.post("request_get_select_stepup_gacha")["select_step_up_gacha_id"], 0)
        self.post("create_bill_stepup_gacha", gacha_id=1, real_gacha_id=1, expected=400)
        self.post("request_campaign_gacha", gacha_id=32)
        schedule("stepup", ends_at=None, enabled=True)
        schedule("box", ends_at=1)
        panel = self.post("request_gacha_param2")
        self.assertEqual(panel["stepup"][0]["title"], "Step")
        self.assertEqual(panel["box"]["boxMode"], 0)
        self.post("request_box_gacha_reset", vc="63000", expected=400)
        self.post("request_campaign_gacha", gacha_id=32, expected=400)
        schedule("boss", enabled=False)
        self.post("request_boss_get_gacha_param", chara_id=73, expected=400)
        self.post("create_bill_boss_gacha", chara_id=73, expected=400)
        self.post("create_bill_gacha", gacha_id=1, num=1, expected=400)
        schedule("paid", enabled=False)
        self.post("create_bill_gacha", gacha_id=1, num=1, local_request_id="after", expected=400)
        self.post("request_friend_gacha", gacha_id=1, num=1, app_time=-1, use_item=0)

    def test_pool_types_are_independent_across_panels_draws_and_resets(self):
        def configure(kind, keys, revision=0):
            if not revision:
                fixtures.open_pool(self.db, kind, keys)
                return
            entries = [{"id": key, "weight": 1} for key in keys]
            draw_pools.save_pools(self.db, kind, entries, revision, set(self.catalog))

        configure("friend", [41])
        configure("paid", [73])
        configure("box", [41, 89])
        configure("boss", [89])
        configure("stepup", [73, 89])
        self.assertEqual(self.post("request_friend_gacha", gacha_id=1, num=1, app_time=-1,
                                   use_item=0)["chara_array"][0]["char_id"], 41)
        self.post("create_bill_gacha", gacha_id=1, num=10, expected=400)
        configure("paid", [89], 1)
        self.post("create_bill_gacha", gacha_id=1, num=10, expected=400)
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "friend", 30)
        self.post("request_boss_get_gacha_param", chara_id=73, expected=400)
        self.post("create_bill_boss_gacha", chara_id=73, expected=400)
        self.post("request_boss_gacha", chara_id=73, expected=400)
        self.assertEqual(self.post("request_boss_gacha", chara_id=89)["get_chara"]["char_id"], 89)
        self.assertEqual(self.post("request_gacha_param2")["box"]["numRemain"], 2)
        first = self.post("request_campaign_gacha", gacha_id=32)["chara_array"][0]["char_id"]
        configure("box", [73], 1)
        second = self.post("request_campaign_gacha", gacha_id=32)["chara_array"][0]["char_id"]
        self.assertEqual({first, second}, {41, 89})
        self.assertEqual(self.post("request_box_gacha_reset", vc="63000")["numRemain_"], 1)
        self.assertEqual(self.post("request_campaign_gacha", gacha_id=32)["chara_array"][0]["char_id"], 73)
        self.catalog[73]["param"]["rarity_id"] = 3
        self.catalog[89]["param"]["rarity_id"] = 4
        fixtures.publish_rarities(self.db, self.catalog)
        self.assertEqual(self.post("request_gacha_param2")["stepup"][0]["chara_model_id"] + 1, 52)
        self.grant_material("stepup", 3)
        for i in range(3):
            args = dict(gacha_id=1, real_gacha_id=1, isUseItem=True, select_stepup=True,
                        local_request_id=f"typed-{i}")
            with mock.patch.object(gacha.random, "choices", return_value=[89]) as pick:
                self.post("request_stepup_gacha", **args)
                keys = [89] if i == 2 else [89, 73]
                pick.assert_called_once_with(keys, weights=[1] * len(keys), k=1)

    def test_stepup_shows_one_bonus_and_draws_from_all_eligible_cards(self):
        self.catalog.update(definitions.parse_rows(
            [definitions.definition(i, i + 10, i) for i in range(100, 106)]))
        for i in range(100, 106):
            self.catalog[i]["param"].update(rarity_id=i-98, em_name=f"武将{i}")
        self.catalog[105]["resource_only"] = True
        fixtures.publish_rarities(self.db, self.catalog)
        fixtures.open_pool(self.db, "stepup", [41, 100, 101, 102, 103, 104])
        panel = self.post("request_gacha_param2")["stepup"][0]
        self.assertEqual(panel["items"], ["銅ダルマの鍵×1", "", "", "", ""])
        self.assertEqual(panel["chara_model_id"], 113)
        self.grant_material("stepup", 3)
        for i in range(3):
            args = dict(gacha_id=1, real_gacha_id=1, isUseItem=True, select_stepup=True,
                        local_request_id=f"step-{i}")
            with mock.patch.object(gacha.random, "choices", side_effect=lambda pool, weights, k: [pool[-1]]) as pick:
                result = self.post("request_stepup_gacha", **args)
                self.assertEqual(result, self.post("request_stepup_gacha", **args))
                pick.assert_called_once()
                self.assertEqual(pick.call_args.args[0], [104] if i == 2 else [104, 103, 102, 101, 41, 100])
            unit = result["gacha_result"]["chara_array"][0]
            self.assertEqual(unit["char_id"], 104 if i == 2 else 100)
            self.assertIn(unit, self.post("request_stock")["stock_array"])

    def test_apk_stepup_tickets_then_two_distinct_draws(self):
        fixtures.open_pool(self.db, "stepup", self.catalog)
        self.grant_material("stepup", 1)
        args = dict(gacha_id=1, real_gacha_id=1, isUseItem=True, select_stepup=True)
        self.assertEqual(self.post("request_gacha_param2")["stepup"][0]["num"], 1)
        self.post("request_stepup_gacha", **dict(args, real_gacha_id=2), expected=400)
        self.post("request_stepup_gacha", **dict(args, isUseItem=False), expected=400)
        draw = self.post("request_stepup_gacha", **args)
        self.assertEqual(len(draw["gacha_result"]["chara_array"]), 1)
        self.assertEqual(self.post("request_gacha_param2")["stepup"][0]["num"], 0)
        self.post("request_stepup_gacha", **args, expected=2002)
        self.grant_material("stepup", 2)
        for step in (2, 3):
            self.assertEqual(self.post("request_gacha_param2")["stepup"][0]["step"], step - 1)
            args["local_request_id"] = f"step-{step}"
            self.post("create_bill_stepup_gacha", **dict(args, isUseItem=False))
            result = self.post("request_stepup_gacha", **args)
            self.assertEqual(self.post("request_stepup_gacha", **args), result)
        self.assertEqual(character_inventory.count(self.db, "1"), 4)
        self.assertEqual(self.post("request_gacha_param")["friend_p"], 0)

    def test_training_missions_and_stepup(self):
        fixtures.open_pool(self.db, "stepup", self.catalog)
        fixtures.open_pool(self.db, "boss", self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.post("request_stepup_gacha", expected=400)
        self.post("request_battleSeq", area_id=1, cam_mode=False, help_user_id=0)
        self.post("request_useStamina", area_id=1, cam_mode=False, use_stamina=1)
        self.post("request_battle_clr", btlclr_json='{"area_id":1}')
        report = {key: 10 for key, _, _ in missions.GOALS}
        for _ in range(2):
            self.post("request_mission_update_battle_param", **report, defeat_enemy_array=[])
        self.assertEqual(self.post("request_mission")["m_user_data"][0]["em_mission_line"], 8)
        self.assertEqual(self.post("request_gacha_param")["friend_p"], 0)
        self.assertEqual(self.post("request_bigboss_top")["point"], 0)
        self.summon_raid()
        self.assertEqual(self.post("request_bigboss_history")["historys"], [])
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", 3, "fixture", 3, 1)
        for i in range(3):
            step = self.post("request_gacha_param2")["stepup"][0]
            self.assertEqual(step["step"], i)
            self.assertEqual(step["evoCharaModelIdList"][0], step["chara_model_id"])
            args = dict(local_request_id=str(i), gacha_id=1, real_gacha_id=1, isUseItem=True, select_stepup=True)
            draw = self.post("request_stepup_gacha", **args)
            self.assertEqual(draw, self.post("request_stepup_gacha", **args))
        self.assertEqual(draw["gacha_result"]["chara_array"][0]["param"]["rarity_id"],
                         max(row["param"]["rarity_id"] for row in self.catalog.values()))
        self.post("request_boss_gacha", chara_id=73)
        self.assertEqual(self.post("request_gacha_param")["friend_p"], 0)

    @mock.patch("game.event_boards.draw_reward", lambda _: 40)
    def test_friend_gifts_and_support(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        self.post("request_battleSeq", area_id=1, cam_mode=False, help_user_id=2)
        self.post("request_useStamina", area_id=1, cam_mode=False, use_stamina=1)
        self.post("request_battle_clr", btlclr_json='{"area_id":1}')
        self.post("request_support_bonus", myId=1, tgtId=2, isFriend=True, point=500, expected=400)
        bonus = dict(myId=1, tgtId=2, isFriend=True, point=10)
        self.assertEqual(self.post("request_support_bonus", **bonus)["friend_p_add"], 10)
        self.post("request_support_bonus", **bonus, expected=400)
        self.assertEqual(self.post("request_stock_friend")["friendUseList"], [2])
        self.assertEqual(self.post("request_battle_friend_list", big_boss=False)["drawList"][0]["useCount"], 1)
        old = wallet.balance(self.db, "2")["money"]
        self.post("request_quest_user_add_present", send_user_id=2, em_num=50000, expected=2502)
        player_fixtures.mark_tutorial_complete(self.db, "2")
        self.post("request_sugoroku", "2")
        offer = dict(sugoroku_id=1, friend_id=2, em_item_type=0, em_id=0, em_num=20, em_level=0, em_awake=0)
        self.post("request_sugoroku_user_add_present", **offer, expected=2501)
        self._roll_board([4, 4])
        self.post("request_sugoroku_user_update", sugoroku_id=1, pos_id=121, mass_id=10, add_lap_num=0,
                  move_cnt=0, friendStepItemIdList="[]")
        self.post("request_sugoroku_user_add_present", **dict(offer, em_num=50000), expected=2501)
        self.post("request_sugoroku_user_add_present", **offer)
        self.post("request_sugoroku_user_add_present", **offer, expected=2501)
        action = "request_sugoroku_user_get_present"
        gift, = self.post("request_sugoroku", "2")["sugoroku_present"]
        self.assertEqual((gift["name"], gift["num"], gift["isMoney"]), ("20両", 20, True))
        self.assertNotIn("is_from_tresure_box", gift)
        uid = gift["uid"]
        self.post(action, "2", uid_list=json.dumps([uid, uid]), expected=2501)
        self.post(action, "2", uid_list=json.dumps([uid]))
        self.post(action, "2", uid_list=json.dumps([uid]), expected=2501)
        self.assertEqual(wallet.balance(self.db, "2")["money"], old + 20)

    def _roll_board(self, face):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        # 双六随机抽取猫或狸，不再只用早期两名足轻。保留本用例的队伍定义。
        if 1381 not in self.catalog:
            self.catalog = character_definitions.load(self.db) | self.catalog
        board = self.post("request_sugoroku")
        area, = board["area_id"]
        self.post("request_sugoroku_event_start", em_sugoroku_id=board["sugoroku_id"], area_id=area,
                  help_user_id=-1, cam_mode=True)
        self.post("request_use_bp_sugoroku")
        faces = [face] if isinstance(face, int) else face
        with mock.patch("game.event_boards.throw", return_value=faces):
            self.post("request_battle_clr", btlclr_json=json.dumps(dict(area_id=area)), b_survival=0,
                      b_sugoroku=1, sugoroku_id=1, puzzle_mission_clear_num=0, medal_boost_rate=1.0)
        self.assertEqual(self.post("request_sugoroku")["dice_no_table"], faces)
        return board

    @mock.patch("game.event_boards.draw_reward", lambda _: 40)
    def test_sugoroku_board_has_complete_positions_and_wraps_to_start(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        board = self.post("request_sugoroku")
        cells = board["map_param"]
        self.assertEqual([cell["index"] for cell in cells], list(range(49)))
        self.assertEqual(board["start_pos_id"], cells[0]["pos_id"])
        self.assertEqual(cells[0]["effect_id"], 1)
        self.assertEqual((cells[8]["item_name"], cells[8]["item_num"]), ("20両", 20))
        self.assertEqual(board["sugoroku_player"]["pos_id"], board["start_pos_id"])
        for index, faces in ((16, [6, 5, 5]), (32, [6, 5, 5]), (0, [6, 6, 5])):
            self._roll_board(faces)
            position = cells[index]["pos_id"]
            move = dict(sugoroku_id=1, mass_id=cells[index]["mass_id"], add_lap_num=int(index == 0),
                        move_cnt=0, friendStepItemIdList="[]")
            for invalid in (0, 4, 183):
                self.post("request_sugoroku_user_update", **move, pos_id=invalid, expected=2501)
            self.post("request_sugoroku_user_update", **move, pos_id=position)
            player = self.post("request_sugoroku")["sugoroku_player"]
            self.assertEqual(player["pos_id"], position)
        self.assertEqual((player["lap_num"], player["move_cnt"]), (1, 0))

    @mock.patch("game.event_boards.draw_reward", lambda _: 40)
    def test_coin_square_only_credits_once(self):
        self._roll_board(2)
        before = wallet.balance(self.db, "1")["money"]
        move = dict(sugoroku_id=1, pos_id=68, mass_id=6, add_lap_num=0, move_cnt=0, friendStepItemIdList="[]")
        receipt = self.post("request_sugoroku_user_update", **move)
        self.assertEqual(self.post("request_sugoroku_user_update", **move), receipt)
        self.assertEqual(wallet.balance(self.db, "1")["money"], before+20)

    @mock.patch("game.event_boards.draw_reward", lambda _: 40)
    def test_boards(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.post("request_quest_user_move", quest_id=1, map_id=1, expected=2502)
        self.post("request_quest_open_door", pos_id_x=2, pos_id_y=0, obj_type=7, expected=2502)
        self.post("request_quest_user_update", old_pos_id_x=0, old_pos_id_y=0, expected=2502)
        for pos, face in ((17, [6, 5, 5]), (33, [6, 5, 5]), (1, [6, 6, 5])):
            board = self._roll_board(face)
            old = wallet.balance(self.db, "1")["money"]
            self.post("request_sugoroku_dice_throw_again", sugoroku_id=1, expected=2501)
            move = dict(sugoroku_id=1, pos_id=board["map_param"][pos-1]["pos_id"],
                        mass_id=board["map_param"][pos-1]["mass_id"],
                        add_lap_num=int(pos == 1), move_cnt=0, friendStepItemIdList="[]")
            receipt = self.post("request_sugoroku_user_update", **move)
            self.assertEqual(self.post("request_sugoroku_user_update", **move), receipt)
        self.assertEqual(self.post("request_sugoroku")["sugoroku_player"]["lap_num"], 1)
        self.assertEqual(wallet.balance(self.db, "1")["money"], old)
        reward, = self.post("request_mail_list", page=1)["mailList"]
        self.assertEqual(self.post("request_mail_open", uid=reward["uid"])["money"], 100)
        self.assertEqual(wallet.balance(self.db, "1")["money"], old + 100)

    def test_only_non_raid_event_uses_entry_skill_rates(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.catalog[25] = character_definitions.load(self.db)[25]
        skill = self.catalog[41]["param"]["em_cnat"]
        skill.update(em_cnattypeid=21, em_cnat_cf=2.0)
        self.post("request_bigboss_top")
        self.summon_raid()
        boss = self.post("request_bigboss_list", page_no=1)["bossList"][0]
        self.post("request_bigboss_battleSeq", uid=boss["uniqueID"], finder_id=boss["finderID"],
                  lv=boss["lv"], use_bp=1, helper_id=0)
        skill.update(em_cnattypeid=43, em_cnat_cf=1.5)
        result = self.post("request_bigboss_result", damage=100)
        self.assertEqual((result["ryo"], result["exp"]), (25, 5))
        self.assertEqual(self.post("request_bigboss_result", damage=100), result)
        before = wallet.balance(self.db, "1")["money"]
        self.post("request_awake_event_special_start", area_id=62002, cam_mode=True, help_user_id=-1)
        self.post("request_use_bp_awake_event")
        skill.update(em_cnattypeid=0)
        self.post("request_battle_clr", btlclr_json='{"area_id":62002}', b_sugoroku=0, b_survival=0)
        self.assertEqual(wallet.balance(self.db, "1")["money"], before + 75)

    def test_battle_mission_projection_on_retry(self):
        from tests import tutorial_fixture

        self.assertIsNone(tutorial_fixture.build_tutorial_battle(41)["battleSeq"]["puzzle_mission"])
        player_fixtures.mark_tutorial_complete(self.db, "1")
        # Both pot prizes and battle waves use the board's full cat and tanuki roster.
        self.catalog = character_definitions.load(self.db) | self.catalog
        self.post("request_sugoroku")
        self.summon_raid()
        boss = self.post("request_bigboss_list")["bossList"][0]
        raid = dict(uid=boss["uniqueID"], finder_id=boss["finderID"], lv=boss["lv"], use_bp=1)
        for action, args, slot, field in (
            ("request_bigboss_battleSeq", raid, "raid_run", "seq"),
            ("request_awake_event_special_start", dict(area_id=62002, cam_mode=True, help_user_id=-1),
             "board.battle", "battleSeq"),
            ("request_sugoroku_event_start", dict(area_id=62003, cam_mode=True, help_user_id=-1, em_sugoroku_id=1),
             "board.battle", "m_battle_sequence"),
        ):
            with self.subTest(action=action):
                response = self.post(action, **args)
                self.assertIsNone(response[field]["puzzle_mission"])
                with core.transaction(self.db, Activities) as tx:
                    run = tx.snapshot("1", slot)
                    run["response"][field]["puzzle_mission"] = []
                    tx.store("1", slot, run)
                self.assertEqual(self.post(action, **args), response)
                with core.transaction(self.db, Activities) as tx:
                    self.assertEqual(tx.snapshot("1", slot), run)

    def test_raid_lifecycle(self):
        self.open_raid()
        player_fixtures.mark_tutorial_complete(self.db, "1")
        top = self.post("request_bigboss_top")
        self.assertTrue(top["onSeason"])
        self.summon_raid()
        boss = self.post("request_bigboss_list", page_no=1)["bossList"][0]
        target = dict(uid=boss["uniqueID"], finder_id=boss["finderID"], lv=boss["lv"])
        ready = self.post("request_bigboss_ready", **target)
        self.assertEqual(ready["userID"], "1")
        self.assertEqual([r["point"] for r in ready["bpRates"]], [1, 2, 3])
        self.post("request_battle_compo", help=0, discovery=1, big_boss=True)
        start = dict(**target, use_bp=2, helper_id=0)
        sequence = self.post("request_bigboss_battleSeq", **start)
        self.assertEqual(sequence, self.post("request_bigboss_battleSeq", **start))
        self.assertEqual(sequence["param"]["area_array"][0]["battle_array"][0]["game_time"], 60)
        seq = sequence["seq"]
        self.assertTrue(seq["battle_sequence"][0]["slot_array"][0]["boss"])
        slot = seq["battle_sequence"][0]["slot_array"][0]
        self.assertNotEqual(slot["chara_id"], 41)
        self.assertEqual(slot["param"]["model_id"], boss["modelID"])
        self.assertEqual(seq["atk_rate"], 2.5)
        key = dict(return_key=seq["return_key"])
        self.assertEqual(self.post("request_battle_return_check", **key), {"battle": False, "bigboss": True})
        self.post("request_useBp")
        before = wallet.balance(self.db, "1")["money"]
        result = dict(damage=100, medal_boost_rate=999)
        first = self.post("request_bigboss_result", **result)
        self.assertEqual(first, self.post("request_bigboss_result", **result))
        self.assertEqual(first["bossParam"]["hp"], boss["hp"]-100)
        self.assertEqual(first["now_bp"], 1)
        self.assertEqual(first["resultType"], 2)
        self.assertEqual(wallet.balance(self.db, "1")["money"], before + first["ryo"])
        self.assertFalse(self.post("request_battle_return_check", **key)["bigboss"])
        self.post("request_bigboss_battleSeq", **target, use_bp=1)
        win = self.post("request_bigboss_result", damage=2**50, medal_boost_rate=1)
        self.assertEqual(win["resultType"], 1)
        self.assertEqual(win["bossParam"]["hp"], 0)
        top = self.post("request_bigboss_top")
        self.assertEqual((top["point"], top["next_point"], top["rank"]), (75, 25, 1))
        self.assertEqual(top["remaining_num"], -1)
        self.assertEqual(win["ryo"], 100)
        self.assertEqual(self.post("request_bigboss_result", damage=2**50, medal_boost_rate=1), win)
        self.post("request_bigboss_ready", **target, expected=2008)
        rows = self.post("request_bigboss_history", **target, page_no=1)["historys"]
        self.assertEqual((rows[0]["attackNum"], rows[0]["attackTotalValue"]), (2, 500))
        self.post("request_use_item", item_id=11, num=1, expected=2002)
        with core.transaction(self.db, Activities) as tx:
            player_fixtures.grant_item(tx, "1", 11, "闘志回復薬（小）", 1, 55)
        self.assertEqual(self.post("request_use_item", item_id=11, num=1)["now_bp"], 1)

    def test_raid_help(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        player_fixtures.mark_tutorial_complete(self.db, "2")
        player_fixtures.mark_tutorial_complete(self.db, "guest")
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        self.summon_raid()
        boss = self.post("request_bigboss_list")["bossList"][0]
        target = dict(uid=boss["uniqueID"], finder_id=boss["finderID"], lv=boss["lv"])
        self.post("request_bigboss_ready", "2", **target, expected=2008)
        self.post("request_bigboss_help", uid=target["uid"])
        self.assertEqual(self.post("request_bigboss_list", "2")["bossNum"], 1)
        self.post("request_bigboss_ready", "guest", **target, expected=2008)
        compo = self.post("request_battle_compo", "2", help=1, discovery=41, big_boss=True)
        self.assertEqual(compo["equip_array"][-1]["char_id"], 41)
        self.post("request_bigboss_battleSeq", "2", **target, use_bp=1)
        self.post("request_bigboss_result", "2", damage=50, medal_boost_rate=1)
        self.assertEqual(self.post("request_bigboss_ready", **target)["bossParam"]["hp"], 450)
        self.assertEqual(self.post("request_bigboss_history", **target)["historys"][0]["user_id"], 2)
        with mock.patch("game.server_clock.unix_seconds", return_value=boss["escapeTime"]):
            self.post("request_bigboss_ready", **target, expected=2009)

    def test_event_battles(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        before = wallet.balance(self.db, "1")["money"]
        published = character_definitions.load(self.db)
        self.catalog.update({k: published[k] for k in (21, 25, 29, 100138)})
        preview = self.post("request_tough_enemy_ready", tough_enemy_id=1, area_id=63001, difficulty=0)
        args = dict(area_id=63001, cam_mode=True, help_user_id=-1, attack_rate=1.0,
                    em_tough_enemy_id=1, em_difficulty=0)
        for damage, hp in ((300, 10_000), (9800, 9700)):
            sequence = self.post("request_tough_enemy_event_start", **args)["m_battle_sequence"]
            slot = sequence["battle_sequence"][0]["slot_array"][0]
            self.assertEqual((slot["chara_id"], slot["param"]["em_hpnow"]), (100138, hp))
            self.assertEqual(slot["param"]["model_id"], preview["m_toughEnemyInfo"]["m_modelID"])
            self.post("request_tough_enemy_useBp", useBp=1)
            self.post("request_tough_enemy_user_update", tough_enemy_id=1, difficulty=0,
                      damage=damage, medal_log10=1, medal_boost_rate=1)
        self.assertEqual(wallet.balance(self.db, "1")["money"], before + 50)
        # Survival has its own stamina debit and cannot inherit the paid strong-enemy battle.
        self.post("request_survival_area_clear", survival_id=1, difficulty=1, area_index=0, reward_id=1,
                  cam_mode=True, expected=2012)
        self.post("request_survival_user_update", survival_id=1, difficulty=1, times=999, stage_num=0, expected=2012)
        for action in ("user_update_for_result", "event_start_symbol_encount",
                       "user_update_symbol_encount", "user_update_for_lose"):
            self.post("request_quest_" + action, expected=2502)
        self.assertEqual(wallet.balance(self.db, "1")["money"], before + 50)

    def test_owned_actions(self):
        self.assertEqual(self.post("request_invitecode_check", invite_code="2")["result"], 0)
        self.assertEqual(self.post("request_invitecode_check", invite_code="1")["result"], 1)
        self.assertEqual(self.post("request_CharaParameter", em_id=41)["em_id"], 41)
        self.post("request_explorer_event_start", area_id=1, expected=400)
        self.assertEqual(self.post("request_syn_cam")["rate"], 1)
        self.post("request_mission_element_data_update", em_pos_no=0, em_mission_id=1,
                  em_mission_value=999, expected=400)
        self.post("request_mission_userdata_update", em_difficulty=1, em_mission_line=8, expected=400)
        self.assertEqual(self.post("request_mission")["m_user_data"][0]["em_mission_line"], 0)
        self.post("request_mission_cancel_sheet", difficulty=1, mode=1, expected=400)
        self.post("request_grace_equip", chara_id=41, chara_serial_no=0, grace_id_array="[]")
        self.post("request_grace_hoju_synthesis", chara_id=41, chara_serial_no=0, grace_id_array="[1]",
                  fox_chara_id1=41, fox_chara_serial_no1=0, fox_chara_id2=73, fox_chara_serial_no2=0, expected=400)
        self.give_costume_tickets()
        self.catalog[41]["costume_model_id"] = 300017
        args = dict(em_id=41, serial_no=0, costume_change_id=300016)
        self.post("request_costume_change", **args)
        self.assertEqual(self.post("request_stock")["stock_array"][0]["costume_change_id"], 300016)
        self.post("request_costume_change_cancel", em_id=41, serial_no=0)
        self.assertEqual(self.post("request_stock")["stock_array"][0]["costume_change_id"], -1)
        for mode in ("bill", "bill_apply", "bill_unity"):
            self.post("request_costume_change_" + mode, **args, expected=400)
        self.catalog.update(definitions.parse_rows([definitions.definition(381, 381, 8)]))
        fixtures.publish_rarities(self.db, self.catalog)
        self.post("request_stock_add", chara_id=381, chara_lv=13, expected=400)
        self.assertEqual(character_inventory.count(self.db, "1"), 1)

    def _set_evolution_pair(self):
        # Test IDs intentionally differ from the verified model and collection numbers.
        for key, model, name, stars in ((73, 1, "慶次郎", 3), (89, 2, "修行中の慶次郎", 4)):
            row = self.catalog[key]
            row.update(name=name, model_id=model, star_id=stars, star_level=stars)
            row["param"].update(em_name=name, model_id=model, rarity_id=stars)
        fixtures.publish_rarities(self.db, self.catalog)

    @mock.patch("game.shop_catalog._characters", return_value=[(73, 73, "test_picture", 80000, 1)])
    def test_exchange_and_evolution(self, _characters):
        self._set_evolution_pair()
        self.catalog[73]["param"]["em_maxlv"] = 1
        offer, = self.post("request_exchange_anitama")["m_exchange_list"]
        cost = offer["em_price"] * 2
        with core.transaction(self.db, Activities) as tx:
            wallet.change(tx, "1", anitama=cost)
        old = self.post("request_exchange_anitama")
        for _ in range(2):
            self.post("request_exchange_anitama_execute", em_id=73)
        self.assertEqual(self.post("request_exchange_anitama")["m_user_anitama"], old["m_user_anitama"] - cost)
        info = self.post("request_evo_chara_id", em_id=73, awake_lv=0)
        self.assertEqual(info["evo_chara_id"], 89)
        args = dict(src_id=73, src_sn=0, dst_id=89)
        for key, name, icon in ((1001, "炎丸薬", 5), (1002, "炎の枝", 6)):
            fixtures.insert_evolution_item(self.db, "1", key, 1, 123, (1, icon, 1, 0, name, ""))
        materials = [dict(item_type=2, item_id=i, item_sn=-1) for i in (1001, 1002)]
        self.post("request_evo_compo", **args, material_array=json.dumps(materials[:1]), expected=400)
        self.assertEqual(character_inventory.count(self.db, "1"), 3)
        self.post("request_evo_compo", **args, material_array=json.dumps(materials))
        self.assertEqual(character_inventory.count(self.db, "1"), 3)
        self.assertCountEqual([u["char_id"] for u in self.post("request_stock")["stock_array"]], [41, 73, 89])

    def test_box(self):
        fixtures.open_pool(self.db, "box", self.catalog)
        panel = self.post("request_gacha_param2")["box"]
        self.assertEqual((panel["boxMode"], panel["boxReset"], panel["numRemain"]), (0, 1, 3))
        self.assertEqual((panel["medalName"], panel["nowCost"]), ("魂", 0))
        # The actual normal tab posts 32 for a single draw, including before
        # refilling a partly used box. Refilling grants no additional unit.
        self.post("request_campaign_gacha", gacha_id=32)
        self.assertEqual(self.post("request_gacha_param2")["box"]["numRemain"], 2)
        before = self.post("request_stock")
        self.assertEqual(self.post("request_box_gacha_reset", vc="63000"), {"numRemain_": 3})
        self.assertEqual(self.post("request_stock"), before)
        self.assertEqual(self.post("request_gacha_param2")["box"]["numRemain"], 3)
        draws = [self.post("request_campaign_gacha", gacha_id=32)["chara_array"][0]["char_id"]
                 for _ in range(3)]
        self.assertEqual(set(draws), set(self.catalog))
        self.assertEqual(self.post("request_gacha_param2")["box"]["numRemain"], 0)
        self.post("request_campaign_gacha", gacha_id=32, expected=400)
        self.assertEqual(self.post("request_box_gacha_reset", vc="63000")["numRemain_"], 3)
        self.assertEqual(self.post("request_gacha_param2")["box"]["numRemain"], 3)

    def test_known_routes_and_inactive_modes(self):
        self._set_evolution_pair()
        self.assertEqual(self.post("request_evo_chara"), {"em_id_array": []})
        unit = character_definitions.stock_character(self.catalog, 73, db=seed_db())
        inventory_fixtures.grant(self.db, "1", unit)
        self.assertEqual(self.post("request_evo_chara"), {"em_id_array": [{"em_id": 73}]})
        fixtures.open_pool(self.db, "stepup", self.catalog)
        fixtures.open_pool(self.db, "boss", self.catalog)
        self.assertEqual(len(REQUEST_PATHS), 189)
        self.post("request_unknown", http=404)
        self.post("request_stock_friend_extra", http=404)
        arguments = {"adv_part_chara_get": {"chara_id_list": [41]}, "moba_req": {"mobafriend": "[2]"},
                     "boss_get_gacha_param": {"chara_id": 41}}
        self.post("request_shop_lucky_bag_contents", bag_id=1, expected=400)
        for name, view in simulated_catalog.VIEWS.items():
            if (name.startswith(("awake_event", "bigboss", "survival", "sugoroku", "tough_enemy", "quest"))
                    or name in ("use_bp_quest", "support_bonus", "shop_lucky_bag_contents")):
                continue  # covered by their signed lifecycle tests
            with self.subTest(name=name):
                response = self.post("request_" + name, **arguments.get(name, {}))
                if name == "boss_get_gacha_param":
                    self.assertEqual(response, dict(cost=0, stock=0, web_page_view_chara_id=41))
                    continue
                self.assertEqual(set(response), set(view))
                if name == "adv_part_chara_get":
                    self.assertEqual(response, dict(isAdvPartGet=False, stageNameList=[], charaNameList=[]))
                elif name not in ("shop_item", "shop_lucky_bag"):
                    self.assertNotEqual(response, view)
        before = wallet.balance(self.db, "1")
        for name in simulated_catalog.INACTIVE:
            with self.subTest(name=name):
                self.post(name, expected=mock.ANY)
        self.assertEqual(wallet.balance(self.db, "1"), before)
        self.assertTrue(game.player.save_exists(self.db, "1"))
        self.post("request_quest_event_start", em_quest_id=99, expected=2502)
        self.post("request_user_account_delete", http=400)
