"""v63000 EventPlayTask against the published signed server endpoints."""

from database.activities import Activities
import json

from tests import player_fixtures
from database import core
from game import story_gifts, tutorial_catalog
from tests import fixtures, test_character_definitions, test_simulated_routes


class StoryFlowTests(test_simulated_routes.SignedRequestCase):
    def setUp(self):
        super().setUp()
        self.tutorial_definitions = tutorial_catalog.parse(
            test_character_definitions.tutorial_rows(), self.catalog)
        player_fixtures.mark_tutorial_complete(self.db, "1")

    def test_acquisition_hint_checks_actual_ownership_and_unlocked_schedule(self):
        self.publish_home_story()
        hint = "request_adv_part_chara_get"
        both = dict(chara_id_list="[73,41,41]")
        self.assertEqual(self.post(hint, **both), dict(
            isAdvPartGet=True, stageNameList=["chapter"],
            charaNameList=[self.catalog[41]["param"]["em_name"]]))
        self.assertEqual(self.post(hint, "2", **both), dict(
            isAdvPartGet=False, stageNameList=[], charaNameList=[]))
        self.post(hint, chara_id_list="[true]", http=400)
        self.assertEqual(self.post("request_adv_part_all_user_stock_home")["advPartIdList"], [83])

    def publish_home_story(self):
        path = self.db.runtime / "story_v63000.json"
        row = dict(stage_info=dict(stage_id=8, stage_name="chapter", adv_part_id=5),
                   area_info=dict(area_id=11, area_name="area", num_battle=1, area_consumption=1),
                   response=dict(advPartId=83, area_id=11, top_event_id=0, start_event_id=101,
                                 end_event_id=0, home_event_id=105),
                   home_stock=True, requires=[], completion=[], acquired_chara_ids=[41, 73])
        path.write_text(json.dumps(dict(parts=[row], characters=[])), encoding="utf-8")
        fixtures.publish_story(self.db, path)

    def test_home_queue_waits_for_home_receipt_even_after_playing_start(self):
        self.publish_home_story()
        home = "request_adv_part_all_user_stock_home"
        play = "request_set_adv_part_play_flag"
        self.assertEqual(self.post(home)["advPartIdList"], [83])
        self.assertEqual(self.post(home, "2")["advPartIdList"], [])
        self.assertEqual(self.post("request_adv_part_data", adv_part_id=83, area_id=-1)["home_event_id"], 105)
        self.post("request_adv_part_present_item_list", adv_part_id=83, event_type=105)
        self.post(play, adv_part_id=83, event_type=1)
        self.assertEqual(self.post(home)["advPartIdList"], [83])
        for _ in range(2):
            self.post(play, adv_part_id=83, event_type=3)
            self.assertEqual(self.post(home)["advPartIdList"], [])
        player_fixtures.mark_tutorial_complete(self.db, "2")
        self.assertEqual(self.post(home, "2")["advPartIdList"], [83])

    def test_gift_preload_and_receipt_show_the_current_friend_balance(self):
        data = self.configure_gift(101, 101)
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "friend", 17)
        listing = self.post("request_adv_part_present_item_list", **data)["advPartPresentList"]
        self.assertEqual(listing[0]["friendpointsNow"], 17)
        # INetReqAdvPartPresentItemUserAdd.req (0x6C0998) serializes
        # the selected AdvPartPresentParam from the preload response.
        gift = self.post("request_adv_part_present_item_user_add", **data,
                         presentParam=json.dumps(listing[0]))["advPartPresent"]
        self.assertEqual((gift["friendpoints"], gift["friendpointsNow"]), (0, 17))
        self.assertEqual(gift, dict(listing[0], evolveitem_numNow=2, isReceived=True))

    def test_full_stack_rejects_whole_gift_then_expansion_allows_retry(self):
        data = self.configure_gift(101, 101)
        claim = "request_adv_part_present_item_user_add"
        listing = "request_adv_part_present_item_list"
        fixtures.insert_evolution_item(self.db, "1", 77, 98, 10, (4, 8, 5, 2, "item", ""))
        before = self.post(listing, **data)["advPartPresentList"][0]
        self.assertEqual((before["evolveitem_numNow"], before["isReceived"]), (98, False))
        request = json.dumps(before)
        self.post(claim, **data, presentParam=request, http=409)
        self.assertEqual(self.post(listing, **data)["advPartPresentList"], [before])
        with core.transaction(self.db, Activities) as tx:
            tx.put("1", "evo_capacity", 1)
        for _ in range(2):
            gift = self.post(claim, **data, presentParam=request)["advPartPresent"]
            self.assertEqual((gift["evolveitem_numNow"], gift["isReceived"]), (100, True))

    def test_gift_retries_ignore_client_amount_and_do_not_consume_playback(self):
        claim = "request_adv_part_present_item_user_add"
        listing = "request_adv_part_present_item_list"
        data = self.configure_gift(101, 101)
        gift = self.post(listing, **data)["advPartPresentList"][0]
        self.assertFalse(gift["isReceived"])
        request = json.dumps(dict(gift, evolveitem_num=999, isReceived=True))
        for _ in range(2):
            result = self.post(claim, **data, presentParam=request)["advPartPresent"]
            self.assertEqual((result["isReceived"], result["evolveitem_numNow"]), (True, 2))
        self.assertTrue(self.post(listing, **data)["advPartPresentList"][0]["isReceived"])
        self.post("request_adv_part_data", adv_part_id=102, area_id=-1, http=404)
        for part, event in ((2000, 101), (6, 22), (102, 102)):
            self.post(claim, **self.configure_gift(part, event), presentParam=request, http=404)
        self.assertEqual(self.post("request_evo_item_stock")["item_array"][0]["evo_item_num"], 2)

    def configure_gift(self, part, event):
        gift = dict(adv_part_id=part, event_type=event, id=42, evolveitem_id=77,
                    evolveitem_num=2, evolveitem_icon=8, ctgry_id=4, price=5, anitama=2,
                    title="title", msg="gift", evolveitem_name="item", evolveitem_message="")
        self.story_gift_catalog = story_gifts.parse_catalog([gift])
        return dict(adv_part_id=part, event_type=event)

    def test_configured_reward_cannot_authorize_an_unmapped_event(self):
        for part, event in ((2000, 101), (6, 22), (102, 102)):
            data = self.configure_gift(part, event)
            self.post("request_adv_part_present_item_list", **data, http=404)
        self.assertEqual(self.post("request_evo_item_stock")["item_array"], [])

    def test_present_list_uses_the_selected_script_not_the_event_kind(self):
        listing = "request_adv_part_present_item_list"
        self.assertEqual(self.post(listing, "2", adv_part_id=6, event_type=22),
                         {"advPartPresentList": []})
        for event in (1, 21):
            self.post(listing, "2", adv_part_id=6, event_type=event, http=404)
        self.post(listing, adv_part_id=102, event_type=102, http=404)
        self.assertEqual(self.post(listing, adv_part_id=101, event_type=101),
                         {"advPartPresentList": []})
        self.post("request_adv_part_data", adv_part_id=102, area_id=-1, http=404)

    def test_start_receipt_unlocks_only_the_next_story_even_after_relogin(self):
        play = "request_set_adv_part_play_flag"
        lookup = "request_adv_part_data"
        self.post(play, adv_part_id=102, event_type=1, http=404)
        self.post(play, adv_part_id=101, event_type=101, http=404)
        self.post(play, adv_part_id=101, event_type=2, http=404)
        self.post(lookup, adv_part_id=102, area_id=-1, http=404)
        for _ in range(2):
            self.assertIsNone(self.post(play, adv_part_id=101, event_type=1))
        session = self.post("request_token_credential", verifier="")["session_id"]
        second = self.post(lookup, adv_part_id=102, area_id=-1, session_id=session)
        self.assertEqual(second["start_event_id"], 102)
        self.post(lookup, adv_part_id=103, area_id=-1, http=404)
        player_fixtures.mark_tutorial_complete(self.db, "2")
        self.post(lookup, "2", adv_part_id=102, area_id=-1, http=404)
