"""Signed stock changes needed after ordinary battles."""

import json
from concurrent.futures import ThreadPoolExecutor

from tests import inventory_fixtures, player_fixtures
from game import character_definitions
from client.network_response import NETWORK_RESPONSE_ID
from tests.test_simulated_routes import SignedRequestCase


class StockLiveTests(SignedRequestCase):
    send = "request_send_chara_storage_room"
    room = "request_mypage_chara_storage_room_chara"
    take = "request_return_chara_wating_room"
    sell = "request_stock_sell"
    rows = '[{"chara_id":73,"serial_no":0}]'

    def setUp(self):
        super().setUp()
        player_fixtures.mark_tutorial_complete(self.db, "1")
        unit = character_definitions.stock_character(self.catalog, 73, db=self.db)
        unit["param"].update(em_money=234, anitama=2, anitama_awake=5)
        unit["awake_param"]["sell"] = 81
        inventory_fixtures.grant(self.db, "1", unit)

    def test_stored_unit_is_still_owned_and_can_be_sold_only_once_after_return(self):
        rates = self.post("request_lvup_param")["rarity"]
        self.assertTrue(rates)
        self.assertEqual({row.get("em_sell") for row in rates}, {0})
        self.post(self.send, chara_list=self.rows)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 1)
        room = self.post(self.room, session_id="another")
        stored, = room["stockCharaList"]
        self.assertEqual((stored["char_id"], stored["serial_no"], room["limitNum"]), (73, 0, 100))
        self.assertEqual(self.post(self.room, "2")["stockCharaList"], [])
        self.post(self.sell, chara_list=self.rows, expected=400)
        self.post(self.take, chara_list=json.dumps([dict(chara_id=73, serial_no=0, uid=stored["uid"])]))
        before = self.post("request_update_money")
        sale = self.post(self.sell, chara_list=self.rows)
        self.assertEqual(stored["awake_param"]["lv"], 1)
        self.assertEqual((sale["ryo"], sale["anitama"]), (81, 7))
        self.assertEqual(sale["new_ryo"], before["money"] + 81)
        self.post(self.sell, chara_list=self.rows, expected=400)
        self.assertEqual(self.post("request_update_money")["money"], sale["new_ryo"])
        entry = next(e for e in self.post("request_dukan")["chara_array"] if e["param"]["em_id"] == 73)
        self.assertEqual((entry["got_flag"], entry["find_flag"]), (0, 1))

    def test_favorite_survives_storage_round_trip_and_still_blocks_sale(self):
        self.post("request_update_favorites_user_stock",
                  chara_list=json.dumps([dict(chara_id=73, serial_no=0, favorites=1)]),
                  isStorageRoom=False)
        self.post(self.send, chara_list=self.rows)
        stored, = self.post(self.room)["stockCharaList"]
        self.assertEqual(stored["favorites"], 1)
        self.post(self.take, chara_list=json.dumps([dict(chara_id=73, serial_no=0, uid=stored["uid"])]))
        self.assertEqual(self.post(self.room)["stockCharaList"], [])
        self.post(self.sell, chara_list=self.rows, expected=NETWORK_RESPONSE_ID.RETCODE_FAVORITE_ERROR)

    def test_retrieve_cannot_overfill_the_active_stock(self):
        self.post(self.send, chara_list=self.rows)
        stored, = self.post(self.room)["stockCharaList"]
        selected = json.dumps([dict(chara_id=73, serial_no=0, uid=stored["uid"])])
        unit = character_definitions.stock_character(self.catalog, 89, db=self.db)
        for index in range(99):
            inventory_fixtures.grant(self.db, "1", dict(unit, serial_no=index))
        self.assertEqual(self.post("request_num_stock_chara")["num"], 100)
        self.post(self.take, chara_list=selected, expected=400)
        self.assertEqual(len(self.post(self.room)["stockCharaList"]), 1)
        self.post(self.sell, chara_list='[{"chara_id":89,"serial_no":0}]')
        self.post(self.take, chara_list=selected)
        self.assertEqual(self.post("request_num_stock_chara")["num"], 100)

    def test_concurrent_sales_pay_for_only_one_copy(self):
        before = self.post("request_update_money")["money"]
        with ThreadPoolExecutor(2) as executor:
            results = list(executor.map(lambda _: self.post(
                self.sell, chara_list=self.rows, expected=(0, 400)), range(2)))
        self.assertEqual(sum("new_ryo" in r for r in results), 1)
        self.assertEqual(self.post("request_update_money")["money"], before + 81)
