"""Exercise SDK and v63000 together through the production HTTP handler."""
from tests import fixtures
import base64
from http.client import HTTPConnection
import json
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from web import account_server
from game import character_definitions, server_clock
from client import mobage_sdk, service
from host import launcher
from game import tutorial_catalog
from client import wire_protocol
from resources.resource_catalog import ResourceCatalog
from tests.isolated_server import endpoint
from tests.mysql_instance import test_db


class GameJourneyTests(unittest.TestCase):
    config = (b"isolated cipher", b"isolated signature", 63000)

    def setUp(self):
        db = test_db(self.enterContext(tempfile.TemporaryDirectory()))
        characters = character_definitions.load(db)
        address = ("127.0.0.1", 0)
        server = account_server.AccountServer(
            address, db, self.config, signed_protocol_enabled=True, configured_address=address,
            character_catalog=characters,
            tutorial_definitions=tutorial_catalog.load(db, characters))
        self.addCleanup(server.server_close)
        self.address = server.server_address
        server.game_endpoint = endpoint(self.address[1])
        server.trusted_proxies = ("127.0.0.1",)
        server.resource_catalog = ResourceCatalog()
        self.server = server
        fixtures.seed_guide_pools(db, characters, startup=True)
        server.RequestHandlerClass = launcher.ServerHandler
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def request(self, path, body=None, content_type="application/x-www-form-urlencoded", *, cookie=""):
        conn = HTTPConnection(*self.address, timeout=10)
        try:
            conn.request("GET" if body is None else "POST", path, body,
                         {"Content-Type": content_type, "X-Real-IP": "127.0.0.1", "X-Forwarded-Proto": "http",
                          "Cookie": cookie})
            response = conn.getresponse()
            self.cookie = response.getheader("Set-Cookie", "").partition(";")[0]
            data = response.read()
            self.assertEqual(response.status, 200, path)
            return data
        finally:
            conn.close()

    def sdk(self, action, session_id="", argument=""):
        body = json.dumps(dict(action=action, device_id="sdk-device", session_id=session_id, argument=argument))
        return json.loads(self.request(mobage_sdk.PATH, body, "application/json"))

    def game(self, path, payload=None):
        cipher, signing, _ = self.config
        body = None
        if payload is not None:
            text = json.dumps(payload)
            if path == service.USE_STAMINA_PATH:
                # GamePuzzle.Update appends the Int32 form after NetworkManager's string ID.
                text = text[:-1] + ', "user_id": ' + str(int(payload["user_id"])) + '}'
            body = urlencode(dict(signature=wire_protocol.sign(text, signing),
                                  data=base64.b64encode(wire_protocol.transform(text.encode(), cipher))))
        raw = wire_protocol.transform(base64.b64decode(self.request(path, body)), cipher)
        signature, header, data = raw.decode().split("\n", 2)
        self.assertEqual(signature, wire_protocol.sign(header + "\n" + data, signing))
        self.assertEqual(json.loads(header)["id"], 0, path)
        return json.loads(data) if data else None

    def post(self, name, **fields):
        return self.game(f"/~app03/v63000/request_{name}.php", {**self.identity, **fields})

    def login(self, *, saved_key=None):
        self.assertEqual(self.game(service.VERSION_PATH)["app_version"], 63000)
        profile = self.sdk("CheckLoginStatus")
        self.assertEqual(profile["callback"], "addLoginListenerComp")
        self.assertEqual(profile["message"], "100000000")
        temporary = self.game(service.TEMPORARY_CREDENTIAL_PATH)
        self.sdk_session = profile["session_id"]
        token = self.sdk("AuthorizeToken", self.sdk_session, temporary["oauth_token"])
        self.assertEqual(token["callback"], "AuthorizeTokenSuccess")
        self.identity = dict(device_id="unity-device", user_id=profile["message"],
                             session_id=temporary["session_id"])
        self.identity.update(self.post("token_credential", verifier=token["message"]))
        self.post("root_flag_update", root_flag=0)
        limits = self.post("exec_asset_update", ver_code="63000", dl_status=0, type_device=0)
        for key in ("val05", "val06", "val07"):
            self.assertGreater(limits[key], 0)
        self.post("tutorial_progress")
        self.post("update_mobaname")
        if saved_key:
            self.assertEqual(self.post("battle_return_check", return_key=saved_key),
                             dict(battle=False, bigboss=False))
        self.assertFalse(self.post("user_account_delete_check")["isAccountDelete"])
        return self.post("title_param", vc="63000")["br"]

    def test_returning_device_downloads_owned_images_before_opening_stock(self):
        from pathlib import Path
        from resources.resource_catalog import load_runtime_catalog, ANDROID_LIST
        self.first_clear()
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        folder = root / "resource/UI/img_character_s/texture_char_s"
        folder.mkdir(parents=True)
        portraits = root / "resource/UI/img_character/texture_char"
        portraits.mkdir(parents=True)
        (root / "resource/UI/base.assetbundle").write_bytes(b"ui")
        for title in ("AssetList", "AssetListTutorial"):
            (root / (title + ".txt")).write_text("0,UI/base,1\n")
        for model in (1, 21, 89):
            (folder / f"S_No_{model}.assetbundle").write_bytes(b"avatar")
            (portraits / f"No_{model}.assetbundle").write_bytes(b"large")
        for _ in range(2):
            _, self.server.resource_catalog = load_runtime_catalog(root)
            self.assertEqual(self.post("exec_asset_update", dl_status=0, type_device=0,
                                       ver_code="63000")["val01"], 1)
            self.assertTrue(self.cookie.startswith("bundle="))
            manifest = self.request(ANDROID_LIST, cookie=self.cookie)
            for model in (1, 21):
                row = f"32768,UI/img_character_s/texture_char_s/S_No_{model},1,0,6\n".encode()
                self.assertEqual(manifest.count(row), 1)
                self.assertEqual(manifest.count(f"0,UI/img_character/texture_char/No_{model},1,0,5\n".encode()), 1)
            self.assertNotIn(b"No_89,", manifest)
            self.assertNotIn(b"No_", self.request(ANDROID_LIST))
            self.post("exec_asset_update", session_id="invalid", ver_code="63000", dl_status=0, type_device=0)
            self.assertNotIn(b"No_", self.request(ANDROID_LIST, cookie=self.cookie))

    def test_first_login_with_device_battle_from_another_save(self):
        self.assertEqual(self.login(saved_key="previous-device-battle"), service.TITLE_FIRST_PLAY)
        self.assertEqual(self.post("savedata_check")["result"], 0)
        # Actual 6.3.0 first selection goes straight to new_tutorial.
        self.post("savedata_create", character_id=1, inviteCode="")
        lesson = self.post("new_tutorial", cam_mode=False)
        self.assertEqual(lesson["chara_id"], 1)
        self.assertEqual(lesson["friendChara"]["char_id"], 5)
        self.assertEqual(len(lesson["battleSeq"]["battle_sequence"]), 4)

    def clear(self, area, mode):
        self.post("useStamina", cam_mode=False, area_id=area, use_stamina=-1)
        return self.post("battle_clr", btlclr_json=json.dumps(dict(area_id=area)),
                         b_survival=mode, b_sugoroku=0, sugoroku_id=0,
                         puzzle_mission_clear_num=0, medal_boost_rate=1.0)

    def first_clear(self):
        self.assertEqual(self.login(), service.TITLE_FIRST_PLAY)
        first = self.identity.copy()
        self.assertEqual(self.post("savedata_check")["result"], 0)
        self.post("savedata_create", character_id=0, inviteCode="")
        self.post("init_savedata")
        lesson = self.post("new_tutorial", cam_mode=False)
        for wave in lesson["battleSeq"]["battle_sequence"]:
            for slot in wave["slot_array"]:
                self.assertEqual((slot["param"]["em_money"], slot["param"]["em_exp"]), (0, 0))
        self.post("set_adv_part_play_flag", adv_part_id=1, event_type=1)
        self.assertEqual(self.clear(1, 2)["clr_num"], 1)
        self.post("set_adv_part_play_flag", adv_part_id=1, event_type=2)
        self.post("tutorial_clear")
        self.assertEqual(self.post("tutorial_progress")["progress"], 9)
        self.assertEqual(self.post("mypage")["user_status"]["chara_id"], 1)
        self.post("mypage_battle_start", cam_mode=False, area_id=2001)
        self.post("battleSeq", cam_mode=False, area_id=2001, help_user_id=0)
        drop, = self.clear(2001, 0)["chara_array"]
        stock = self.post("stock")["stock_array"]
        self.assertCountEqual([unit["char_id"] for unit in stock], [1, drop["char_id"]])
        return first, stock, drop

    def test_first_play_battle_and_returning_player(self):
        first, stock, _ = self.first_clear()
        self.assertEqual(self.sdk("Logout", self.sdk_session)["callback"], "LogoutComp")
        self.assertEqual(self.sdk("AuthorizeToken", self.sdk_session)["callback"], "AuthorizeTokenError")
        self.assertEqual(self.login(), service.TITLE_OPEN_HOME)
        self.assertEqual(self.identity["user_id"], first["user_id"])
        self.assertNotEqual(self.identity["session_id"], first["session_id"])
        self.assertEqual(self.post("savedata_check")["result"], 1)
        self.assertEqual(self.post("stock")["stock_array"], stock)
        self.assertEqual(self.post("gacha_param2")["black"]["num"], 1)

    def lead(self, unit):
        self.post("equip", equip_tbl_id=0, tbl_id0_id0=unit["char_id"], tbl_id0_sn0=unit["serial_no"])
        leader = self.post("battle_compo", help=0, discovery=0, big_boss=False)["equip_array"][0]
        for field in ("char_id", "serial_no", "lv"):
            self.assertEqual(leader[field], unit[field])

    def test_recruit_train_capture_and_continue_next_chapter(self):
        clock = self.enterContext(patch("game.server_clock.unix_seconds", return_value=server_clock.unix_seconds()))
        _, _, drop = self.first_clear()
        panel = self.post("gacha_param2")
        self.assertTrue(panel["friend"]["lunch"])
        self.assertEqual(panel["black"]["num"], 1)
        black, = self.post("campaign_gacha", gacha_id=24)["chara_array"]
        friend, = self.post("friend_gacha", gacha_id=1, use_item=0, app_time=-1, num=1)["chara_array"]
        panel = self.post("gacha_param2")
        self.assertFalse(panel["friend"]["lunch"])
        self.assertEqual(panel["black"]["num"], 0)
        self.assertIn(black["char_id"], (4, 8, 12, 16, 20))
        self.assertIn(friend["char_id"], (1, 5, 9, 13, 17))
        recipe = dict(char_id=friend["char_id"], serial_no=friend["serial_no"],
                      material=[dict(char_id=drop["char_id"], serial_no=drop["serial_no"])])
        trained = self.post("synth", synth_json=json.dumps(recipe))["new_param"]
        self.assertGreater(trained["exp"], friend["exp"])
        self.lead(trained)
        # Advance only the clock. The real recovery and area prerequisites are in force.
        for area in range(2002, 2028):
            clock.return_value += 86400
            args = dict(area_id=area, cam_mode=False)
            self.post("mypage_battle_start", **args)
            sequence = self.post("battleSeq", **args, help_user_id=-1)
            self.assertEqual(self.clear(area, 0)["clr_num"], 1)
            if area == 2026:
                info = sequence["boss_get_info"]
                self.assertTrue(info["boss_gacha_free"])
                boss = dict(area_id=area, chara_id=info["boss_param"]["em_id"])
                self.assertEqual(self.post("boss_get_gacha_param", **boss)["cost"], 0)
                recruit = self.post("boss_gacha", **boss, chara_lv=info["lv"])["get_chara"]
                self.assertIn(recruit["char_id"], (142, 149, 156, 163))
                self.lead(recruit)
        self.assertEqual(self.login(), service.TITLE_OPEN_HOME)
        units = {(u["char_id"], u["serial_no"]): u for u in self.post("stock")["stock_array"]}
        for unit in (black, trained, recruit):
            self.assertEqual(units[unit["char_id"], unit["serial_no"]]["lv"], unit["lv"])
        self.assertEqual(self.post("mypage")["user_status"]["chara_id"], recruit["char_id"])
