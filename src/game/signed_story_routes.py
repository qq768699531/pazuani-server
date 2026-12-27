"""Signed protocol routes for this business domain."""

from game import character_inventory
import database
import database.character
import database.player
from game import home_state
import json
import logging
from game import numeric_rules
from game import recovery
from game import raids
import database.restaurant
from game import restaurant
from game import commander_state
from game import friends
from game import story_gifts
from game import story_progress
from game import tutorial_catalog
from game import service
from game.signed_result import business_error, RESPONDED, UNHANDLED


def _battle_composition(tx, user, helper_id, catalog):
    inventory = database.character.CharacterInventoryTransaction(tx.definition_connection())
    rules = numeric_rules.load_commander_progression(tx.definition_connection())
    level = commander_state.position(tx, user, rules).level
    equipment = character_inventory.equip_data_in_transaction(inventory, user, catalog)
    if equipment is None:
        raise LookupError("missing player formation")
    equip = equipment["equipData"]
    slots = next((table["charaList"] for table in equip["tbl_list"]
                  if table["tbl_id"] == equip["equip_tbl_id"]), None)
    if (not slots or len(slots) != character_inventory.FORMATION_SLOTS
            or all(unit["char_id"] == -1 for unit in slots)):
        raise LookupError("invalid active formation")

    restaurant.apply_battle_bonus(tx, user, equip["tbl_list"], slots)

    # GameDirector 0x78EC9C appends the tutorial ally itself. Otherwise
    # GamePause.Init 0x53866C reads index 5 even when no ally was selected.
    helper_level = 0
    if tx.tutorial_pending(user):
        return {"equip_array": slots, "user_level": level, "help_user_level": 0}
    if helper_id > 0:
        helper = tx.registered_account(helper_id)
        if not friends.is_helper(tx, user, helper):
            raise LookupError("helper unavailable")
        party = friends.party_from_equipment(
            character_inventory.equip_data_in_transaction(inventory, helper, catalog))
        if not party:
            raise LookupError("helper formation empty")
        helper_level = commander_state.position(tx, helper, rules).level
        tx.encounter(user, party[0]["char_id"])
        slots = [*slots, party[0]]
    else:
        slots = [*slots, character_inventory._empty_slot()]
    return {"equip_array": slots, "user_level": level, "help_user_level": helper_level}


def _story_event_available(server, user_id, part, event_type, *, gifts=False):
    def matches(response):
        # v63000 sends m_eventId for both present routes and m_eventKind for play flags.
        if gifts:
            return any(response[field] == event_type for field in story_progress.EVENTS)
        return response[story_progress.EVENTS[event_type]] > 0

    if gifts and event_type <= 0:
        return False
    db = server.db
    parts = story_progress.parts(db, user_id)
    if part in parts:
        played = set(database.player.played_story_events(db, user_id))
        return matches(parts[part]) and part in story_progress.unlocked(db, user_id, played, parts)
    # A configured reward cannot unlock a missing event or another starter's script.
    selection = database.player.starter_selection(db, user_id)
    if selection is None:
        raise LookupError("persisted tutorial starter selection unavailable")
    tutorials = getattr(server, "tutorial_definitions", None)
    tutorial_catalog.character(tutorials, selection)
    return any(story["adv_part_id"] == part and matches(story["response"])
               for story in tutorials[selection]["stories"])


