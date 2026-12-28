"""Exercise SDK and v63000 together through the production HTTP handler."""
import base64
from http.client import HTTPConnection
import json
import tempfile
import threading
import unittest
from urllib.parse import urlencode

from game import account_server, character_definitions, launcher, mobage_sdk, service, tutorial_catalog, wire_protocol
from game.resource_catalog import ResourceCatalog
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
            character_catalog=characters, character_inventory_enabled=True,
            tutorial_definitions=tutorial_catalog.load(db, characters))
        self.addCleanup(server.server_close)
        self.address = server.server_address
        server.game_endpoint = endpoint(self.address[1])
        server.trusted_proxies = ("127.0.0.1",)
        server.resource_catalog = ResourceCatalog()
        if server.new_draw_pools:
            server.initialize_guide_pools()
        server.RequestHandlerClass = launcher.ServerHandler
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def request(self, path, body=None, content_type="application/x-www-form-urlencoded"):
        conn = HTTPConnection(*self.address, timeout=10)
        try:
            conn.request("GET" if body is None else "POST", path, body,
                         {"Content-Type": content_type, "X-Real-IP": "127.0.0.1", "X-Forwarded-Proto": "http"})
            response = conn.getresponse()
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

    def login(self):
        self.assertEqual(self.game(service.VERSION_PATH)["app_version"], 63000)
        profile = self.sdk("CheckLoginStatus")
        self.assertEqual(profile["callback"], "addLoginListenerComp")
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
        self.assertFalse(self.post("user_account_delete_check")["isAccountDelete"])
        return self.post("title_param", vc="63000")["br"]

    def clear(self, area, mode):
        self.post("useStamina", cam_mode=False, area_id=area, use_stamina=-1)
        return self.post("battle_clr", btlclr_json=json.dumps(dict(area_id=area)),
                         b_survival=mode, b_sugoroku=0, sugoroku_id=0,
                         puzzle_mission_clear_num=0, medal_boost_rate=1.0)

    def test_first_play_battle_and_returning_player(self):
        self.assertEqual(self.login(), service.TITLE_FIRST_PLAY)
        first = self.identity.copy()
        self.assertEqual(self.post("savedata_check")["result"], 0)
        self.post("savedata_create", character_id=0, inviteCode="")
        self.post("init_savedata")
        self.post("new_tutorial", cam_mode=False)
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
        self.assertEqual(self.sdk("Logout", self.sdk_session)["callback"], "LogoutComp")
        self.assertEqual(self.sdk("AuthorizeToken", self.sdk_session)["callback"], "AuthorizeTokenError")
        self.assertEqual(self.login(), service.TITLE_OPEN_HOME)
        self.assertEqual(self.identity["user_id"], first["user_id"])
        self.assertNotEqual(self.identity["session_id"], first["session_id"])
        self.assertEqual(self.post("savedata_check")["result"], 1)
        self.assertEqual(self.post("stock")["stock_array"], stock)
        self.assertEqual(self.post("gacha_param2")["black"]["num"], 1)
