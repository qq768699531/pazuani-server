import http.client
import json
import tempfile
import threading
import unittest
from tests.mysql_instance import test_db
from .isolated_server import endpoint
from http.server import ThreadingHTTPServer

from web import account_handler
from game import mobage_account
from client import mobage_billing
from client import mobage_extras
from client import mobage_sdk
from . import fixtures, home_fixtures
from database import core
from database.inventory import InventoryTransaction
from game import numeric_rules


class MobageSDKTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = test_db(temp.name)
        fixtures.create_saves(self.db, [("100000000", 41)])
        server = ThreadingHTTPServer(("127.0.0.1", 0), account_handler.AccountHandler)
        server.db = self.db
        server.signed_protocol_enabled = True
        self.server = server
        server.game_endpoint = endpoint(server.server_address[1])
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def post(self, action, status=200, headers=None, **kwargs):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        self.addCleanup(conn.close)
        conn.request("POST", mobage_sdk.PATH, json.dumps(dict(action=action, **kwargs)),
                     {"Content-Type": "application/json", **(headers or {})})
        response = conn.getresponse()
        self.assertEqual(response.status, status)
        return json.loads(response.read())

    def test_account_rename(self):
        user = "100000000"
        settings = numeric_rules.load_home_menu(self.db)["initial_settings"]
        home_fixtures.save_settings(self.db, user, "Old", settings)
        mobage_account.login(self.db, "phone", "Old", user)
        auth = dict(device_id="phone", session_id=self.post("CheckLoginStatus", device_id="phone")["session_id"])
        def profile():
            return json.loads(self.post("GetCurrentUser", **auth)["message"])
        self.assertEqual(profile()["nickname"], "Old")
        for extra in [dict(argument=" "), dict(argument="a\nb"), dict(argument="界"*86),
                      dict(argument="Other", user_id="100000001"),
                      dict(argument="Other", session_id="expired")]:
            self.post("UpdateNickname", status=400, **(auth | extra))
        self.assertEqual(profile()["nickname"], "Old")
        for _ in range(2):
            self.assertEqual(self.post("UpdateNickname", argument="小虎", **auth), {"nickname": "小虎"})
        self.assertEqual(profile()["displayName"], "小虎")
        self.assertEqual(self.post("CheckLoginStatus", device_id="phone")["nickname"], "小虎")
        self.post("UpdateNickname", status=400, argument="Old", **auth)
        with core.transaction(self.db, InventoryTransaction, write=False) as tx:
            self.assertEqual(tx.home_settings(user), ("小虎", settings))

    def test_rename_missing_home_rolls_back(self):
        login = mobage_account.login(self.db, "phone", "Old", "100000000")
        auth = dict(device_id="phone", session_id=login["session_id"])
        self.post("UpdateNickname", status=400, argument="New", **auth)
        self.assertEqual(mobage_account.profile(self.db, **auth)["nickname"], "Old")

    def test_user_page_keeps_requested_order_duplicates_and_save_status(self):
        user = mobage_account.login(self.db, "one", "One", "100000000")
        mobage_account.login(self.db, "two", "Two", "100000001")
        keys = ["100000001", "100000002", "100000000", "100000001"]
        response = self.post("GetUsers", device_id="one", session_id=user["session_id"],
                             argument=json.dumps(dict(userIds=keys, OptStart=1, OptCount=2)))
        page = json.loads(response["message"])
        self.assertEqual(page["totalResults"], 3)
        self.assertEqual([(row["nickname"], row["hasApp"]) for row in page["entry"]],
                         [("One", True), ("Two", False)])

    def test_login_profile_billing_and_logout(self):
        mobage_account.login(self.db, "phone", "Player", "100000000")
        self.assertEqual(self.post("CheckLoginStatus", device_id="other", user_id="100000000")["callback"],
                         "addLoginListenerError")
        login = self.post("CheckLoginStatus", device_id="phone")
        self.assertEqual((login["callback"], login["message"]), ("addLoginListenerComp", "100000000"))
        auth = dict(device_id="phone", session_id=login["session_id"])
        self.assertEqual(self.post("AuthorizeToken", **auth)["callback"], "AuthorizeTokenSuccess")
        profile = json.loads(self.post("GetCurrentUser", **auth)["message"])
        self.assertEqual(profile["id"], login["message"])
        self.assertEqual(profile["nickname"], login["nickname"])
        self.assertEqual(json.loads(self.post("GetFriends", **auth)["message"])["entry"], [])
        balance = self.post("getBalance", **auth)
        self.assertEqual((balance["callback"], balance["message"]), ("OnGetBalanceSuccess", "0"))
        from game import draw_settings as pool_forms
        from tests.test_character_definitions import catalog
        fixtures.open_pool(self.db, "boss", [73])
        config = pool_forms.gacha_config(self.db, "boss")
        pool_forms.update_gacha_config(self.db, dict(price=120), config["revision"], "boss")
        order = mobage_billing.create(self.db, "100000000", "create_bill_boss_gacha", dict(chara_id=73), catalog())
        result = self.post("ContinueTransaction", argument=order["id"], **auth)
        self.assertEqual(result["callback"], "TransactionWithDialogCompleteSuccess")
        self.assertEqual(json.loads(result["message"])["id"], order["id"])
        self.assertEqual(self.post("ContinueTransaction", argument="invalid", **auth)["callback"],
                         "TransactionWithDialogCompleteError")
        self.assertEqual(self.post("Logout", **auth)["callback"], "LogoutComp")
        self.assertEqual(self.post("getBalance", **auth)["callback"], "OnGetBalanceError")
        self.assertEqual(self.post("LoginDialog", device_id="phone")["message"], "100000000")

    def test_isolation_and_compatibility_callbacks(self):
        self.post("Initialize", headers={"Origin": "https://example.org"}, status=403)
        self.post("Initialize", headers={"Content-Type": "text/plain"}, status=400)
        self.post("Unknown", status=404)
        self.post([], status=400)
        for action in mobage_extras.ACTIONS:
            with self.subTest(action=action):
                result = mobage_sdk.dispatch(self.db, dict(action=action))
                self.assertIsInstance(result["callback"], str)
                self.assertIsInstance(result["message"], str)
        self.assertEqual(self.post("showBankUi")["callback"], "OnDialogComplete")
        self.server.signed_protocol_enabled = False
        self.post("CheckLoginStatus", device_id="other", status=404)