def dispatch(self, payload):
    if self.path == service.TUTORIAL_BATTLE_PATH:
        data = service.tutorial_battle(self.server.db, payload, self.server.character_catalog)
        if data is None:
            self.error_reason = "tutorial_character_missing"
            self.respond(409, {"error": "tutorial state unavailable"})
            return RESPONDED
    elif self.path == service.TUTORIAL_CHARACTER_PATH:
        data = service.tutorial_replay(payload, self.server.character_catalog,
                                      getattr(self.server, "tutorial_definitions", None), db=self.server.db)
    elif self.path == service.BATTLE_COMPO_PATH:
        user = service.parse_user_id(payload)
        # Snapshot reads avoid locking both players' inventories. Only encounter() writes.
        with database.restaurant.restaurant_transaction(self.server.db) as tx:
            if database.player.supported_character_in_transaction(tx.definition_connection(), user) is None:
                self.error_reason = "save_missing_or_tutorial_state_unsupported"
                self.respond(409, {"error": "save unavailable"})
                return RESPONDED
            if (any(type(payload.get(key)) is not int
                    or not -(2 ** 31) <= payload[key] < 2 ** 31
                    for key in ("help", "discovery"))
                    or type(payload.get("big_boss")) is not bool):
                raise ValueError("help and discovery must be 32-bit integers; big_boss must be boolean")
            if not self.server.character_inventory_enabled or not self.server.character_catalog:
                self.respond(503, {"error": "battle character data unavailable"})
                return RESPONDED
            try:
                data = _battle_composition(tx, user, payload["help"], self.server.character_catalog)
            except LookupError:
                self.error_reason = "battle_composition_unavailable"
                self.respond(409, {"error": "battle composition unavailable"})
                return RESPONDED
    elif self.path == service.MISSION_BATTLE_PATH:
        if not service.record_mission_battle(self.server.db, payload):
            self.error_reason = "mission_battle_missing_or_result_conflict"
            self.respond(409, {"error": "mission battle unavailable"})
            return RESPONDED
        data = None
    elif self.path in (service.TUTORIAL_PROGRESS_UPDATE_PATH,
                       service.TUTORIAL_TOPICS_UPDATE_PATH):
        user_id = service.parse_user_id(payload)
        if self.path == service.TUTORIAL_PROGRESS_UPDATE_PATH:
            progress = payload.get("progress")
            # MyPageBattle 0x5B75C8 is the only caller in Android 6.3.0.
            if type(progress) is not int or progress != 1:
                raise ValueError("expected FORMATION_1")
            updated = database.player.update_tutorial_progress(self.server.db, user_id, progress)
        else:
            topics = payload.get("saw_tutorial_topics")
            if type(topics) is not int or not 0 <= topics < 2 ** 32:
                raise ValueError("saw_tutorial_topics must be an unsigned 32-bit integer")
            # 本地已读提示位只增不减。
            updated = database.player.update_tutorial_topics(self.server.db, user_id, topics)
        if not updated:
            self.error_reason = ("tutorial_progress_regressed_or_pending_state_missing"
                                 if self.path == service.TUTORIAL_PROGRESS_UPDATE_PATH
                                 else "tutorial_topics_save_missing")
            self.respond(409, {"error": "tutorial state unavailable"})
            return RESPONDED
        data = None
    elif self.path == service.TUTORIAL_CLEAR_PATH:
        user_id = service.parse_user_id(payload)
        if not database.player.finish_first_play(
                self.server.db, user_id, getattr(self.server, "tutorial_definitions", None)):
            self.error_reason = "tutorial_incomplete_or_reward_conflict"
            self.respond(409, {"error": "tutorial state unavailable"})
            return RESPONDED
        data = None
    elif (self.path in (service.USE_BP_PATH, service.BIG_BOSS_RESULT_PATH)
          and database.player.is_tutorial_complete(self.server.db, service.parse_user_id(payload))):
        try:
            action = "useBp" if self.path == service.USE_BP_PATH else "bigboss_result"
            return raids.handle(self.server.db, payload["user_id"], action, payload, None)
        except (LookupError, recovery.RecoveryConflict, OverflowError) as error:
            code = error.code if isinstance(error, raids.RaidError) else 400
            return business_error(self, code, "raid_unavailable", "Raid unavailable")
    elif self.path == service.USE_BP_PATH:
        user_id = service.parse_user_id(payload)
        try:
            data = home_state.consume_tutorial_bp(
                self.server.db, user_id, numeric_rules.load_commander_progression(self.server.db),
                numeric_rules.load_recovery_rules(self.server.db))
        except (LookupError, recovery.RecoveryConflict):
            self.respond(409, {"error": "tutorial BP unavailable"})
            return RESPONDED
        if data is None:
            self.error_reason = "pending_tutorial_state_missing"
            self.respond(409, {"error": "tutorial BP unavailable"})
            return RESPONDED
    elif self.path == service.BIG_BOSS_RESULT_PATH:
        data = service.boss_result(self.server.db, payload)
        if data is None:
            self.error_reason = "pending_tutorial_or_bp_receipt_missing_or_boss_result_conflict"
            self.respond(409, {"error": "tutorial result unavailable"})
            return RESPONDED
    elif self.path in (service.ADV_PRESENT_LIST_PATH, service.ADV_PRESENT_CLAIM_PATH):
        if service.supported_character(self.server.db, payload) is None:
            self.error_reason = "save_missing_or_tutorial_state_unsupported"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        if any(type(payload.get(key)) is not int
               or not -(2 ** 31) <= payload[key] < 2 ** 31
               for key in ("adv_part_id", "event_type")):
            raise ValueError("adv_part_id and event_type must be 32-bit integers")
        story = (payload["adv_part_id"], payload["event_type"])
        if not _story_event_available(self.server, payload["user_id"], *story, gifts=True):
            self.error_reason = "story_gift_mapping_missing"
            self.respond(404, {"error": "not found"})
            return RESPONDED
        if self.path == service.ADV_PRESENT_LIST_PATH:
            try:
                data = story_gifts.list_gifts(
                    self.server.db, payload["user_id"], *story, self.server.story_gift_catalog)
            except story_gifts.ItemConflict:
                self.respond(409, {"error": "conflicting story gift data"})
                return RESPONDED
        else:
            present = payload.get("presentParam")
            if not isinstance(present, str):
                raise ValueError("presentParam must be a JSON string")
            try:
                gift = json.loads(present)
            except RecursionError:
                raise ValueError("presentParam JSON nesting is too deep") from None
            if not isinstance(gift, dict) or type(gift.get("id")) is not int:
                raise ValueError("presentParam must contain an integer id")
            try:
                data = story_gifts.claim(
                    self.server.db, payload["user_id"], *story, gift["id"],
                    self.server.story_gift_catalog)
            except LookupError:
                self.respond(404, {"error": "story gift unavailable"})
                return RESPONDED
            except OverflowError:
                self.respond(409, {"error": "evolution item limit exceeded"})
                return RESPONDED
            except story_gifts.ItemConflict:
                self.respond(409, {"error": "conflicting evolution item data"})
                return RESPONDED
        if data is None:
            self.error_reason = "story_gift_operation_returned_none"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
    elif self.path == service.ADV_PLAY_FLAG_PATH:
        if any(type(payload.get(key)) is not int
               or not -(2 ** 31) <= payload[key] < 2 ** 31
               for key in ("adv_part_id", "event_type")):
            raise ValueError("adv_part_id and event_type must be 32-bit integers")
        logging.info("Story play flag: adv_part_id=%d event_type=%d",
                     payload["adv_part_id"], payload["event_type"])
        user_id = service.parse_user_id(payload)
        if not database.player.save_exists(self.server.db, user_id):
            self.error_reason = "story_play_save_missing"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        part, kind = payload["adv_part_id"], payload["event_type"]
        if kind not in (0, 1, 2, 3):
            self.error_reason = "story_event_type_not_supported"
            self.respond(404, {"error": "not found"})
            return RESPONDED
        if not _story_event_available(self.server, user_id, part, kind):
            self.error_reason = "story_adv_part_mapping_missing"
            self.respond(404, {"error": "not found"})
            return RESPONDED
        if not service.record_tutorial_story_played(self.server.db, payload):
            self.error_reason = "story_play_save_missing_or_tutorial_state_unsupported"
            self.respond(409, {"error": "tutorial state unavailable"})
            return RESPONDED
        data = None
    elif self.path == service.SAVE_INITIALIZE_PATH:
        # FirstPlayDirector calls this after creation. The starter transaction
        # already initialized the save, so retries only verify its state.
        user_id = service.parse_user_id(payload)
        if (database.player.tutorial_character(self.server.db, user_id) is None
                or not character_inventory.starter_inventory_initialized(self.server.db, user_id)):
            self.error_reason = "pending_tutorial_save_not_initialized"
            self.respond(409, {"error": "tutorial state unavailable"})
            return RESPONDED
        data = None
    elif self.path in (service.TUTORIAL_PROGRESS_PATH,
                       service.UPDATE_DISPLAY_NAME_PATH,
                       service.TITLE_PARAM_PATH):
        if not all(isinstance(payload.get(name), str)
                   for name in ("session_id", "user_id", "device_id")):
            raise ValueError("session_id, user_id and device_id must be strings")
        if self.path == service.TUTORIAL_PROGRESS_PATH:
            data = database.player.tutorial_status(self.server.db, payload["user_id"])
        elif self.path == service.TITLE_PARAM_PATH:
            if not isinstance(payload.get("vc"), str):
                raise ValueError("vc must be a string")
            save = service.save_request(
                self.server.db, service.SAVE_CHECK_PATH, payload)
            pending = database.player.tutorial_pending(self.server.db, payload["user_id"])
            completed = database.player.is_tutorial_complete(self.server.db, payload["user_id"])
            if save["result"] and not pending and not completed:
                self.error_reason = "save_exists_without_pending_or_completed_tutorial"
                self.respond(503, {"error": "existing save state unsupported"})
                return RESPONDED
            if completed:
                title_route = service.TITLE_OPEN_HOME
            elif pending:
                title_route = service.TITLE_RESUME_TUTORIAL
            else:
                title_route = service.TITLE_FIRST_PLAY
            data = {"br": title_route, "title_bg_name": ""}
        else:
            user_id = service.parse_user_id(payload)
            try:
                configured_name = numeric_rules.load_home_menu(self.server.db)["initial_display_name"]
                updated = home_state.initialize_display_name(
                    self.server.db, user_id, configured_name)
            except home_state.HomeUnavailable:
                self.respond(409, {"error": "home settings unavailable"})
                return RESPONDED
            except ValueError:
                self.respond(503, {"error": "invalid home menu configuration"})
                return RESPONDED
            if not updated:
                self.error_reason = "account_display_name_initialization_failed"
                self.respond(503, {"error": "account display name unavailable"})
                return RESPONDED
            data = None
    else:
        return UNHANDLED
    return data
