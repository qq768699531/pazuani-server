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
        return json.loads(data)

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
        for name, view in simulated_catalog.VIEWS.items():
            with self.subTest(name=name):
                self.assertEqual(self.post("request_" + name), view)
        before = wallet.balance(self.db, "1")
        for name in simulated_catalog.INACTIVE:
            with self.subTest(name=name):
                self.post(name, expected=mock.ANY)
        self.assertEqual(wallet.balance(self.db, "1"), before)
        self.assertTrue(database.player.save_exists(self.db, "1"))
        self.post("request_quest_event_start", expected=2502)
        self.post("request_user_account_delete", expected=400)
