import unittest
from types import SimpleNamespace
from unittest import mock

from game import play_actions
from game.network_response import NETWORK_RESPONSE_ID
from game.resource_catalog import ROOT_PATH

import database.activities
from game import evolution_inventory
from game import wallet
from . import test_simulated_routes


class ExchangeAnitamaTests(unittest.TestCase):
    setUp = test_simulated_routes.SimulationTests.setUp
    post = test_simulated_routes.SimulationTests.post

    def offers(self, page, user="1"):
        return self.post("request_exchange_anitama", user, exchange_type=page)["m_exchange_list"]

    def test_artwork_alone_does_not_enable_an_unidentified_character(self):
        unit = self.catalog[73]
        unit["model_id"] = unit["param"]["model_id"] = 7628
        unit["name"] = unit["param"]["em_name"] = "Character 73"
        self.assertEqual(self.offers(0), [])
        self.post("request_exchange_anitama_chara_status", em_id=73, expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_INVALID)
        self.post("request_exchange_anitama_execute", em_id=73, expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_INVALID)

    def test_picture_matches_model_and_missing_bundle_disables_exchange(self):
        unit = self.catalog[73]
        unit["model_id"] = unit["param"]["model_id"] = 7628
        with database.activities.transaction(self.db) as tx:
            tx.put("1", "exchange.165", 1)
        row, = self.offers(0)
        self.assertEqual((row["em_id"], row["em_item_id"], row["em_picture_name"],
                          row["item_exchange_num"]), (73, 73, "character_37", 0))
        resources = SimpleNamespace(configured=True, files={})
        def request(action, **payload):
            return play_actions.handle(self.db, "1", action, payload, self.catalog, resources=resources)
        self.assertEqual(request("exchange_anitama")["m_exchange_list"], [])
        with self.assertRaises(LookupError):
            request("exchange_anitama_execute", em_id=73)
        resources.files[f"{ROOT_PATH}/Android/UI/img_kakeracharacter/character_37.assetbundle"] = True
        self.assertEqual(request("exchange_anitama")["m_exchange_list"], [row])
        self.assertTrue(all(not entry["em_picture_name"] for page in (1, 2) for entry in self.offers(page)))

    @mock.patch.dict("game.shop_catalog._EXCHANGE_PICTURES", {28: "test_picture"})
    def test_fresh_tabs_and_repeated_exchange_are_independent(self):
        evolution_inventory.initialize(self.db)
        pages = [self.offers(page) for page in range(3)]
        keys = set()
        for page, rows in enumerate(pages):
            self.assertTrue(rows)
            for row in rows:
                self.assertNotIn(row["em_id"], keys)
                keys.add(row["em_id"])
                self.assertEqual(row["em_exchange_type"], page)
                self.assertEqual(row["item_exchange_num"], 0)
                self.assertEqual(row["em_item_limit"], -1)
                self.assertTrue(row["new_flag"])
        with database.activities.transaction(self.db) as tx:
            wallet.change(tx, "1", anitama=2 * sum(page[0]["em_price"] for page in pages))
        for page, rows in enumerate(pages):
            for count in (1, 2):
                self.post("request_exchange_anitama_execute", em_id=rows[0]["em_id"])
                updated = self.offers(page)
                self.assertEqual(updated[0]["item_exchange_num"], count)
                self.assertEqual(updated[0]["em_item_limit"], -1)
                self.assertFalse(updated[0]["new_flag"])
                self.assertEqual(updated[1:], rows[1:])
            self.assertEqual(self.offers(page, "2"), rows)
        material, = evolution_inventory.stock(self.db, "1")["item_array"]
        self.assertEqual((material["evo_item_id"], material["evo_item_num"]),
                         (pages[1][0]["em_item_id"], 2))
        with database.activities.transaction(self.db) as tx:
            self.assertEqual(tx.item_count("1", pages[2][0]["em_item_id"]), 2)

    def test_full_material_stack_rejects_exchange_without_debit_or_purchase(self):
        from database import gift_store
        from game import gifts, shop_limits

        evolution_inventory.initialize(self.db)
        offer = self.offers(1)[0]
        with database.activities.transaction(self.db) as tx:
            wallet.change(tx, "1", anitama=offer["em_price"])
            materials = gifts.material_map(gift_store.materials(tx.definition_connection()))
            reward = dict(kind="material", id=offer["em_item_id"], amount=shop_limits.INITIAL_EVO_ITEM_MAX)
            gifts.grant(tx, "1", reward, None, {}, materials, 123, None, None)
        before = wallet.balance(self.db, "1"), evolution_inventory.stock(self.db, "1")
        self.post("request_exchange_anitama_execute", em_id=offer["em_id"],
                  expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_FAILED)
        self.assertEqual((wallet.balance(self.db, "1"), evolution_inventory.stock(self.db, "1")), before)
        self.assertEqual(self.offers(1)[0], offer)

    def test_invalid_page_and_failed_exchange_leave_counters_untouched(self):
        self.post("request_exchange_anitama", exchange_type=3, http=400)
        self.post("request_exchange_anitama", exchange_type=True, http=400)
        with database.activities.transaction(self.db) as tx:
            wallet.change(tx, "1", anitama=-tx.wallet_balance("1")[1])
        before = self.offers(2)
        self.post("request_exchange_anitama_execute", em_id=before[0]["em_id"],
                  expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_NOANITAMA)
        self.assertEqual(wallet.balance(self.db, "1")["anitama"], 0)
        with database.activities.transaction(self.db) as tx:
            self.assertEqual(tx.item_count("1", before[0]["em_item_id"]), 0)
        self.post("request_exchange_anitama_execute", em_id=9999999, expected=NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_INVALID)
        self.assertEqual(self.offers(2), before)
