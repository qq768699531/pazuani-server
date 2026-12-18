import base64
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from email.message import Message
from types import SimpleNamespace
from unittest import mock
from urllib.parse import urlencode

import account_handler
import character_inventory
import database.player
import gacha
import missions
import preferences
import service
import simulated_catalog
import wallet
import wire_protocol
from . import fixtures, test_character_definitions as definitions


class SimulationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = fixtures.two_databases(temp.name)
        for init in (database.player.initialize_saves, character_inventory.initialize,
                     preferences.initialize, gacha.initialize):
            init(self.db)
        self.catalog = definitions.catalog()
        for i, user in enumerate(("1", "2", "guest")):
            character_inventory.acquire_starter(self.db, user, i, (41, 73, 89)[i], self.catalog)
        self.config = (b"local-cipher", b"local-signature", 63000)

    def post(self, action, user="1", *, expected=0, http=200, **args):
        h = object.__new__(account_handler.AccountHandler)
        h.server = SimpleNamespace(db=self.db, character_inventory_enabled=True,
                                   character_placeholder_defaults=True,
                                   character_catalog=self.catalog, original_config=self.config)
        h.path = "/~app03/v63000/" + action + ".php"
        cipher, signing, _ = self.config
        text = json.dumps(dict(user_id=user, session_id="s", device_id="d", **args))
        if action == "request_useStamina":
            text = text[:-1] + ', "user_id": 2}'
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
        else:
            self.assertEqual(json.loads(header)["id"], expected)
        return json.loads(data) if data else None

    def test_friend_lifecycle(self):
        self.assertEqual(self.post("request_stock_friend"), {"friends": [], "friend_req": [], "friendUseList": []})
        self.post("request_stock_friend", "missing", http=409)
        self.post("request_stock_friend", "", http=400)
        self.post("request_request_friend", tgt_id=True, http=400)
        self.post("request_check_friend", tgt_id=1, expected=400)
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
        self.assertEqual(self.post("request_battle_friend_list")["drawList"][0]["param"]["friend_id"], 2)
        self.assertEqual(self.post("request_teaminfo", tgt_user_id=2)["equip_array"][0]["char_id"], 73)
        self.post("request_delete_friend", "2", tgt_id=1)
        self.assertEqual(self.post("request_stock_friend")["friends"], [])
        alias = self.post("request_invite_code", "guest")["user_id"]
        self.assertEqual(self.post("request_check_friend", tgt_id=alias)["equip"]["char_id"], 89)

    def test_draw_store_retrieve_protect_and_sell(self):
        with mock.patch.object(gacha.random, "choices", return_value=[73]):
            result = self.post("request_campaign_gacha", gacha_id=1, local_request_id="campaign")
        self.assertEqual(result["first_flag"], [1])
        self.assertEqual(result, self.post("request_campaign_gacha", gacha_id=1, local_request_id="campaign"))
        unit = {"chara_id": 73, "serial_no": 0}
        rows = json.dumps([unit])
        self.post("request_update_newflag_user_stock", chara_list=rows, isStorageRoom=False)
        self.post("request_send_chara_storage_room", chara_list=rows)
        stored = self.post("request_mypage_chara_storage_room_chara")["stockCharaList"]
        self.assertFalse(stored[0]["new_flag"])
        self.assertEqual(character_inventory.count(self.db, "1")["num"], 1)
        self.post("request_stock_sell", chara_list=rows, expected=400)
        self.post("request_return_chara_wating_room", chara_list=rows)
        self.post("request_update_favorites_user_stock", chara_list=json.dumps([{**unit, "favorites": 1}]),
                  isStorageRoom=False)
        self.post("request_stock_sell", chara_list=rows, expected=400)
        self.post("request_update_favorites_user_stock", chara_list=json.dumps([{**unit, "favorites": 0}]),
                  isStorageRoom=False)
        before = wallet.balance(self.db, "1")
        self.post("request_stock_sell", chara_list=json.dumps([unit, {"chara_id": 41, "serial_no": 0}]),
                  expected=400)
        self.assertEqual(wallet.balance(self.db, "1"), before)
        sale = self.post("request_stock_sell", chara_list=rows)
        self.assertEqual(sale["new_ryo"], before["money"] + sale["ryo"])
        self.assertEqual(character_inventory.count(self.db, "1")["num"], 1)
        self.post("request_stock_sell", chara_list=rows, expected=400)
        self.assertEqual(wallet.balance(self.db, "1")["money"], sale["new_ryo"])
        with mock.patch.object(gacha.random, "choices", return_value=[73] * 10):
            draw = self.post("request_friend_gacha", gacha_id=1, num=10, app_time=-1, use_item=0)
        self.assertEqual([unit["serial_no"] for unit in draw["chara_array"]], list(range(1, 11)))
        self.assertEqual(draw["first_flag"], [0] * 10)
        self.post("request_stock_sell", chara_list=rows, expected=400)
        self.assertEqual(character_inventory.count(self.db, "1")["num"], 11)

    def test_training_spends_and_settles_once(self):
        params = {"cam_mode": False, "adv_event_mode": False}
        self.assertEqual(self.post("request_mypage_stage", **params)["stage_array"], [])
        database.player.mark_tutorial_complete(self.db, "1")
        stage = self.post("request_mypage_stage", **params)["stage_array"][0]
        area = self.post("request_mypage_area", stage_id=stage["stage_id"], cam_mode=False)["area_array"][0]
        start = dict(area_id=area["area_id"], cam_mode=False)
        self.assertEqual(self.post("request_mypage_battle_start", **start)["area_param"]["area_consumption"], 1)
        self.post("request_battle_compo", help=0, discovery=0, big_boss=False)
        before = wallet.balance(self.db, "1")["money"]
        self.post("request_useStamina", **start, use_stamina=1)
        seq = self.post("request_battleSeq", **start, help_user_id=0)
        self.assertTrue(self.post("request_battle_return_check", return_key=seq["return_key"])["battle"])
        self.assertEqual(seq, self.post("request_battleSeq", **start, help_user_id=0))
        clear = json.dumps({"area_id": 1, "money": 999999})
        result = self.post("request_battle_clr", btlclr_json=clear)
        self.assertEqual((result["get_money"], result["get_exp"], result["now_stamina"]), (50, 10, 99))
        self.post("request_battle_clr", btlclr_json=clear, expected=400)
        self.assertEqual(wallet.balance(self.db, "1")["money"], before + 50)
        self.assertEqual(self.post("request_mypage_stage", **params)["stage_array"][0]["clr_flag"], 1)

    def test_receipt_retry_window_and_concurrent_orders(self):
        from concurrent.futures import ThreadPoolExecutor
        args = dict(sale_id=0, quantity=1, sub_id=-1)
        before = wallet.balance(self.db, "1")
        with mock.patch("server_clock.unix_seconds", return_value=100):
            with ThreadPoolExecutor(max_workers=4) as pool:
                ids = list(pool.map(lambda _: self.post("create_bill_item", **args)["id"], range(6)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(wallet.balance(self.db, "1")["money"], before["money"] + 1000)
        with mock.patch("server_clock.unix_seconds", return_value=160):
            self.assertNotEqual(self.post("create_bill_item", **args)["id"], ids[0])
        self.assertEqual(wallet.balance(self.db, "1")["anitama"], before["anitama"] + 200)

    def test_local_checkout(self):
        args = dict(sale_id=1, quantity=2, sub_id=-1)
        old = wallet.balance(self.db, "1")
        receipt = self.post("create_bill_item", **args)["id"]
        self.assertRegex(receipt, r"^local-[0-9a-f]{32}$")
        self.assertEqual(self.post("create_bill_item", **args)["id"], receipt)
        for url in ("apply_bill_item", "apply_bill_item_unity"):
            self.assertEqual(self.post(url, transaction_id=receipt)["status"], "OK")
        self.post("apply_bill_item", "2", transaction_id=receipt, expected=400)
        self.post("apply_bill_gacha", transaction_id=receipt, expected=400)
        self.post("create_bill_item", sale_id=60, quantity=1, sub_id=99, expected=400)
        self.assertEqual(self.post("request_update_money"),
                         dict(money=old["money"]+2000, anitama=old["anitama"]+200))
        self.assertEqual(self.post("request_user_item")["user_items"][0]["num"], 2)
        args["local_request_id"] = "second"
        self.assertNotEqual(self.post("create_bill_item", **args)["id"], receipt)
        self.post("create_bill_item", **dict(args, quantity=3), expected=400)
        self.post("create_bill_item", sale_id=60, quantity=1, sub_id=1)
        self.assertEqual(self.post("request_shop_lucky_bag")["m_bag_list"][0]["purchase_num"], 1)
        for mode in ("gacha", "boss_gacha", "stepup_gacha"):
            args = {"chara_id": 73} if mode == "boss_gacha" else {"gacha_id": 1}
            if mode == "gacha":
                args["num"] = 10
            order = self.post("create_bill_" + mode, **args)["id"]
            result = self.post("apply_bill_" + mode, transaction_id=order)
            self.assertEqual(result, self.post("apply_bill_" + mode, transaction_id=order))
        self.assertEqual(character_inventory.count(self.db, "1")["num"], 13)
        self.assertTrue(database.player.delete_save(self.db, "1"))
        character_inventory.acquire_starter(self.db, "1", 0, 41, self.catalog)
        self.post("apply_bill_item", transaction_id=receipt, expected=400)

    def test_training_missions_and_stepup(self):
        database.player.mark_tutorial_complete(self.db, "1")
        self.post("request_stepup_gacha", expected=400)
        self.post("request_useStamina", area_id=1, use_stamina=1)
        report = {key: 10 for key, _, _ in missions.GOALS}
        for _ in range(2):
            self.post("request_mission_update_battle_param", **report, defeat_enemy_array=[])
        self.assertEqual(self.post("request_mission")["m_user_data"][0]["em_mission_line"], 0)
        self.post("request_battle_clr", btlclr_json='{"area_id":1}')
        self.assertEqual(self.post("request_mission")["m_user_data"][0]["em_mission_line"], 8)
        self.assertEqual(self.post("request_gacha_param")["friend_p"], 170)
        self.assertEqual(self.post("request_bigboss_history")["historys"][0]["attackNum"], 1)
        for i in range(3):
            step = self.post("request_gacha_param2")["stepup"][0]
            self.assertEqual(step["step"], i+1)
            args = dict(local_request_id=str(i))
            draw = self.post("request_stepup_gacha", **args)
            self.assertEqual(draw, self.post("request_stepup_gacha", **args))
        self.assertEqual(draw["gacha_result"]["chara_array"][0]["param"]["rarity_id"],
                         max(row["param"]["rarity_id"] for row in self.catalog.values()))
        self.assertEqual(self.post("request_boss_gacha", chara_id=73)["get_chara"]["char_id"], 73)
        self.assertEqual(self.post("request_gacha_param")["friend_p"], 110)

    def test_friend_gifts_and_support(self):
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        for delta in (10, 0):
            self.assertEqual(self.post("request_support_bonus", tgtId=2, point=500)["friend_p_add"], delta)
        old = wallet.balance(self.db, "2")["money"]
        for mode, field in (("quest", "send_user_id"), ("sugoroku", "friend_id")):
            for _ in range(2):
                self.post(f"request_{mode}_user_add_present", **{field: 2}, em_num=50000)
            action = f"request_{mode}_user_get_present"
            items = self.post(action, "2")[mode + "_present"]
            self.assertEqual(len(items), 1)
            uid = items[0]["uid"]
            self.post(action, "2", uid_list=[uid, uid], expected=mock.ANY)
            self.post(action, "2", uid_list=[uid])
            self.post(action, "2", uid_list=[uid], expected=mock.ANY)
        self.assertEqual(wallet.balance(self.db, "2")["money"], old + 40)

    def test_boards(self):
        old = wallet.balance(self.db, "1")["money"]
        for i in range(6):
            self.post("request_quest_user_move", quest_id=1, map_id=1)
            args = dict(old_pos_id_x=i, old_pos_id_y=0, pos_id_x=i+1, pos_id_y=0)
            if i == 1:
                self.post("request_quest_user_update", **args, expected=2502)
                self.post("request_quest_open_door", pos_id_x=2, pos_id_y=0, obj_type=7)
            self.post("request_quest_user_update", **args)
            self.post("request_quest_user_update", **args, expected=2502)
        self.assertEqual(self.post("request_quest_charge")["base_step"], 0)
        self.post("request_use_bp_quest")
        self.assertEqual(self.post("request_quest")["quest_player"]["remaining_step_num"], 6)
        for pos in (5, 1):
            self.post("request_use_bp_sugoroku")
            self.post("request_sugoroku_user_update", pos_id=pos)
            self.post("request_sugoroku_user_update", pos_id=pos, expected=2501)
        self.assertEqual(self.post("request_sugoroku")["sugoroku_player"]["lap_num"], 1)
        self.assertEqual(wallet.balance(self.db, "1")["money"], old + 150)

    def test_known_routes_and_inactive_modes(self):
        self.assertEqual(len(service.REQUEST_PATHS), 189)
        doc = Path(__file__).resolve().parents[2] / "docs" / "V63000_ROUTES.md"
        routes = re.findall(r"^\| (GET|POST) \| `(\w+\.php)`", doc.read_text(encoding="utf8"), re.M)
        self.assertEqual(len(routes), 189)
        for method, file in routes:
            path = "/~app03/v63000/" + file
            self.assertIn(path, service.REQUEST_PATHS)
            self.assertEqual(method == "POST", path in service.IMPLEMENTED_POST_PATHS)
        self.post("request_unknown", http=404)
        self.post("request_stock_friend_extra", http=404)
        arguments = {"adv_part_chara_get": {"chara_id_list": [41]}, "moba_req": {"mobafriend": ["2"]},
                     "shop_lucky_bag_contents": {"bag_id": 1}, "boss_get_gacha_param": {"chara_id": 41}}
        for name, view in simulated_catalog.VIEWS.items():
            if name.endswith("_present") or name in ("quest_open_door", "quest_user_update", "support_bonus"):
                continue  # covered in the stateful tests
            with self.subTest(name=name):
                response = self.post("request_" + name, **arguments.get(name, {}))
                self.assertEqual(set(response), set(view))
                self.assertNotEqual(response, view)
        before = wallet.balance(self.db, "1")
        for name in simulated_catalog.INACTIVE:
            with self.subTest(name=name):
                self.post(name, expected=mock.ANY)
        self.assertEqual(wallet.balance(self.db, "1"), before)
        self.assertTrue(database.player.save_exists(self.db, "1"))
        self.post("request_quest_event_start", expected=2502)
        self.post("request_user_account_delete", expected=400)
