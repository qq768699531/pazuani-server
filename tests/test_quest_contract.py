"""Android 6.3.0 entry responses at the signed HTTP boundary."""

import shutil
from unittest.mock import patch

from tests import inventory_fixtures
from game import character_definitions
from resources import quest_map_assets
from resources.resource_catalog import ROOT_PATH, ResourceCatalog
from tests.test_board_events import BoardEventCase


class QuestEntryContractTests(BoardEventCase):
    def fields(self, row, integers="", **other):
        # LitJson maps public fields by name. In particular 0 is not a JSON false.
        self.assertIs(type(row), dict)
        self.assertEqual(set(row), set(integers.split()) | set(other))
        for key in integers.split():
            self.assertIs(type(row[key]), int, key)
            self.assertTrue(-(2**31) <= row[key] < 2**31, key)
        for key, expected in other.items():
            self.assertIs(type(row[key]), expected, key)

    def publish(self, enabled, models=()):
        root = self.db.runtime / "resource"
        (root / "UI").mkdir(parents=True)
        (root / "UI/start.assetbundle").write_bytes(b"start")
        (root / "QuestMap").mkdir()
        bundle = "QuestMap/map_001.assetbundle"
        shutil.copyfile(self.db.assets / "resource" / bundle, root / bundle)
        manifest = self.db.runtime / "AssetList.txt"
        for model in models:
            name = f"UI/img_character/texture_char/No_{model}.assetbundle"
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.db.assets / "resource" / name, root / name)
        manifest.write_text(f"0,UI/start,1,\n134217728,QuestMap/map_001,{int(enabled)},\n", encoding="ascii")
        self.resource_catalog = ResourceCatalog(root, {"AssetList_android.txt": manifest})

    def test_disabled_bundle_on_disk_is_not_advertised_or_initialized(self):
        self.publish(False, models=(1,))
        self.assertEqual(self.act("exec_asset_update", ver_code="63000", dl_status=0, type_device=0)["val01"], 0)
        self.assertEqual(self.act("mypage")["quest_id"], 0)
        self.act("quest_init", expected=2502)
        self.act("quest", expected=2502)

    def test_explicit_quest_preload_uses_the_signed_data_update_and_versioned_manifest(self):
        self.publish(True, models=(1,))
        args = dict(ver_code="63000", dl_status=0, type_device=0)
        update = self.act("exec_asset_update", **args)
        self.assertEqual((update["val01"], update["val02"]), (1, 0))
        url = ROOT_PATH + "/AssetList_android.txt"
        bundle = self.db.runtime / "resource/QuestMap/map_001.assetbundle"
        size = bundle.stat().st_size
        self.assertEqual(self.resource_catalog.manifests[url].splitlines(),
                         [b"0,UI/start,1,0,5", f"134217728,QuestMap/map_001,1,0,{size}".encode()])
        self.assertEqual(self.act("quest_init")["map_id"], 1)

    def test_helper_selection_only_lists_loadable_current_avatars(self):
        self.publish(True, models=(1, 5))
        root = self.db.runtime / "resource"
        name = "UI/img_character_s/texture_char_s/S_No_1.assetbundle"
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.db.assets / "resource" / name, root / name)
        manifest = self.db.runtime / "AssetList.txt"
        self.resource_catalog = ResourceCatalog(root, {"AssetList_android.txt": manifest})
        self.catalog[1]["costume_model_id"] = 5
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)

        def candidates():
            return [row["param"]["friend_id"] for row in self.act("battle_friend_list", big_boss=False)["drawList"]]

        self.assertEqual(candidates(), [8])
        self.give_costume_tickets("8")
        self.act("costume_change", "8", em_id=1, serial_no=0, costume_change_id=4)
        self.assertEqual(candidates(), [-1])
        self.assertEqual(self.act("stock_friend")["friends"][0]["friend_id"], 8)
        self.act("costume_change_cancel", "8", em_id=1, serial_no=0)
        self.assertEqual(candidates(), [8])
        (root / name).unlink()
        self.act("battle_friend_list", big_boss=False, expected=400)

    def check_leader(self, row):
        unit = row["equip"]
        self.assertIs(type(unit["char_id"]), int)
        self.assertGreater(unit["char_id"], 0)
        self.assertIs(type(unit["awake_param"]["lv"]), int)
        self.assertEqual(unit["costume_change_id"], -1)
        self.assertEqual(unit["awake_param"]["awake_model_id"], 0)
        model = unit["param"]["model_id"]
        self.assertIs(type(model), int)
        self.assertGreaterEqual(model, 0)
        # Common.Utility.GetSCharaFilePath / GetLCharaFilePath add one on the client.
        textures = self.db.assets / "resource/UI/img_character/texture_char"
        self.assertTrue((textures / f"No_{model+1}.assetbundle").is_file())
        if "model_id" in row:
            self.assertEqual((row["model_id"], row["attribute"]), (model, unit["param"]["em_attribute"]))

    def enter(self, expected_helper):
        init = self.act("quest_init")
        self.fields(init, "map_id", is_outside_period=bool)
        self.assertEqual(init, {"map_id": 1, "is_outside_period": False})
        # MyPageQuestTop.isLoad also waits for the separate UserItemResponse.
        self.fields(self.act("user_item"), user_items=list)
        helpers = self.act("battle_friend_list", big_boss=False)
        self.fields(helpers, drawList=list)
        chosen, = [row for row in helpers["drawList"] if row["param"]["friend_id"] == expected_helper]
        self.fields(chosen, "point use_timer useCount", param=dict, wanderer=bool)
        friend = chosen["param"]
        self.fields(friend, "friend_id approval entry_date pl_maxcost last_login rem_friend num_friend max_friend",
                    name=str, equip=dict)
        self.check_leader(friend)
        # MyPageQuestHelper.update only passes the borrowed character for positive IDs.
        leader = friend["equip"] if friend["friend_id"] > 0 else None
        view = self.act("quest", helper_id=friend["friend_id"], help_chara_id=leader["char_id"] if leader else 0,
                        help_chara_awake=leader["awake_param"]["lv"] if leader else 0)
        self.fields(view, "quest_present_num quest_id end_time map_id start_pos_id_x start_pos_id_y",
                    quest_player=dict, quest_map_obj=list, quest_map_mass=list, quest_present=list,
                    quest_friend=list, friend_step_param=list, quest_search_point=list, is_outside_period=bool)
        self.assertEqual({key: view[key] for key in init}, init)
        self.assertEqual(view["quest_present_num"], len(view["quest_present"]))
        return view

    @patch("game.server_clock.unix_seconds", lambda: 1900000000)
    def test_solo_first_entry_covers_the_requested_grid_and_matches_reentry(self):
        view = self.enter(-1)
        player = view["quest_player"]
        self.fields(player, "model_id attribute pos_id_x pos_id_y search_point remaining_step_num "
                    "encount_adjust_rate auto_recover_rate", hp_rate=float, user_name=str, equip=dict,
                    movable_flag_array=list, damage_reduce_rate_array=list, key_num_array=list)
        self.check_leader(player)
        self.assertEqual(len(player["damage_reduce_rate_array"]), 2)
        self.assertEqual(len(player["key_num_array"]), 5)
        for key in ("key_num_array", "damage_reduce_rate_array", "movable_flag_array"):
            self.assertTrue(all(type(value) is int for value in player[key]), key)
        start = view["start_pos_id_x"], view["start_pos_id_y"]
        self.assertEqual(start, (player["pos_id_x"], player["pos_id_y"]))
        grid = quest_map_assets.load_map(view["map_id"], self.db.assets)
        masses = view["quest_map_mass"]
        for row in masses:
            self.fields(row, "mass_type image_no move_flag damage_value ene_encount_rate ene_encount_table_id")
        by_code = {row["mass_type"]: row for row in masses}
        self.assertEqual(len(by_code), len(masses))
        self.assertEqual(set(by_code), set(grid.tiles))
        self.assertEqual(by_code[grid.at(start[0]-1, start[1]-1)]["move_flag"], 0)
        marker, = [obj for obj in view["quest_map_obj"] if obj["type"] == 40]
        self.assertEqual((marker["pos_id_x"], marker["pos_id_y"]), start)
        for obj in view["quest_map_obj"]:
            self.fields(obj, "type map_id pos_id_x pos_id_y param1 param2 param3 param4 param5 icon_id",
                        uid=int, name=str)
            self.assertTrue(0 <= obj["uid"] < 2**64)
            self.assertEqual(obj["map_id"], view["map_id"])
            self.assertTrue(1 <= obj["pos_id_x"] <= grid.width and 1 <= obj["pos_id_y"] <= grid.height)
        for row in view["quest_search_point"]:
            self.fields(row, "search_point_id get_point")
        self.assertCountEqual([row["search_point_id"] for row in view["quest_search_point"]], range(1, 17))
        self.assertEqual(self.enter(-1), view)

    def test_borrowed_leader_and_visible_friend_use_the_same_account(self):
        ally = character_definitions.stock_character(self.catalog, 5, db=self.db)
        inventory_fixtures.grant(self.db, "8", ally)
        self.act("equip", "8", equip_tbl_id=0, tbl_id0_id0=5, tbl_id0_sn0=0)
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)
        other = self.act("quest", "8")["quest_player"]
        view = self.enter(8)
        friend, = view["quest_friend"]
        self.fields(friend, "user_id model_id attribute pos_id_x pos_id_y pl_maxcost last_login search_point",
                    user_name=str, equip=dict, isStockMax=bool)
        self.assertEqual(friend["user_id"], 8)
        self.assertEqual((friend["model_id"], view["quest_player"]["model_id"]), (4, 0))
        self.check_leader(friend)
        for key in ("user_name", "pos_id_x", "pos_id_y", "search_point", "equip"):
            self.assertEqual(friend[key], other[key], key)

    def test_costume_matches_texture_selected_by_equip_for_both_players(self):
        self.catalog[1]["costume_model_id"] = 5
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)
        self.give_costume_tickets("7")
        self.act("costume_change", em_id=1, serial_no=0, costume_change_id=4)
        self.act("quest_init")
        player = self.act("quest")["quest_player"]
        friend, = self.act("quest", "8")["quest_friend"]
        for row in (player, friend):
            self.assertEqual(row["equip"]["param"]["model_id"], 0)
            self.assertEqual(row["equip"]["costume_change_id"], 4)
            self.assertEqual(row["model_id"], 4)
        self.act("costume_change_cancel", em_id=1, serial_no=0)
        self.assertEqual(self.act("quest")["quest_player"]["model_id"], 0)

    def test_a_friend_with_an_unpublished_portrait_does_not_block_first_entry(self):
        self.publish(True, models=(1,))
        self.catalog[1]["costume_model_id"] = 5
        self.act("request_friend", tgt_id=8)
        self.act("approval_friend", "8", tgt_id=7)
        self.act("quest_init", "8")
        self.act("quest", "8")
        self.act("quest_user_update", "8", quest_id=1, map_id=1, old_pos_id_x=36, old_pos_id_y=101,
                 pos_id_x=36, pos_id_y=100, obj_type=13, param1=0, set_hp_rate=1.0, search_point_id_list="[1]")
        self.give_costume_tickets("8")
        self.act("costume_change", "8", em_id=1, serial_no=0, costume_change_id=4)
        self.assertEqual(self.act("quest_init")["map_id"], 1)
        view = self.act("quest", helper_id=-1, help_chara_id=0, help_chara_awake=0)
        self.assertEqual(view["quest_friend"], [])
        self.assertEqual(view["friend_step_param"], [])
        before = self.money()
        self.act("quest_user_update", quest_id=1, map_id=1, old_pos_id_x=36, old_pos_id_y=101,
                 pos_id_x=36, pos_id_y=100, obj_type=13, param1=0, set_hp_rate=1.0,
                 search_point_id_list="[1,10,5]", friendStepItemIdList="[1]", friendStepItemNumList="[20]",
                 expected=2502)
        self.assertEqual(self.money(), before)
        self.act("costume_change_cancel", "8", em_id=1, serial_no=0)
        restored = self.act("quest")
        friend, = restored["quest_friend"]
        self.assertEqual((friend["user_id"], friend["pos_id_y"]), (8, 100))
        self.assertEqual(len(restored["friend_step_param"]), 1)

    def test_unavailable_costume_cannot_start_map_texture_load(self):
        self.publish(True, models=(1,))
        self.catalog[1]["costume_model_id"] = 5
        self.give_costume_tickets("7")
        self.act("costume_change", em_id=1, serial_no=0, costume_change_id=4)
        self.assertEqual(self.act("mypage")["quest_id"], 0)
        self.act("quest_init", expected=2502)
        self.act("quest", expected=2502)
        self.act("costume_change_cancel", em_id=1, serial_no=0)
        self.assertEqual(self.act("mypage")["quest_id"], 1)
        self.assertEqual(self.act("quest_init")["map_id"], 1)
        self.assertEqual(self.act("quest")["quest_player"]["model_id"], 0)
