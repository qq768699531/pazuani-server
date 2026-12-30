"""Signed Android 6.3.0 waiting-room returns use all three identity fields."""

import json

from tests import inventory_fixtures, player_fixtures
from game import character_definitions
from tests.test_simulated_routes import SignedRequestCase


class StorageReturnTests(SignedRequestCase):
    def test_incomplete_second_identity_does_not_return_either_character(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        rows = []
        for char in (73, 89):
            inventory_fixtures.grant(self.db, "1", character_definitions.stock_character(
                self.catalog, char, db=self.db))
            rows.append(dict(chara_id=char, serial_no=0))
        self.post("request_send_chara_storage_room", chara_list=json.dumps(rows))
        room = self.post("request_mypage_chara_storage_room_chara")["stockCharaList"]
        selected = [dict(uid=u["uid"], chara_id=u["char_id"], serial_no=u["serial_no"]) for u in room]
        first, second = selected
        incomplete = dict(second)
        del incomplete["uid"]
        for invalid in (incomplete, dict(second, uid=first["uid"])):
            self.post("request_return_chara_wating_room", chara_list=json.dumps([first, invalid]),
                      expected=400)
            self.assertEqual(self.post("request_mypage_chara_storage_room_chara")["stockCharaList"], room)
            self.assertEqual(self.post("request_num_stock_chara")["num"], 1)
        self.post("request_return_chara_wating_room", chara_list=json.dumps(selected))
        self.assertEqual(self.post("request_mypage_chara_storage_room_chara")["stockCharaList"], [])
        self.assertEqual(self.post("request_num_stock_chara")["num"], 3)
