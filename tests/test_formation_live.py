"""Android 6.3.0 signed requests."""

from concurrent.futures import ThreadPoolExecutor
import threading

from tests import inventory_fixtures, player_fixtures, test_character_definitions
from database import core
from database.restaurant import RestaurantTransaction
import database.core
from game import character_definitions, character_inventory, tutorial_catalog
from tests.test_simulated_routes import SignedRequestCase


class FormationLiveTests(SignedRequestCase):
    def _register_together(self, requests, *, lock_save=False):
        from unittest.mock import patch
        from database.mysql_store import Session

        ready = threading.Barrier(2, timeout=10)
        from database.tables import FriendIds, PlayerSaves
        fetch, add = Session.fetch, Session.add

        def together(session, model, *args, **kwargs):
            if lock_save and model is PlayerSaves and session.write and kwargs.get("user_id") == "guest":
                ready.wait()
            return fetch(session, model, *args, **kwargs)

        def register(session, row, **kwargs):
            if not lock_save and isinstance(row, FriendIds):
                ready.wait()
            return add(session, row, **kwargs)

        with (patch.object(Session, "fetch", together), patch.object(Session, "add", register),
              ThreadPoolExecutor(max_workers=2) as workers):
            futures = [workers.submit(self.post, action, user, **params) for action, user, params in requests]
            return [f.result() for f in futures]

    def test_first_lookups_of_distinct_players_do_not_block_public_number_registration(self):
        rows = self._register_together([("request_check_friend", "guest", {"tgt_id": n}) for n in (1, 2)])
        self.assertEqual([row["equip"]["char_id"] for row in rows], [41, 73])

    def test_first_public_numbers_can_be_registered_together(self):
        rows = self._register_together([("request_invite_code", user, {}) for user in ("1", "2")])
        self.assertEqual([row["user_id"] for row in rows], [1, 2])
        self.assertEqual(self.post("request_invite_code", "1")["user_id"], 1)
        self.assertEqual(self.post("request_invite_code", "2")["user_id"], 2)

    def test_initial_alias_registration_race_returns_the_winning_number(self):
        # Both requests read the empty mapping before trying to lock the same save.
        rows = self._register_together([("request_invite_code", "guest", {})] * 2, lock_save=True)
        self.assertEqual(rows[0], rows[1])
        self.assertEqual(self.post("request_invite_code", "guest"), rows[0])

    def test_cancel_pending_after_recipient_deletion_keeps_other_requests(self):
        guest = self.post("request_invite_code", "guest")["user_id"]
        self.post("request_request_friend", tgt_id=2)
        self.post("request_request_friend", tgt_id=guest)
        self.assertEqual(len(self.post("request_friend_pending")["pending_list"]), 2)
        self.assertTrue(player_fixtures.delete_save(self.db, "2"))
        for _ in range(2):
            self.assertEqual(self.post("request_friend_pending_delete", friend_id=2), {})
            pending = self.post("request_friend_pending")["pending_list"]
            self.assertEqual([row["friend_id"] for row in pending], [guest])
        self.post("request_friend_pending_delete", friend_id=1, expected=400)
        self.post("request_friend_pending_delete", friend_id=0, http=400)

    def test_delete_after_friend_or_applicant_deleted_their_save(self):
        guest = self.post("request_invite_code", "guest")["user_id"]
        self.post("request_request_friend", "2", tgt_id=1)
        self.post("request_request_friend", "guest", tgt_id=1)
        self.post("request_approval_friend", tgt_id=2)
        before = self.post("request_stock_friend")
        self.assertEqual(before["friends"][0]["friend_id"], 2)
        self.assertEqual(before["friend_req"][0]["friend_id"], guest)
        self.assertTrue(player_fixtures.delete_save(self.db, "guest"))
        self.assertEqual(self.post("request_delete_friend", tgt_id=guest), {})
        self.assertEqual(self.post("request_stock_friend")["friends"][0]["friend_id"], 2)
        self.assertTrue(player_fixtures.delete_save(self.db, "2"))
        self.assertEqual(self.post("request_delete_friend", tgt_id=2), {})
        self.assertEqual(self.post("request_stock_friend")["friends"], [])
        self.assertEqual(self.post("request_stock_friend")["friend_req"], [])
        self.post("request_delete_friend", tgt_id=1, expected=400)
        self.post("request_delete_friend", tgt_id=False, http=400)
        self.post("request_delete_friend", "2", tgt_id=1, http=409)

    def test_request_full_flag_identifies_the_recipient_only(self):
        from unittest.mock import patch
        from game import numeric_rules

        rules = dict(numeric_rules.load_commander_progression(self.db))
        rules["max_friends"] = dict(base=1, cap=1, per_level=0)
        with patch.object(numeric_rules, "load_commander_progression", return_value=rules):
            self.post("request_request_friend", tgt_id=2)
            self.assertTrue(self.post("request_approval_friend", "2", tgt_id=1)["status"])
            third = self.post("request_invite_code", "guest")["user_id"]
            mine = self.post("request_request_friend", tgt_id=third)
            self.assertEqual((mine["status"], mine["full"], mine["result"]), (False, False, 1))
            theirs = self.post("request_request_friend", "guest", tgt_id=1)
            self.assertEqual((theirs["status"], theirs["full"]), (False, True))
            self.assertEqual(self.post("request_friend_pending")["pending_list"], [])
            self.assertEqual(self.post("request_friend_pending", "guest")["pending_list"], [])

    def test_approval_after_sender_deletion_reports_withdrawal(self):
        self.post("request_request_friend", "2", tgt_id=1)
        self.assertEqual(self.post("request_stock_friend")["friend_req"][0]["friend_id"], 2)
        self.assertTrue(player_fixtures.delete_save(self.db, "2"))
        self.assertEqual(self.post("request_approval_friend", tgt_id=2),
                         {"result": 1, "status": False, "full": False})
        self.assertEqual(self.post("request_stock_friend")["friend_req"], [])
        self.assertEqual(self.post("request_stock_friend")["friends"], [])
        self.post("request_approval_friend", tgt_id=1, expected=400)
        self.post("request_request_friend", tgt_id=2, expected=400)

    def test_pending_request_uses_the_client_pending_dialog_in_both_directions(self):
        sent = self.post("request_request_friend", tgt_id=2)
        self.assertEqual((sent["result"], sent["status"], sent["full"]), (0, True, False))
        repeated = self.post("request_request_friend", tgt_id=2)
        incoming = self.post("request_request_friend", "2", tgt_id=1)
        self.assertEqual((repeated["result"], repeated["full"]), (3, False))
        self.assertEqual((incoming["result"], incoming["full"]), (3, False))
        self.assertEqual([r["friend_id"] for r in self.post("request_friend_pending")["pending_list"]], [2])
        self.assertEqual(self.post("request_friend_pending", "2")["pending_list"], [])
        self.post("request_friend_pending_delete", friend_id=2)
        self.assertEqual(self.post("request_request_friend", tgt_id=2)["result"], 0)

    def test_player_number_matches_friends_team_and_raid_after_helper_registration(self):
        from game import mobage_account
        helper = self.post("request_invite_code", "guest")["user_id"]
        self.assertNotIn(helper, range(100000000, 1000000000))
        for index, char in enumerate((41, 73)):
            user = mobage_account.login(self.db, f"phone-{index}", "Player")["user_id"]
            self.assertEqual(user, str(100000000 + index))
            character_inventory.acquire_starter(self.db, user, index, char, self.catalog)
            player_fixtures.mark_tutorial_complete(self.db, user)
            self.assertEqual(self.post("request_invite_code", user)["user_id"], int(user))
        a, b = "100000000", "100000001"
        self.assertEqual(self.post("request_check_friend", a, tgt_id=int(b))["equip"]["char_id"], 73)
        self.assertTrue(self.post("request_request_friend", a, tgt_id=int(b))["status"])
        self.assertTrue(self.post("request_approval_friend", b, tgt_id=int(a))["status"])
        self.assertEqual(self.post("request_my_friend_data", a)["friendList"][0]["id"], int(b))
        self.assertEqual(self.post("request_teaminfo", b, tgt_user_id=int(a))["user_id"], int(a))
        self.assertEqual(self.post("request_battle_friend_list", b, big_boss=False)["drawList"][0]
                         ["param"]["friend_id"], int(a))
        self.summon_raid(a)
        boss = self.post("request_bigboss_list", a, page_no=1)["bossList"][0]
        self.assertEqual(boss["finderID"], int(a))
        ready = self.post("request_bigboss_ready", a, uid=boss["uniqueID"], finder_id=int(a), lv=boss["lv"])
        self.assertEqual(ready["userID"], a)

    def test_friend_search_returns_no_profile_for_zero_self_or_unknown_id(self):
        for target in (0, 1, 999999999):
            with self.subTest(target=target):
                self.assertIsNone(self.post("request_check_friend", tgt_id=target))
                self.assertEqual(self.last_header["statusCode"], 200)
        for invalid in (False, -1, "0", 2**31):
            self.post("request_check_friend", tgt_id=invalid, http=400)
        self.post("request_request_friend", tgt_id=0, http=400)
        self.assertEqual(self.post("request_stock_friend")["friends"], [])
        self.assertEqual(self.post("request_check_friend", tgt_id=2)["equip"]["char_id"], 73)

    def test_raid_team_detail_preserves_the_five_equipment_slots(self):
        # MyPageRaidUIBushou hides a row only when it sees char_id == -1.
        player_fixtures.mark_tutorial_complete(self.db, "2")
        slots = self.post("request_equip_data", "2")["equipData"]["tbl_list"][0]["charaList"]
        team = self.post("request_teaminfo", "1", tgt_user_id=2)
        self.assertEqual([u["char_id"] for u in team["equip_array"]], [73, -1, -1, -1, -1])
        self.assertEqual(team["equip_array"], slots)
        self.assertEqual(self.post("request_check_friend", tgt_id=2)["equip"], slots[0])

    def test_two_players_can_save_changed_presets_and_switch_active_teams(self):
        users = ("1", "2")
        ready = threading.Barrier(2, timeout=10)

        def change(user):
            initial = self.post("request_equip_data", user)["equipData"]
            table, = initial["tbl_list"]
            slots = table["charaList"]
            self.assertEqual(len(slots), 5)
            fields = {}
            for i, unit in enumerate(slots):
                fields[f"tbl_id19_id{i}"] = unit["char_id"]
                fields[f"tbl_id19_sn{i}"] = unit["serial_no"]
            ready.wait()
            self.post("request_equip", user, **fields)
            saved = self.post("request_equip_data", user)["equipData"]
            self.assertEqual(saved["equip_tbl_id"], initial["equip_tbl_id"])
            self.assertEqual(saved["tbl_list"][-1]["charaList"], slots)
            self.post("request_equip", user, equip_tbl_id=19)
            active = self.post("request_equip_data", user)["equipData"]
            self.assertEqual(active["equip_tbl_id"], 19)
            return active["tbl_list"][-1]["charaList"][0]["char_id"]

        for user in users:
            player_fixtures.mark_tutorial_complete(self.db, user)
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(change, users)), [41, 73])

    def test_fresh_catalog_starters_fit_together_at_commander_level_one(self):
        self.catalog = character_definitions.load(self.db)
        self.tutorial_definitions = tutorial_catalog.load(self.db, self.catalog)
        for selection, character_id in enumerate((1, 5, 9)):
            user = str(11 + selection)
            self.post("request_savedata_create", user, character_id=selection, inviteCode="")
            unit, = self.post("request_stock", user)["stock_array"]
            self.assertEqual(unit["char_id"], character_id)
        # The other two copies are isolated test grants, not extra starter rewards.
        for character_id in (5, 9):
            inventory_fixtures.grant(self.db, "11", character_definitions.stock_character(
                self.catalog, character_id, db=self.db))
        self.post("request_equip", "11", equip_tbl_id=0, tbl_id0_id0=1, tbl_id0_sn0=0,
                  tbl_id0_id1=5, tbl_id0_sn1=0, tbl_id0_id2=9, tbl_id0_sn2=0)
        result = self.post("request_battle_compo", "11", help=0, discovery=0, big_boss=False)
        self.assertEqual(result["user_level"], 1)
        self.assertEqual([(row["char_id"], row["param"]["cost"], row["param"]["em_attribute"])
                          for row in result["equip_array"][:3]], [(1, 3, 0), (5, 3, 1), (9, 3, 2)])

    def test_rejected_borrow_does_not_register_the_other_player_or_change_discovery(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        before = self.post("request_dukan")
        for fields in (dict(help=True, discovery=0, big_boss=False),
                       dict(help=0, discovery=2**31, big_boss=True),
                       dict(help=0, discovery=0, big_boss=1),
                       dict(help=0, big_boss=False)):
            self.post("request_battle_compo", http=400, **fields)
        self.post("request_battle_compo", help=2, discovery=73, big_boss=False, http=409)
        self.assertEqual(self.post("request_dukan"), before)
        with database.core.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM friend_ids").fetchone()[0], 0)

    def test_reciprocal_requests_leave_one_pending_invitation(self):
        ready = threading.Barrier(2, timeout=5)

        def invite(user, target):
            self.assertEqual(self.post("request_invite_code", user)["user_id"], int(user))
            ready.wait()
            return self.post("request_request_friend", user, tgt_id=target)["status"]

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(invite, "1", 2)
            second = executor.submit(invite, "2", 1)
            self.assertCountEqual([first.result(), second.result()], [True, False])
        sender, receiver = ("1", "2") if first.result() else ("2", "1")
        self.assertEqual(self.post("request_friend_top", receiver)["num_friend_request"], 1)
        self.assertEqual(self.post("request_friend_top", sender)["num_friend_request"], 0)
        self.assertTrue(self.post("request_approval_friend", receiver, tgt_id=int(sender))["status"])

    def test_concurrent_approval_and_withdrawal_leave_one_consistent_relationship(self):
        self.post("request_request_friend", tgt_id=2)
        ready = threading.Barrier(2)

        def request(action, user, **payload):
            ready.wait(timeout=5)
            return self.post(action, user, **payload)

        with ThreadPoolExecutor(max_workers=2) as executor:
            approval = executor.submit(request, "request_approval_friend", "2", tgt_id=1)
            withdrawal = executor.submit(request, "request_friend_pending_delete", "1", friend_id=2)
            approved = approval.result()["status"]
            withdrawal.result()
        self.assertEqual(self.post("request_friend_top", "2")["num_friend_request"], 0)
        self.assertEqual(self.post("request_friend_pending")["pending_list"], [])
        for user, other in (("1", 2), ("2", 1)):
            rows = self.post("request_my_friend_data", user)["friendList"]
            self.assertEqual([row["id"] for row in rows], [other] if approved else [])

    def test_candidate_and_borrowed_leader_follow_team_changes_without_granting_the_unit(self):
        for user in ("1", "2"):
            player_fixtures.mark_tutorial_complete(self.db, user)
        self.post("request_battle_friend_list", http=400)
        self.post("request_battle_friend_list", big_boss=0, http=400)
        solo, = self.post("request_battle_friend_list", big_boss=False)["drawList"]
        self.assertEqual((solo["param"]["friend_id"], solo["point"]), (-1, 0))
        self.post("request_request_friend", tgt_id=2)
        self.post("request_approval_friend", "2", tgt_id=1)
        own = self.post("request_stock")
        for boss, leader in ((False, 73), (True, 89)):
            if boss:
                inventory_fixtures.grant(self.db, "2", character_definitions.stock_character(
                    self.catalog, 89, 7, db=self.db))
                self.post("request_equip", "2", equip_tbl_id=3, tbl_id3_id0=89, tbl_id3_sn0=7)
            other = self.post("request_stock", "2")
            row, = self.post("request_battle_friend_list", big_boss=boss)["drawList"]
            self.assertFalse(row["wanderer"])
            self.assertEqual((row["point"], row["useCount"], row["use_timer"]), (0 if boss else 10, 0, 0))
            self.assertEqual((row["param"]["friend_id"], row["param"]["equip"]["char_id"]), (2, leader))
            found = self.post("request_dukan")["chara_array"]
            self.assertNotIn(leader, {unit["param"]["em_id"] for unit in found})
            result = self.post("request_battle_compo", help=2, discovery=0, big_boss=boss)
            self.assertEqual(result["help_user_level"], 1)
            self.assertEqual(result["equip_array"][5], row["param"]["equip"])
            self.assertEqual(self.post("request_stock", "2"), other)
            self.assertEqual(self.post("request_stock"), own)
            found = self.post("request_dukan")["chara_array"]
            entry = next(unit for unit in found if unit["param"]["em_id"] == leader)
            self.assertEqual((entry["find_flag"], entry["got_flag"]), (True, False))
        self.post("request_delete_friend", tgt_id=2)
        self.assertEqual(self.post("request_battle_friend_list", big_boss=False)["drawList"], [solo])
        self.post("request_battle_compo", help=2, discovery=0, big_boss=False, http=409)

    def test_friend_request_must_be_accepted_before_borrowing_the_current_leader(self):
        for user in ("1", "2"):
            player_fixtures.mark_tutorial_complete(self.db, user)
        self.assertEqual(self.post("request_check_friend", tgt_id=2)["equip"]["char_id"], 73)
        self.assertIsNone(self.post("request_check_friend", tgt_id=1))
        for _ in range(2):
            self.assertTrue(self.post("request_request_friend", tgt_id=2)["status"])
        self.assertEqual(self.post("request_friend_top", "2")["num_friend_request"], 1)
        pending = self.post("request_friend_pending")["pending_list"]
        self.assertEqual([row["friend_id"] for row in pending], [2])
        self.assertEqual(self.post("request_stock_friend", "2")["friend_req"][0]["friend_id"], 1)
        self.post("request_friend_pending_delete", friend_id=2)
        self.assertFalse(self.post("request_approval_friend", "2", tgt_id=1)["status"])
        self.post("request_request_friend", tgt_id=2)
        self.post("request_delete_friend", "2", tgt_id=1)
        self.assertEqual(self.post("request_friend_pending")["pending_list"], [])
        self.post("request_request_friend", tgt_id=2)
        self.post("request_battle_compo", help=2, discovery=0, big_boss=False, http=409)
        self.assertTrue(self.post("request_approval_friend", "2", tgt_id=1)["status"])
        self.assertEqual(self.post("request_friend_top", "2")["num_friend_request"], 0)
        self.assertEqual(self.post("request_my_friend_data")["friendList"][0]["id"], 2)
        self.assertEqual(self.post("request_stock_friend", "2")["friends"][0]["friend_id"], 1)
        self.post("request_delete_friend", tgt_id=2)
        self.assertEqual(self.post("request_my_friend_data", "2")["friendList"], [])
        self.post("request_battle_compo", help=2, discovery=0, big_boss=False, http=409)

    def test_invalid_save_rolls_back_every_table_and_the_restaurant_leader(self):
        self.catalog[41]["param"]["cost"] = 26
        self.catalog[89]["param"]["cost"] = 25
        player_fixtures.mark_tutorial_complete(self.db, "1")
        inventory_fixtures.grant(self.db, "1", character_definitions.stock_character(
            self.catalog, 89, 7, db=self.db))
        with core.transaction(self.db, RestaurantTransaction) as tx:
            tx.update_restaurant_fullness("1", 0.6)
        before = self.post("request_equip_data")
        for status, fields in (
                (400, {}),
                (400, dict(equip_tbl_id=20, tbl_id20_id0=41, tbl_id20_sn0=0)),
                (400, dict(equip_tbl_id=0, tbl_id20_id0=41, tbl_id20_sn0=0)),
                (400, dict(tbl_id0_id0=41, tbl_id0_sn0=0, tbl_id0_id1=41, tbl_id0_sn1=0)),
                (409, dict(equip_tbl_id=0, tbl_id0_id0=-1, tbl_id0_sn0=0)),
                (409, dict(tbl_id0_id0=89, tbl_id0_sn0=7, tbl_id1_id0=73, tbl_id1_sn0=0)),
                (409, dict(tbl_id0_id0=89, tbl_id0_sn0=7, tbl_id1_id0=89, tbl_id1_sn0=7,
                           tbl_id1_id1=41, tbl_id1_sn1=0))):
            with self.subTest(fields=fields):
                self.post("request_equip", http=status, **fields)
                self.assertEqual(self.post("request_equip_data"), before)
        for _ in range(2):
            slots = self.post("request_battle_compo", help=0, discovery=0, big_boss=False)["equip_array"]
            self.assertEqual(slots[0]["param"]["em_atmax"], 103)
        self.assertEqual(self.post("request_equip_data"), before)

    def test_switch_leader_without_special_description(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        candidate = self.catalog[89]["param"]
        candidate["em_spat"].update(em_geo=0, em_spatname="なし", em_spatinst="")
        candidate["em_cnat"].update(em_cnattypeid=10000, em_cnatname="なし", em_cnatinst="なし")
        inventory_fixtures.grant(self.db, "1", character_definitions.stock_character(
            self.catalog, 89, 7, db=self.db))
        stock = self.post("request_stock")
        self.post("request_equip_data")
        status = self.post("request_chara_status", em_id=89)
        self.assertEqual(status["em_spat"], candidate["em_spat"])
        self.post("request_equip", equip_tbl_id=0, tbl_id0_id0=89, tbl_id0_sn0=7)
        session = self.post("request_token_credential", verifier="")["session_id"]
        self.assertEqual(self.post("request_mypage", session_id=session)["user_status"]["chara_id"], 89)
        self.assertEqual(self.post("request_stock", session_id=session), stock)

    def test_current_commander_cost_controls_save_and_existing_party(self):
        from database.commander import CommanderTransaction
        from game.domain.experience import ExperienceCurve
        from game import commander_state, numeric_rules

        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.catalog[41]["param"]["cost"] = 28
        inventory_fixtures.grant(self.db, "1", character_definitions.stock_character(
            self.catalog, 89, 7, db=self.db))
        team = dict(equip_tbl_id=0, tbl_id0_id0=41, tbl_id0_sn0=0, tbl_id0_id1=89, tbl_id0_sn1=7)
        self.catalog[89]["param"]["cost"] = 23
        self.assertEqual(self.post("request_mypage")["lv_status"]["pl_maxcost"], 50)
        self.post("request_equip", **team, http=409)
        self.catalog[89]["param"]["cost"] = 22
        self.post("request_equip", **team)
        self.catalog[89]["param"]["cost"] = 23
        self.post("request_battle_compo", help=0, discovery=0, big_boss=False, http=409)
        curve = ExperienceCurve(**numeric_rules.load_commander_progression(self.db)["experience_formula"])
        for number, limit in ((2, 51), (3, 51), (179, 139), (180, 140), (500, 245), (923, 351)):
            with core.transaction(self.db, CommanderTransaction) as tx:
                xp = curve.threshold(number)
                commander_state.edit_progress(tx, "1", dict(experience=str(xp), stamina=20, bp=0), {"experience"})
            home = self.post("request_mypage")
            self.assertEqual((home["user_status"]["lv"], home["lv_status"]["pl_maxcost"]), (number, limit))
            party = self.post("request_battle_compo", help=0, discovery=0, big_boss=False)
            self.assertEqual(party["user_level"], number)

    def test_save_and_switch_sparse_presets_from_the_home_table_count(self):
        player_fixtures.mark_tutorial_complete(self.db, "1")
        self.assertEqual(self.post("request_mypage")["numEquipTable"], 20)
        self.catalog[41]["param"]["cost"] = 20
        self.catalog[89]["param"]["cost"] = 30
        inventory_fixtures.grant(self.db, "1", character_definitions.stock_character(
            self.catalog, 89, 7, db=self.db))
        before = self.post("request_equip_data", "2")
        self.assertIsNone(self.post("request_equip", equip_tbl_id=19,
                                    tbl_id19_id0=89, tbl_id19_sn0=7,
                                    tbl_id19_id1=-1, tbl_id19_sn1=0,
                                    tbl_id19_id2=41, tbl_id19_sn2=0))
        session = self.post("request_token_credential", verifier="")["session_id"]
        self.assertEqual(self.post("request_mypage", session_id=session)["user_status"]["chara_id"], 89)
        slots = self.post("request_battle_compo", session_id=session, help=0,
                          discovery=0, big_boss=False)["equip_array"]
        self.assertEqual([row["char_id"] for row in slots], [89, -1, 41, -1, -1, -1])
        self.assertEqual(slots[5], slots[1])
        detail = self.post("request_teaminfo", "2", tgt_user_id=1)
        self.assertEqual([row["char_id"] for row in detail["equip_array"]], [89, -1, 41, -1, -1])
        self.assertIsNone(self.post("request_equip", session_id=session, equip_tbl_id=0))
        self.assertEqual(self.post("request_mypage", session_id=session)["user_status"]["chara_id"], 41)
        self.assertEqual(self.post("request_equip_data", "2"), before)

    def test_tutorial_uses_own_five_positions_and_preserves_inventory(self):
        test_character_definitions.add_tutorial_soldiers(self.catalog)
        unit = character_definitions.stock_character(self.catalog, 89, 7, db=self.db)
        inventory_fixtures.grant(self.db, "1", unit)
        inventory_fixtures.save_formation(self.db, "1", 2, [
            {"tblId": 2, "slotList": [{"id": 89, "sn": 7}, None, {"id": 41, "sn": 0}]}])
        before = self.post("request_stock")
        for help_id in (0, 2):
            result = self.post("request_battle_compo", help=help_id, discovery=73, big_boss=False)
            self.assertEqual([row["char_id"] for row in result["equip_array"]], [89, 25, 41, 29, 33])
            self.assertEqual(result["equip_array"][0]["serial_no"], 7)
            self.assertEqual((result["user_level"], result["help_user_level"]), (1, 0))
        session = self.post("request_token_credential", verifier="")["session_id"]
        equip = self.post("request_equip_data", session_id=session)["equipData"]
        self.assertEqual(equip["equip_tbl_id"], 2)
        active = next(row for row in equip["tbl_list"] if row["tbl_id"] == 2)
        self.assertEqual([row["char_id"] for row in active["charaList"]], [89, -1, 41, -1, -1])
        self.assertEqual(self.post("request_stock", session_id=session), before)
        found = {row["param"]["em_id"] for row in self.post("request_dukan")["chara_array"]}
        self.assertTrue(found.isdisjoint({73, 25, 29, 33}))
