from game.automatic_rewards import CHARACTER_ATTACHMENT
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from unittest import mock

from tests import player_fixtures
from game import character_inventory
from admin import campaigns
from game import wallet
from database.activities import Activities
from database.mail import MailTransaction
from database import core
from game import player
from game import item_definitions as admin_items
from .test_simulated_routes import SignedRequestCase


def reward(kind, amount, key=0, level=0):
    return dict(kind=kind, amount=amount, id=key, level=level)


def campaign(*rewards, days=0):
    return dict(id="", kind="return" if days else "all", title="", msg="", starts=86400,
                ends=864000, days=days, rewards=list(rewards))


class GiftTests(SignedRequestCase):
    def setUp(self):
        super().setUp()
        player_fixtures.mark_tutorial_complete(self.db, "1")
        with core.connect(self.db) as conn, conn:
            conn.execute("INSERT INTO item_master VALUES (707,3,'薬','説明',1,45)")
        self.server = SimpleNamespace(db=self.db, character_catalog=self.catalog)
        self.clock = self.enterContext(mock.patch("game.server_clock.unix_seconds", return_value=86400))
        self.material = dict(id=9, category=1, icon=8, price=4, anitama=0, name="石", description="素材")

    def save(self, *rows):
        return campaigns.gifts(self.server, dict(rows=list(rows), materials=[self.material],
                           expected=campaigns.gifts(self.server)["revision"]))

    def claim(self, user="1"):
        return self.post("request_gift_param_list", user)

    def login(self, day):
        self.clock.return_value = day * 86400
        return self.post("request_loginbonus_itemget", rmode=0)

    def test_two_players_can_receive_the_same_login_campaign_at_once(self):
        player_fixtures.mark_tutorial_complete(self.db, "2")
        self.save(campaign(reward("money", 8), reward("item", 1, 707)))
        users = ("1", "2")
        before = {user: wallet.balance(self.db, user)["money"] for user in users}
        ready = Barrier(2, timeout=10)

        def receive(user):
            ready.wait()
            return self.claim(user)["allGiftList"]

        with ThreadPoolExecutor(2) as pool:
            grants = list(pool.map(receive, users))
        for user, (coins, item) in zip(users, grants):
            self.assertEqual((coins["money"], item["use_item_numNow"]), (8, 1))
            self.assertFalse(self.claim(user)["allGiftList"])
            self.assertEqual(wallet.balance(self.db, user)["money"], before[user] + 8)
            self.assertEqual(player.items(self.db, user)[0][:3], (707, 1, 3))

    def test_empty_boundaries_tutorial_concurrency_and_edits(self):
        before = wallet.balance(self.db, "1")
        self.assertFalse(self.claim()["allGiftList"])
        self.assertEqual(wallet.balance(self.db, "1"), before)
        saved = self.save(campaign(reward("money", 8)), campaign(reward("anitama", 2)))
        self.clock.return_value = 86399
        self.assertFalse(self.claim()["allGiftList"])
        self.clock.return_value = 86400
        self.assertFalse(self.claim("2")["allGiftList"])
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: self.claim()["allGiftList"], range(4)))
        self.assertEqual(sorted(map(len, results)), [0, 0, 0, 2])
        self.assertEqual(wallet.balance(self.db, "1"), dict(money=before["money"]+8, anitama=before["anitama"]+2))
        saved["rows"][0]["rewards"][0]["amount"] = 19
        self.save(*saved["rows"])
        self.assertFalse(self.claim()["allGiftList"])
        player_fixtures.mark_tutorial_complete(self.db, "2")
        self.clock.return_value = 864000
        self.assertFalse(self.claim("2")["allGiftList"])

    def test_return_utc_no_calendar_delayed_claim_and_requalification(self):
        self.save(campaign(reward("item", 2, 707), days=3))
        self.login(1)
        self.assertFalse(self.claim()["comebackGiftList"])
        self.clock.return_value = 3*86400-1
        self.post("request_loginbonus_itemget", rmode=0)
        self.login(4)
        self.assertFalse(self.claim()["comebackGiftList"])
        self.login(7)
        self.login(7)
        self.login(8)
        entry, = self.claim()["comebackGiftList"]
        self.assertEqual(entry, dict(use_item_id=3, use_item_num=2, use_item_numNow=2,
                                     use_item_name="薬", use_item_icon=45))
        self.assertFalse(self.claim()["comebackGiftList"])
        self.assertEqual(player.items(self.db, "1")[0][:3], (707, 2, 3))
        saved = campaigns.gifts(self.server)["rows"]
        saved[0]["ends"] = 15*86400
        self.save(*saved)
        self.login(11)
        self.assertEqual(self.claim()["comebackGiftList"][0]["use_item_numNow"], 4)
        self.login(14)
        self.clock.return_value = 15*86400
        self.assertFalse(self.claim()["comebackGiftList"])

    def test_reopen_only_renews_expired_return_eligibility(self):
        rows = self.save(campaign(reward("money", 8)), campaign(reward("item", 2, 707), days=3))["rows"]
        all_id, old_id = (row["id"] for row in rows)
        self.login(1)
        self.assertTrue(self.claim()["allGiftList"])
        self.login(4)
        self.assertTrue(self.claim()["comebackGiftList"])
        self.login(7)
        rows[1]["ends"] = 11 * 86400
        rows = self.save(*rows)["rows"]
        self.assertEqual(rows[1]["id"], old_id)
        self.clock.return_value = 11 * 86400
        self.assertFalse(self.claim()["comebackGiftList"])
        for row in rows:
            row.update(starts=12 * 86400, ends=18 * 86400)
        renewed = self.save(*rows)["rows"]
        self.assertEqual(renewed[0]["id"], all_id)
        self.assertNotEqual(renewed[1]["id"], old_id)
        with core.transaction(self.db, Activities) as tx:
            for prefix in ("gift.earned.", "gift.claimed."):
                self.assertIsNone(tx.value("1", prefix + old_id, None))
        self.clock.return_value = 12 * 86400
        result = self.claim()
        self.assertFalse(result["comebackGiftList"])
        self.assertFalse(result["allGiftList"])
        self.login(12)
        self.assertEqual(self.claim()["comebackGiftList"][0]["use_item_numNow"], 4)
        self.assertFalse(self.claim()["comebackGiftList"])

    def test_combination_capacity_expansion_and_inventory(self):
        self.save(campaign(reward("money", 3), reward("character", 2, 73, 2),
                           reward("material", 99, 9), reward("material", 1, 9), reward("item", 3, 707)),
                  campaign(reward("friend", 2)))
        before = wallet.balance(self.db, "1")
        entry, = self.claim()["allGiftList"]
        self.assertEqual(entry["friendpoints"], 2)
        self.assertEqual(wallet.balance(self.db, "1"), before)
        self.assertEqual(character_inventory.count(self.db, "1"), 1)
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "evo_capacity", 1)
        rows = self.claim()["allGiftList"]
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[1]["em_icon"], self.catalog[73]["model_id"])
        self.assertEqual(rows[3]["evolveitem_numNow"], 100)
        self.assertEqual(rows[4]["use_item_numNow"], 3)
        units = character_inventory.stock(self.db, "1", self.catalog)
        self.assertEqual([r["lv"] for r in units if r["char_id"] == 73], [2, 2])
        self.assertFalse(self.claim()["allGiftList"])

    def test_material_conflict_rejected_before_publication_even_after_removal(self):
        self.save(campaign(reward("material", 1, 9)))
        self.claim()
        before = campaigns.gifts(self.server, dict(rows=[], materials=[],
                                                expected=campaigns.gifts(self.server)["revision"]))
        self.assertEqual(before["materials"], [])
        self.material["description"] = "新版说明"
        with self.assertRaisesRegex(ValueError, "9 .*description"):
            self.save(campaign(reward("material", 1, 9)))
        self.assertEqual(campaigns.gifts(self.server), before)
        self.material["description"] = "素材"
        self.save(campaign(reward("material", 1, 9)))
        self.assertEqual(self.claim()["allGiftList"][0]["evolveitem_numNow"], 2)

    def test_collection_edit_protects_pending_gifts(self):
        from game import definition_edits as admin
        from game import character_definitions
        self.catalog = self.server.character_catalog = character_definitions.load(self.db)
        rows = self.save(campaign(reward("money", 8)), campaign(reward("character", 1, 1, 1)))["rows"]
        change = dict(id=1, expected=admin.character_detail(self.db, 1)["revision"], collection_no=0)
        for day in (0, 1):
            self.clock.return_value = day * 86400
            with self.assertRaisesRegex(ValueError, rows[1]["id"]):
                admin.update_characters(self.db, [change])
        self.catalog = character_definitions.load(self.db)
        self.assertGreater(self.catalog[1]["collection_no"], 0)
        self.assertEqual(len(self.claim()["allGiftList"]), 2)
        self.assertFalse(self.claim()["allGiftList"])
        self.clock.return_value = rows[1]["ends"]
        updated, _ = admin.update_characters(self.db, [change])
        self.assertEqual(updated[1]["collection_no"], 0)

    def test_level_cut_checks_active_and_future_character_rewards(self):
        from game import definition_edits as admin
        from game import character_definitions
        self.catalog = self.server.character_catalog = character_definitions.load(self.db)
        detail = admin.character_detail(self.db, 1)
        maximum = int(detail["statistics"]["em_maxlv"])
        gift = campaign(reward("character", 1, 1, maximum))
        rows = self.save(campaign(reward("money", 8)), gift)["rows"]

        def reduce_level():
            return admin.update_character_statistics(
                self.db, 1, {"em_maxlv": str(maximum - 1)}, detail["statistics_revision"])

        for day in (0, 1):
            self.clock.return_value = day * 86400
            with self.assertRaisesRegex(ValueError, rows[1]["id"]):
                reduce_level()
        self.catalog = character_definitions.load(self.db)
        self.assertEqual(self.catalog[1]["param"]["em_maxlv"], maximum)
        self.assertEqual(len(self.claim()["allGiftList"]), 2)
        self.assertFalse(self.claim()["allGiftList"])
        self.clock.return_value = gift["ends"]
        self.catalog, _ = reduce_level()
        self.server.character_catalog = self.catalog
        rows[1]["ends"] += 86400
        with self.assertRaisesRegex(ValueError, "等级"):
            self.save(*rows)
        rows[1]["rewards"][0]["level"] -= 1
        self.save(*rows)

    def test_character_grants_share_rules_only_within_one_claim(self):
        from database import definitions
        from database.activities import Activities
        self.save(campaign(reward("character", 1, 73, 1), reward("character", 1, 89, 2)),
                  campaign(reward("character", 10, 73, 2)))
        with (mock.patch.object(definitions, "read_rules", wraps=definitions.read_rules) as reads,
              mock.patch.object(Activities, "inventory_serials", autospec=True,
                                side_effect=Activities.inventory_serials) as capacity):
            self.assertEqual([r["em_num"] for r in self.claim()["allGiftList"]], [1, 1, 10])
            self.assertEqual(capacity.call_count, 2)
            self.assertEqual([c.args[1] for c in reads.call_args_list],
                             ["character_initial_values", "character_progression_rules"])
            self.save(campaign(reward("character", 1, 73, 1)))
            self.claim()
            self.assertEqual(reads.call_count, 4)
        units = [r for r in character_inventory.stock(self.db, "1", self.catalog)
                 if r["char_id"] == 73]
        self.assertEqual([r["serial_no"] for r in units], list(range(12)))
        self.assertEqual([r["is_first"] for r in units], [True] + [False] * 11)
        self.assertEqual([r["lv"] for r in units], [1] + [2] * 10 + [1])
        self.assertEqual([r["exp"] for r in units], [0] + [101] * 10 + [0])

    def test_batch_failure_rolls_back_serials_and_discovery(self):
        from game import character_collection
        from database.activities import Activities
        before = character_collection.collection_state(self.db, "1")
        self.save(campaign(reward("character", 2, 73, 1)))
        original = Activities.add_character

        def fail_second(tx, user, key, serial, data):
            if serial == 1:
                raise ValueError("second grant failed")
            original(tx, user, key, serial, data)

        with mock.patch.object(Activities, "add_character", fail_second):
            self.post("request_gift_param_list", http=503)
        self.assertEqual(character_collection.collection_state(self.db, "1"), before)
        self.assertEqual(self.claim()["allGiftList"][0]["em_num"], 2)
        self.assertFalse(self.claim()["allGiftList"])

    def test_army_expansion(self):
        self.save(campaign(reward("character", 2, 73, 1)))
        with mock.patch("game.shop_limits.INITIAL_STORAGE", 2):
            self.assertFalse(self.claim()["allGiftList"])
            with core.transaction(self.db, Activities) as tx:
                tx.put("1", "capacity", 1)
            self.assertEqual(self.claim()["allGiftList"][0]["em_num"], 2)

    def test_mail_rollback_and_friend_cap(self):
        self.save(campaign(reward("friend", 20), reward("money", wallet.MAX_INT),
                           reward("anitama", wallet.MAX_INT)))
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "friend", 99995)
            wallet.change(tx, "1", money=1, anitama=1)
        with mock.patch.object(MailTransaction, "add_mail_reward", side_effect=OverflowError):
            self.post("request_gift_param_list", http=503)
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 0)
        entry, = self.claim()["allGiftList"]
        self.assertEqual((entry["friendpoints"], entry["friendpointsNow"]), (4, 99999))
        self.assertFalse(self.claim()["allGiftList"])
        self.assertEqual(self.post("request_mail_num")["notOpenNum"], 2)
        with core.transaction(self.db, MailTransaction, write=False) as tx:
            self.assertCountEqual([row[1:] for row in tx.unclaimed_rewards("1", None, CHARACTER_ATTACHMENT)],
                                  [(wallet.MAX_INT, 0, None, 0, None), (0, wallet.MAX_INT, None, 0, None)])

    def test_item_definitions_do_not_grant_or_replace_edits(self):
        for key, name, icon in [(0, "士気回復薬", 45), (3, "召集令状", 48), (4, "大召集令状", 49),
                                (24, "戦国絵巻", 147), (29, "大戦国絵巻", 189)]:
            params = self.post("request_item_param", itm_id=key)["item_param"]
            self.assertEqual((params["name"], params["icon_id"]), (name, icon))
            self.assertEqual((params["use_item_id"], params["ctgry_id"]), (key, key))
            self.assertTrue(params["txt"])
        self.assertEqual(self.post("request_user_item")["user_items"], [])
        record = next(r for r in admin_items.catalog(self.db)["items"] if r["item_id"] == 24)
        admin_items.save(self.db, 24, dict(record["values"], txt="編集済み"), record["revision"])
        self.assertEqual(self.post("request_item_param", itm_id=24)["item_param"]["txt"], "編集済み")
        self.save(campaign(reward("item", 1, 0)), campaign(reward("item", 1, 24), days=2))
        self.login(1)
        self.login(3)
        data = self.claim()
        self.assertEqual(data["allGiftList"][0]["use_item_id"], 0)
        self.assertEqual(data["comebackGiftList"][0]["use_item_name"], "戦国絵巻")
        self.assertEqual([r[0] for r in player.items(self.db, "1")], [0, 24])

    def test_item_type_fixed_before_grant_and_after_depletion(self):
        record = next(r for r in admin_items.catalog(self.db)["items"] if r["item_id"] == 707)
        for quantity in (None, 1, 0):
            if quantity is not None:
                player_fixtures.set_item_quantity(self.db, "1", 707, quantity)
            with self.assertRaisesRegex(ValueError, "使用类型固定"):
                admin_items.save(self.db, 707, dict(record["values"], use_item_id=4), record["revision"])
            self.save(campaign(reward("item", 1, 707)))
            self.assertEqual(self.claim()["allGiftList"][0]["use_item_id"], 3)
        admin_items.save(self.db, 707, dict(record["values"], name="編集"), record["revision"])
        self.save(campaign(reward("money", 8)), campaign(reward("item", 1, 707)))
        balance = wallet.balance(self.db, "1")
        self.assertEqual(len(self.claim()["allGiftList"]), 2)
        self.assertEqual(wallet.balance(self.db, "1")["money"], balance["money"] + 8)
        self.assertEqual(player.items(self.db, "1")[0][:4], (707, 2, 3, "編集"))

    def test_claim_and_type_edit_agree_on_committed_type(self):
        record = next(r for r in admin_items.catalog(self.db)["items"] if r["item_id"] == 707)
        self.save(campaign(reward("item", 1, 707)))
        with ThreadPoolExecutor(2) as pool:
            claim = pool.submit(self.claim)
            edit = pool.submit(admin_items.save, self.db, 707, dict(record["values"], use_item_id=4),
                               record["revision"])
            with self.assertRaisesRegex(ValueError, "使用类型固定"):
                edit.result()
            self.assertEqual(claim.result()["allGiftList"][0]["use_item_id"], 3)
        self.assertEqual(player.items(self.db, "1")[0][2], 3)

    def test_invalid_definitions(self):
        for row in [campaign(), campaign(reward("money", 1), days=1), campaign(reward("item", 1, 666)),
                    campaign(reward("character", 1, 73, 99999)), campaign(reward("money", True))]:
            with self.assertRaises(ValueError):
                self.save(row)
        self.assertFalse(campaigns.gifts(self.server)["rows"])
