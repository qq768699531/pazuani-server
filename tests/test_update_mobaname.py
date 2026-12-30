import base64
import io
import json
import tempfile
import unittest
from database.core import StorageConflict, StorageError
from tests.mysql_instance import test_db
from .isolated_server import endpoint
from email.message import Message
from urllib.parse import urlencode
from unittest import mock

from game import server_clock
from game import account_deletion
from client import sessions
from game import home_state
from client import mobage_account
from client import mobage_sdk
from web import account_handler
from web import account_server
from game import character_inventory
import database
import database.commander
import database.definitions as definition_database
import database.player
from game import numeric_rules
from client import service
from game import character_definitions
from game import tutorial_catalog
from client import wire_protocol


class UpdateMobanameTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.paths = test_db(self.temporary.name)
        self.cipher, self.signature = b"test-cipher", b"test-signature"
        self.config = (self.cipher, self.signature, 63000)
        self.characters = character_definitions.load(self.paths)
        self.tutorials = tutorial_catalog.load(self.paths, self.characters)
        self.set_initial_name("Synced Player")
        self.server = self.make_server()

    def set_initial_name(self, name):
        settings = dict(numeric_rules.load_home_menu(self.paths)["initial_settings"])
        definition_database.save_rules(self.paths, "home_menu_rules", {
            "initial_display_name": name,
            "initial_settings": settings,
        })

    def make_server(self):
        with (mock.patch.object(account_server, "signed_protocol_address", return_value=True),
              mock.patch.object(account_server.ThreadingHTTPServer, "__init__", return_value=None)):
            server = account_server.AccountServer(
                ("127.0.0.1", 53164), self.paths,
                original_config=self.config, signed_protocol_enabled=True,
                character_catalog=self.characters,
                tutorial_definitions=self.tutorials,
                character_inventory_enabled=True,
            )
        server.server_address = ("127.0.0.1", 53164)
        server.game_endpoint = endpoint(53164)
        server.RequestHandlerClass = account_handler.AccountHandler
        return server

    def signed_request(self, server, path, payload, *, invalid_signature=False, origin=None):
        handler = object.__new__(account_handler.AccountHandler)
        handler.server = server
        handler.path = path
        handler.client_address = ("127.0.0.1", 50001)
        plaintext = json.dumps(payload, separators=(",", ":"))
        encrypted = base64.b64encode(
            wire_protocol.transform(plaintext.encode("utf-8"), self.cipher)).decode("ascii")
        signature = "invalid" if invalid_signature else wire_protocol.sign(plaintext, self.signature)
        body = urlencode({"data": encrypted, "signature": signature}).encode("ascii")
        handler.command = "POST"
        handler.requestline = f"POST {path} HTTP/1.1"
        handler.headers = Message()
        handler.headers["Host"] = "127.0.0.1:53164"
        handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
        handler.headers["Content-Length"] = str(len(body))
        if origin is not None:
            handler.headers["Origin"] = origin
        handler.rfile = io.BytesIO(body)
        handler.wfile = io.BytesIO()
        handler.send_response = mock.Mock()
        handler.send_header = mock.Mock()
        handler.end_headers = mock.Mock()
        handler.do_POST()
        return handler

    def success_body(self, handler):
        handler.send_response.assert_called_once_with(200)
        raw = handler.wfile.getvalue()
        decoded = wire_protocol.transform(base64.b64decode(raw), self.cipher).decode("utf-8")
        signature, header, body = decoded.split("\n", 2)
        self.assertEqual(signature, wire_protocol.sign(header + "\n" + body, self.signature))
        self.assertEqual(json.loads(header)["statusCode"], 200)
        self.assertEqual(json.loads(header)["id"], 0)
        return body

    def error_body(self, handler, status):
        handler.send_response.assert_called_once_with(status)
        return json.loads(handler.wfile.getvalue())

    def update_payload(self, user_id):
        return {"user_id": user_id, "session_id": "session", "device_id": "device"}

    def test_client_settings_and_stock_survive_new_session(self):
        payload = self.update_payload("100000042")

        def post(path, **fields):
            request = self.signed_request(self.server, path, {**payload, **fields})
            body = self.success_body(request)
            return json.loads(body) if body else None

        def login():
            profile = mobage_account.login(self.paths, "sdk", "Player", "100000042")
            auth = mobage_sdk.dispatch(self.paths, dict(action="AuthorizeToken", device_id="sdk",
                                                         session_id=profile["session_id"]))
            payload.update(post(service.TOKEN_CREDENTIAL_PATH, verifier=auth["message"]))
            return profile["session_id"]

        session = login()
        post(service.UPDATE_DISPLAY_NAME_PATH)
        post(service.SAVE_CREATE_PATH, character_id=0, inviteCode="")
        post(service.SAVE_INITIALIZE_PATH)
        initial = post(service.MY_PAGE_PATH)
        self.assertEqual((initial["user_status"]["lv"], initial["user_status"]["stamina"],
                          initial["lv_status"]["pl_maxconsumption"]), (1, 20, 20))
        balance = post(service.MONEY_PATH)
        post(service.OPTION_SET_PATH, awake_picture=1)
        post(service.REMOTE_SET_PATH, rem_gacha=1, rem_gacha_10=1, rem_gacha_boss=1,
             rem_battle=1, rem_friend=1, rem_help=1, rem_evo=1)
        post(service.TUTORIAL_TOPICS_UPDATE_PATH, saw_tutorial_topics=9)
        unit = post(service.CHARACTER_STOCK_PATH)["stock_array"][0]
        row = dict(chara_id=unit["char_id"], serial_no=unit["serial_no"], uid=unit["uid"])
        post("/~app03/v63000/request_update_favorites_user_stock.php",
             chara_list=json.dumps([dict(row, favorites=1)]), isStorageRoom=False)
        post("/~app03/v63000/request_update_newflag_user_stock.php",
             chara_list=json.dumps([row]), isStorageRoom=False)

        mobage_account.logout(self.paths, "sdk", session)
        self.server = self.make_server()
        self.assertNotEqual(login(), session)
        self.assertEqual(post(service.OPTION_GET_PATH, get_user_id=-1)["awake_picture"], 1)
        remote = post(service.REMOTE_GET_PATH, get_user_id=-1)
        self.assertEqual((remote["rem_gacha"], remote["rem_friend"], remote["rem_help"]), (1, 1, 1))
        self.assertEqual(post(service.MONEY_PATH), balance)
        restored = post(service.MY_PAGE_PATH)
        self.assertEqual(restored["saw_tutorial_topics"], 9)
        self.assertEqual((restored["user_status"]["stamina"],
                          restored["lv_status"]["pl_maxconsumption"]), (20, 20))
        saved = post(service.CHARACTER_STOCK_PATH)["stock_array"][0]
        self.assertEqual((saved["char_id"], saved["serial_no"], saved["favorites"], saved["new_flag"]),
                         (unit["char_id"], unit["serial_no"], 1, False))

    def test_published_startup_to_tutorial_battle(self):
        self.server.initialize_guide_pools()
        payload = self.update_payload("100000042")
        def post(path, **fields):
            return self.success_body(self.signed_request(self.server, path, {**payload, **fields}))
        self.assertEqual(json.loads(post(service.TUTORIAL_PROGRESS_PATH))["progress"], 0)
        self.assertEqual(post(service.UPDATE_DISPLAY_NAME_PATH), "")
        self.assertEqual(json.loads(post(service.ACCOUNT_DELETE_CHECK_PATH)), {"isAccountDelete": False})
        self.assertEqual(json.loads(post(service.TITLE_PARAM_PATH, vc="63000"))["br"], service.TITLE_FIRST_PLAY)
        self.assertFalse(database.player.save_exists(self.paths, "100000042"))
        self.assertEqual(json.loads(post(service.SAVE_CHECK_PATH)), {"result": 0})
        for _ in range(2):
            self.assertEqual(json.loads(post(service.SAVE_CREATE_PATH, character_id=0, inviteCode="")), {})
        self.assertEqual(json.loads(post(service.SAVE_CHECK_PATH)), {"result": 1})
        self.assertEqual(database.player.starter_selection(self.paths, "100000042"), 0)
        stock = character_inventory.stock(self.paths, "100000042", self.characters)
        self.assertEqual([row["char_id"] for row in stock], [self.tutorials[0]["character_id"]])
        progress = post(service.TUTORIAL_PROGRESS_PATH)
        for _ in range(2):
            self.assertEqual(post(service.SAVE_INITIALIZE_PATH), "")
        self.assertEqual(post(service.TUTORIAL_PROGRESS_PATH), progress)
        self.assertEqual(character_inventory.stock(self.paths, "100000042", self.characters), stock)
        battle = json.loads(post(service.TUTORIAL_BATTLE_PATH, cam_mode=False))
        self.assertEqual((battle["chara_id"], battle["friendChara"]["char_id"]), (0, stock[0]["char_id"]))
        def action(name, **fields):
            data = post(f"/~app03/v63000/request_{name}.php", **fields)
            return json.loads(data) if data else None

        self.assertTrue(action("tutorial_progress")["new_tutorial"])
        self.assertEqual(action("mypage")["user_status"]["chara_id"], battle["chara_id"])
        self.assertEqual(action("battle_compo", help=0, discovery=0, big_boss=False)
                         ["equip_array"][0]["char_id"], 1)
        for kind in (1, 2):
            action("adv_part_data", adv_part_id=1, area_id=-1)
            action("adv_part_present_item_list", adv_part_id=1, event_type=kind)
            action("set_adv_part_play_flag", adv_part_id=1, event_type=kind)
            if kind == 1:
                result = action("battle_clr", btlclr_json='{"area_id":1}', b_survival=2,
                                b_sugoroku=0, sugoroku_id=0, puzzle_mission_clear_num=0,
                                medal_boost_rate=1.0)
                self.assertEqual(result["clr_num"], 1)
        self.server = self.make_server()
        self.assertEqual(action("tutorial_progress")["progress"], 8)
        action("tutorial_clear")
        self.assertEqual(action("mypage")["user_status"]["chara_id"], stock[0]["char_id"])
        self.assertEqual(action("title_param", vc="63000")["br"], service.TITLE_OPEN_HOME)
        self.assertEqual(action("item_param", itm_id=22)["item_param"]["icon_id"], 65)
        self.assertEqual(action("gacha_param2")["black"]["num"], 1)
        recruit, = action("campaign_gacha", gacha_id=24)["chara_array"]
        self.assertIn(recruit["char_id"], (4, 8, 12, 16, 20))
        self.server = self.make_server()
        action("tutorial_clear")
        self.assertEqual(action("gacha_param2")["black"]["num"], 0)
        self.assertEqual(sorted(u["char_id"] for u in action("stock")["stock_array"]), [1, recruit["char_id"]])
        stages = action("mypage_stage", cam_mode=True, adv_event_mode=True)
        self.assertEqual([stage["stage_id"] for stage in stages["stage_array"]], [101])

        # This player has used only the signed requests since account creation.
        # Do not grant stamina, unlock areas, edit pools or insert a capture.
        # Reach Takeda Shingen on the published route. Allow natural recovery
        # between battles without editing player state or injecting rewards.
        start = server_clock.unix_seconds()
        clock = self.enterContext(mock.patch("game.server_clock.unix_seconds", return_value=start))
        for area in range(2001, 2027):
            clock.return_value += 86400
            stage = action("mypage_stage", cam_mode=False, adv_event_mode=False)["stage_array"][-1]
            args = dict(area_id=area, cam_mode=False)
            areas = action("mypage_area", stage_id=stage["stage_id"], cam_mode=False)["area_array"]
            self.assertEqual(areas[-1]["area_id"], area)
            action("mypage_battle_start", **args)
            seq = action("battleSeq", **args, help_user_id=-1)
            action("useStamina", **args, use_stamina=-1)
            self.server = self.make_server()
            self.assertTrue(action("battle_return_check", return_key=seq["return_key"])["battle"])
            result = action("battle_clr", btlclr_json=json.dumps(args))
            self.assertEqual(result["clr_num"], 1)
            if area == 2001:
                unit, = result["chara_array"]
                material = dict(char_id=unit["char_id"], serial_no=unit["serial_no"])
                recipe = dict(char_id=1, serial_no=0, material=[material])
                self.assertGreater(action("synth", synth_json=json.dumps(recipe))["new_param"]["exp"], 0)
        self.assertTrue(seq["boss_get_info"]["boss_gacha_free"])
        boss = dict(area_id=2026, chara_id=142, chara_lv=27)
        self.assertEqual(action("boss_get_gacha_param", **boss)["cost"], 0)
        reward = action("boss_gacha", **boss)["get_chara"]
        self.assertIn(reward["char_id"], (142, 149, 156, 163))
        self.server = self.make_server()
        ids = {(c["char_id"], c["serial_no"]) for c in action("stock")["stock_array"]}
        self.assertIn((reward["char_id"], reward["serial_no"]), ids)
        self.assertIn(202, {s["stage_id"] for s in
                           action("mypage_stage", cam_mode=False, adv_event_mode=False)["stage_array"]})

        denied_path = "/~app03/v63000/request_debug_cache_delete.php"
        with self.assertLogs(level="WARNING") as logs:
            denied = self.signed_request(self.server, denied_path, payload)
        denied.send_response.assert_called_once_with(200)
        self.assertIn(denied_path + " response_id=400 reason=feature_disabled", logs.output[0])
        self.assertNotIn("session", logs.output[0])

    def test_equip_data_requires_inventory_and_definitions(self):
        payload = self.update_payload("100000042")
        self.success_body(self.signed_request(self.server, service.SAVE_CREATE_PATH, {
            **payload, "character_id": 0, "inviteCode": "",
        }))
        for enabled, catalog in ((False, self.characters), (True, None)):
            self.server.character_inventory_enabled = enabled
            self.server.character_catalog = catalog
            handler = self.signed_request(self.server, service.EQUIP_DATA_PATH, payload)
            self.error_body(handler, 503)

    def test_published_save_initialization_rejects_invalid_request_and_unready_save(self):
        def reject(payload, status, **options):
            handler = self.signed_request(self.server, service.SAVE_INITIALIZE_PATH, payload, **options)
            self.error_body(handler, status)

        payload = self.update_payload("100000042")
        for key in payload:
            reject({k: v for k, v in payload.items() if k != key}, 400)
        reject(payload, 400, invalid_signature=True)
        reject(payload, 409)
        self.assertFalse(database.player.save_exists(self.paths, "100000042"))
        database.player.create_save(self.paths, "100000042", 1)
        reject(payload, 409)
        self.assertFalse(character_inventory.starter_inventory_initialized(self.paths, "100000042"))
        self.assertTrue(database.player.mark_tutorial_complete(self.paths, "100000042"))
        reject(payload, 409)
        self.assertTrue(database.player.is_tutorial_complete(self.paths, "100000042"))

    def test_published_existing_player_and_expiry_sweep(self):
        user = "100000042"
        database.player.create_save(self.paths, user, 1)
        settings = numeric_rules.load_home_menu(self.paths)["initial_settings"]
        home_state.save_settings(self.paths, user, "Player", settings)
        self.assertTrue(database.player.mark_tutorial_complete(self.paths, user))
        profile = mobage_account.login(self.paths, "phone", "Player", user)
        payload = self.update_payload(user)
        def post(path, **fields):
            return self.signed_request(self.server, path, {**payload, **fields})
        self.assertEqual(self.success_body(post(service.UPDATE_DISPLAY_NAME_PATH)), "")
        title = json.loads(self.success_body(post(service.TITLE_PARAM_PATH, vc="63000")))
        self.assertEqual(title["br"], service.TITLE_OPEN_HOME)
        token = post(service.TOKEN_CREDENTIAL_PATH, verifier=sessions.verifier(profile["session_id"]))
        payload.update(json.loads(self.success_body(token)))
        self.assertEqual(self.success_body(post(service.ACCOUNT_DELETE_PATH, is_delete_cancel=False)), "")
        mobage_account.logout(self.paths, "phone", profile["session_id"])
        with self.assertLogs(level="WARNING"):
            stale = post(service.ACCOUNT_DELETE_PATH, is_delete_cancel=True)
        raw = wire_protocol.transform(base64.b64decode(stale.wfile.getvalue()), self.cipher)
        self.assertEqual(json.loads(raw.splitlines()[1])["id"], 400)
        with database.core.connect(self.paths) as db:
            due = account_deletion.deadline(db, user)
        stop = mock.Mock()
        stop.is_set.side_effect = [False, False, True]
        with mock.patch.object(account_deletion, "now_ms", return_value=due):
            account_deletion.sweep(self.paths, stop)
        self.assertFalse(database.player.save_exists(self.paths, user))
        self.assertFalse(account_deletion.pending(self.paths, user))

    def test_published_delete_and_withdraw(self):
        user = "100000042"
        database.player.create_save(self.paths, user, 1)
        database.player.create_save(self.paths, "100000043", 2)
        profile = mobage_account.login(self.paths, "sdk", "Player", user)
        auth = mobage_sdk.dispatch(self.paths, dict(action="AuthorizeToken", device_id="sdk",
                                                     session_id=profile["session_id"]))
        payload = self.update_payload(user)
        token = self.signed_request(self.server, service.TOKEN_CREDENTIAL_PATH,
                                    dict(payload, verifier=auth["message"]))
        payload.update(json.loads(self.success_body(token)))

        def change(cancel, **fields):
            return self.signed_request(self.server, service.ACCOUNT_DELETE_PATH,
                                       {**payload, "is_delete_cancel": cancel, **fields})

        def check():
            response = self.signed_request(self.server, service.ACCOUNT_DELETE_CHECK_PATH, payload)
            return json.loads(self.success_body(response))["isAccountDelete"]

        with self.assertLogs(level="WARNING"):
            self.error_body(change(0), 400)
            for bad in (dict(user_id="100000043"), dict(device_id="other"), dict(session_id=service.TEST_SESSION_ID)):
                denied = change(False, **bad)
                raw = wire_protocol.transform(base64.b64decode(denied.wfile.getvalue()), self.cipher)
                self.assertEqual(json.loads(raw.splitlines()[1])["id"], 400)
        self.assertFalse(check())
        with mock.patch.object(account_deletion, "now_ms", return_value=1000) as clock:
            self.assertEqual(self.success_body(change(False)), "")
            self.server = self.make_server()
            self.assertTrue(check())
            account_deletion.withdraw(self.paths, user, clock.return_value + account_deletion.COOLING_MS)
            self.assertFalse(check())
            self.assertEqual(self.success_body(change(False)), "")
            self.assertEqual(self.success_body(change(True)), "")
            self.assertFalse(check())
            self.assertEqual(self.success_body(change(False)), "")
            clock.return_value += 604800000 - 1
            self.assertEqual(self.success_body(change(False)), "")
            account_deletion.expire(self.paths, user)
            self.assertTrue(check())
            clock.return_value += 1
            with self.assertRaises(ValueError):
                account_deletion.withdraw(self.paths, user, clock.return_value)
            with database.core.connect(self.paths) as db:
                db.execute("CREATE TRIGGER fail_delete BEFORE DELETE ON account_display_names "
                           "FOR EACH ROW SIGNAL SQLSTATE '23000' SET MYSQL_ERRNO=1062, MESSAGE_TEXT='stop'")
            with self.assertRaises(StorageConflict):
                account_deletion.expire(self.paths, user)
            self.assertTrue(database.player.save_exists(self.paths, user))
            self.assertTrue(check())
            with database.core.connect(self.paths) as db:
                db.execute("DROP TRIGGER fail_delete")
            new = mobage_sdk.dispatch(self.paths, dict(action="CheckLoginStatus", device_id="sdk"))
            self.assertNotEqual(new["user_id"], user)
            self.assertFalse(database.player.save_exists(self.paths, user))
            self.assertTrue(database.player.save_exists(self.paths, "100000043"))
            self.assertIsNone(self.display_name(user))
            self.assertFalse(check())
            with self.assertRaises(LookupError):
                mobage_account.profile(self.paths, "sdk", profile["session_id"])

    def display_name(self, user_id):
        with database.commander.commander_transaction(self.paths) as transaction:
            return transaction.account_display_name(user_id)

    def test_published_update_persists_without_save_and_initializes_created_save(self):
        payload = self.update_payload("new-player")
        updated = self.signed_request(self.server, service.UPDATE_DISPLAY_NAME_PATH, payload)
        self.assertEqual(self.success_body(updated), "")
        self.assertFalse(database.player.save_exists(self.paths, "new-player"))
        self.assertEqual(self.display_name("new-player"), "Synced Player")

        reloaded = self.make_server()
        self.assertEqual(self.success_body(self.signed_request(
            reloaded, service.UPDATE_DISPLAY_NAME_PATH, payload)), "")
        self.assertEqual(self.display_name("new-player"), "Synced Player")
        self.assertFalse(database.player.save_exists(self.paths, "new-player"))

        created = self.signed_request(reloaded, service.SAVE_CREATE_PATH, {
            **payload, "character_id": 0, "inviteCode": "",
        })
        self.assertEqual(json.loads(self.success_body(created)), {})
        self.assertTrue(database.player.save_exists(self.paths, "new-player"))
        with database.commander.commander_transaction(self.paths) as transaction:
            self.assertEqual(transaction.home_settings("new-player")[0], "Synced Player")

        home = self.signed_request(reloaded, service.HOME_PARAM_PATH, {**payload, "vc": "63000"})
        self.assertEqual(json.loads(self.success_body(home))["name"], "Synced Player")

        with database.commander.commander_transaction(self.paths) as transaction:
            old = transaction.home_settings("new-player")
            transaction.update_home_settings("new-player", None, old[1], old[2], old[3])
        self.assertEqual(self.success_body(self.signed_request(
            reloaded, service.UPDATE_DISPLAY_NAME_PATH, payload)), "")
        with database.commander.commander_transaction(self.paths) as transaction:
            self.assertEqual(transaction.home_settings("new-player")[0], "Synced Player")
            old = transaction.home_settings("new-player")
            transaction.update_home_settings("new-player", "Custom name", old[1], old[2], old[3])
        self.assertEqual(self.success_body(self.signed_request(
            reloaded, service.UPDATE_DISPLAY_NAME_PATH, payload)), "")
        with database.commander.commander_transaction(self.paths) as transaction:
            self.assertEqual(transaction.home_settings("new-player")[0], "Custom name")

    @mock.patch("client.signed_dispatch.OPEN_PATHS", service.IMPLEMENTED_POST_PATHS)
    def test_isolated_account_display_names_are_isolated_per_user_across_reload(self):
        self.set_initial_name("Name A")
        self.assertEqual(self.success_body(self.signed_request(
            self.server, service.UPDATE_DISPLAY_NAME_PATH, self.update_payload("user-a"))), "")
        self.set_initial_name("Name B")
        self.assertEqual(self.success_body(self.signed_request(
            self.server, service.UPDATE_DISPLAY_NAME_PATH, self.update_payload("user-b"))), "")
        self.assertEqual((self.display_name("user-a"), self.display_name("user-b")),
                         ("Name A", "Name B"))
        for user_id in ("user-a", "user-b"):
            created = self.signed_request(self.server, service.SAVE_CREATE_PATH, {
                **self.update_payload(user_id), "character_id": 0, "inviteCode": "",
            })
            self.assertEqual(json.loads(self.success_body(created)), {})
        reloaded = self.make_server()
        for user_id, expected in (("user-a", "Name A"), ("user-b", "Name B")):
            with database.commander.commander_transaction(self.paths) as transaction:
                self.assertEqual(transaction.home_settings(user_id)[0], expected)
            home = self.signed_request(
                reloaded, service.HOME_PARAM_PATH, {**self.update_payload(user_id), "vc": "63000"})
            self.assertEqual(json.loads(self.success_body(home))["name"], expected)

    @mock.patch("client.signed_dispatch.OPEN_PATHS", service.IMPLEMENTED_POST_PATHS)
    def test_isolated_invalid_input_signature_and_storage_failure_do_not_write(self):
        cases = (
            (service.UPDATE_DISPLAY_NAME_PATH, {"user_id": "missing-session", "device_id": "device"}, True, None),
            (service.UPDATE_DISPLAY_NAME_PATH,
             {"user_id": "", "session_id": "session", "device_id": "device"}, True, None),
            (service.UPDATE_DISPLAY_NAME_PATH,
             {"user_id": "bad-device", "session_id": "session", "device_id": None}, True, None),
            (service.UPDATE_DISPLAY_NAME_PATH,
             {"user_id": "x" * 257, "session_id": "session", "device_id": "device"}, True, None),
            (service.UPDATE_DISPLAY_NAME_PATH, self.update_payload("unsigned"), False, None),
            (service.UPDATE_DISPLAY_NAME_PATH, self.update_payload("cross-origin"), True,
             "https://example.invalid"),
        )
        for path, payload, valid_signature, origin in cases:
            with self.subTest(payload=payload, valid_signature=valid_signature, origin=origin):
                with self.assertLogs(level="WARNING"):
                    handler = self.signed_request(
                        self.server, path, payload,
                        invalid_signature=not valid_signature, origin=origin)
                expected = 403 if origin else 400
                self.assertEqual(self.error_body(handler, expected), {
                    "error": "access denied" if origin else "invalid request",
                })
        for user_id in ("missing-session", "", "bad-device", "x" * 257, "unsigned", "cross-origin"):
            self.assertIsNone(self.display_name(user_id))

        with (mock.patch.object(database.commander.CommanderTransaction,
                                "initialize_account_display_name",
                                side_effect=StorageError("private sql")),
              self.assertLogs(level="WARNING") as logs):
            failed = self.signed_request(
                self.server, service.UPDATE_DISPLAY_NAME_PATH, self.update_payload("db-failed"))
        self.assertEqual(self.error_body(failed, 500), {"error": "service unavailable"})
        self.assertNotIn("private sql", logs.output[0])
        self.assertIsNone(self.display_name("db-failed"))


if __name__ == "__main__":
    unittest.main()
