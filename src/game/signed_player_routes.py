"""Signed protocol routes for this business domain."""

from game.network_response import NETWORK_RESPONSE_ID
from game import character_inventory
from game import character_synthesis
import database
import database.player
from game import evolution_inventory
from game import home_state
from game import friends
from game import training
from game import challenge_battles
from game import grace_battles
from game import normal_battles
from game import story_progress
import logging
from game import mail
from game import numeric_rules
from game import preferences
from game import recovery
from game import restaurant
from game import wallet
from game import service
from game import character_boost
from game import login_bonus
from game import gifts
from game.signed_result import RESPONDED, UNHANDLED, business_error


def dispatch(self, payload):
    if self.path == service.USER_ITEM_PATH:
        data = service.saved_items(self.server.db, payload)
        if data is None:
            self.error_reason = "saved_items_returned_none"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
    elif self.path == service.LOGIN_BONUS_PATH:
        try:
            data = login_bonus.request(self.server.db, service.parse_user_id(payload), payload.get("rmode"))
        except login_bonus.Unavailable:
            self.respond(503, {"error": "login reward schedule unavailable"})
            return RESPONDED
        except OverflowError:
            self.respond(409, {"error": "login reward state exceeds client range"})
            return RESPONDED
        if data is None:
            self.error_reason = "login_bonus_returned_none"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
    elif self.path == service.GIFT_PARAM_LIST_PATH:
        user_id = service.parse_user_id(payload)
        try:
            data = gifts.request(self.server.db, user_id, self.server.character_catalog)
        except (LookupError, ValueError, OverflowError):
            self.respond(503, {"error": "gift configuration or inventory unavailable"})
            return RESPONDED
        if data is None:
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
    elif self.path == service.SUPPORT_NOTICE_PATH:
        data = friends.support_notice(self.server.db, service.parse_user_id(payload))
        if data is None:
            self.error_reason = "save_missing"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
    elif self.path in (service.OPTION_GET_PATH, service.OPTION_SET_PATH,
                       service.REMOTE_GET_PATH, service.REMOTE_SET_PATH):
        user_id = service.parse_user_id(payload)
        if not database.player.save_exists(self.server.db, user_id):
            self.error_reason = "save_missing"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        if self.path in (service.OPTION_GET_PATH, service.REMOTE_GET_PATH):
            target = payload.get("get_user_id")
            if type(target) is not int or not -(2 ** 31) <= target < 2 ** 31:
                raise ValueError("get_user_id must be a 32-bit integer")
            settings = preferences.get(self.server.db, user_id if target == -1 else str(target))
            if settings is None:
                self.error_reason = "requested_user_preferences_returned_none"
                self.respond(404, {"error": "save unavailable"})
                return RESPONDED
            if self.path == service.OPTION_GET_PATH:
                data = {"awake_picture": settings["awake_picture"]}
            else:
                data = {field: settings[field] for field in preferences.REMOTE_FIELDS}
                # 客户端仅声明读取此字段，本地不提供对应设置。
                data["rem_revo"] = 0
        else:
            fields = (("awake_picture",) if self.path == service.OPTION_SET_PATH
                      else preferences.REMOTE_FIELDS)
            if any(type(payload.get(field)) is not int
                   or not -(2 ** 31) <= payload[field] < 2 ** 31 for field in fields):
                raise ValueError("option fields must be 32-bit integers")
            if self.path == service.OPTION_SET_PATH:
                preferences.set_picture(self.server.db, user_id, payload["awake_picture"])
            else:
                preferences.set_remote(self.server.db, user_id, payload)
            data = None
    elif self.path == service.ADV_STOCK_HOME_PATH:
        user_id = service.parse_user_id(payload)
        if database.player.supported_character(self.server.db, user_id) is None:
            self.error_reason = "save_missing_or_tutorial_state_unsupported"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        db = self.server.db
        played = set(database.player.played_story_events(db, user_id))
        parts = story_progress.parts(db, user_id)
        data = {"advPartIdList": [
            part for part in story_progress.unlocked(db, user_id, played, parts)
            if parts[part]["home_stock"] and parts[part]["home_event_id"] > 0
            and (part, 3) not in played
        ]}
    elif self.path in (service.RESTAURANT_HOME_PATH, service.RESTAURANT_EXIT_PATH):
        user_id = service.parse_user_id(payload)
        if self.path == service.RESTAURANT_HOME_PATH:
            data = restaurant.home(self.server.db, user_id,
                                   payload.get("is_realtime_countdown_end"))
        else:
            data = restaurant.exit_restaurant(self.server.db, user_id)
        if data is None:
            self.error_reason = "restaurant_leader_or_visit_unavailable"
            self.respond(409, {"error": "restaurant leader or visit unavailable"})
            return RESPONDED
    elif self.path == service.RESTAURANT_DETAIL_PATH:
        user_id = service.parse_user_id(payload)
        if self.server.character_catalog is None:
            self.respond(503, {"error": "character catalog not configured"})
            return RESPONDED
        try:
            data = restaurant.details(self.server.db, user_id, self.server.character_catalog)
        except (LookupError, ValueError):
            self.respond(503, {"error": "restaurant configuration unavailable"})
            return RESPONDED
        if data is None:
            self.respond(409, {"error": "restaurant leader unavailable"})
            return RESPONDED
    elif self.path == service.RESTAURANT_GIVE_PATH:
        user_id = service.parse_user_id(payload)
        try:
            data = restaurant.give(self.server.db, user_id, payload.get("osyokuji_type"))
        except restaurant.InvalidMealRules:
            self.respond(503, {"error": "restaurant configuration unavailable"})
            return RESPONDED
        except restaurant.InsufficientMoney:
            self.respond(409, {"error": "insufficient restaurant money"})
            return RESPONDED
        except restaurant.InsufficientItems:
            self.respond(409, {"error": "insufficient restaurant items"})
            return RESPONDED
        except restaurant.AlreadyFull:
            self.respond(409, {"error": "restaurant already full"})
            return RESPONDED
        if data is None:
            self.error_reason = "restaurant_visit_unavailable"
            self.respond(409, {"error": "restaurant visit unavailable"})
            return RESPONDED
    elif self.path == service.MAIL_NUM_PATH:
        data = service.mail_count(self.server.db, payload)
        if data is None:
            self.error_reason = "mail_count_returned_none"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
    elif self.path in (service.MAIL_LIST_PATH, service.MAIL_OPEN_PATH,
                       service.MAIL_ALL_OPEN_PATH):
        user_id = service.parse_user_id(payload)
        if self.path != service.MAIL_LIST_PATH:
            fields = {"session_id", "user_id", "device_id"}
            if self.path == service.MAIL_OPEN_PATH:
                fields.add("uid")
            if payload.keys() != fields:
                raise ValueError("invalid mail open fields")
        try:
            if self.path == service.MAIL_LIST_PATH:
                data = mail.list_mail(self.server.db, user_id, payload.get("page"))
            elif self.path == service.MAIL_OPEN_PATH:
                data = mail.open_mail(self.server.db, user_id, payload.get("uid"), catalog=self.server.character_catalog)
            else:
                data = mail.open_all(self.server.db, user_id, catalog=self.server.character_catalog)
        except mail.CharacterCapacityError:
            return business_error(self, NETWORK_RESPONSE_ID.RETCODE_DATABASE_ITEM_MAX_OVER, "mail_character_capacity", "武将所持枠に空きを作ってください。")
        except LookupError:
            self.respond(404, {"error": "mail not found"})
            return RESPONDED
        except OverflowError:
            self.respond(409, {"error": "wallet limit exceeded"})
            return RESPONDED
        if data is None:
            self.error_reason = "mail_operation_returned_none"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
    elif self.path in (service.MONEY_PATH, service.EVO_STOCK_PATH, service.EVO_SELL_PATH):
        user_id = service.parse_user_id(payload)
        if self.path == service.MONEY_PATH:
            data = wallet.balance(self.server.db, user_id)
        elif self.path == service.EVO_STOCK_PATH:
            data = evolution_inventory.stock(self.server.db, user_id)
        else:
            try:
                data = evolution_inventory.sell(
                    self.server.db, user_id, payload.get("evo_item_id"),
                    payload.get("evo_item_num"))
            except LookupError:
                self.respond(409, {"error": "insufficient evolution items"})
                return RESPONDED
            except OverflowError:
                self.respond(409, {"error": "wallet limit exceeded"})
                return RESPONDED
        if data is None:
            self.error_reason = "wallet_or_evolution_operation_returned_none"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
    elif self.path == service.HOME_PARAM_PATH:
        user_id = service.parse_user_id(payload)
        if database.player.supported_character(self.server.db, user_id) is None:
            self.error_reason = "save_missing_or_tutorial_state_unsupported"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        if not isinstance(payload.get("vc"), str):
            raise ValueError("vc must be a string")
        try:
            data = home_state.menu(self.server.db, user_id, numeric_rules.load_economy_rewards(self.server.db),
                                   self.server.character_catalog)
        except character_inventory.FormationUnavailable:
            self.respond(409, {"error": "home name, settings or formation unavailable"})
            return RESPONDED
        except LookupError:
            self.respond(409, {"error": "home name, settings or formation unavailable"})
            return RESPONDED
        except ValueError:
            self.respond(503, {"error": "invalid home menu configuration or stored state"})
            return RESPONDED
        if data is None:
            self.error_reason = "home_menu_returned_none"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
    elif self.path == service.FRIEND_TOP_PATH:
        count = database.player.incoming_friend_request_count(self.server.db, service.parse_user_id(payload))
        if count is None:
            self.error_reason = "save_missing"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        data = {"num_friend_request": count}
    elif self.path == service.MY_PAGE_STAGE_PATH:
        user_id = service.parse_user_id(payload)
        if not all(isinstance(payload.get(key), bool) for key in ("cam_mode", "adv_event_mode")):
            raise ValueError("invalid stage mode")
        if not database.player.save_exists(self.server.db, user_id):
            self.error_reason = "save_missing"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        stages, survival, road = [], None, None
        if database.player.is_tutorial_complete(self.server.db, user_id):
            try:
                stages = training.stages(self.server.db, user_id, payload["cam_mode"], payload["adv_event_mode"],
                                         self.server.character_catalog)
            except LookupError:
                return business_error(self, NETWORK_RESPONSE_ID.DATABASE_NO_RESOURCE, "battle_schedule_unavailable", "Battle schedule unavailable")
            if payload["adv_event_mode"] and not stages:
                logging.warning("No unlocked story stages. Check runtime/story_v63000.json and prerequisites.")
            if payload["cam_mode"] and not payload["adv_event_mode"]:
                if challenge_battles.available(self.server.character_catalog):
                    survival = challenge_battles.survival_info()
                road = grace_battles.info(stages)
        data = {"stage_array": stages, "survival_info": survival, "grace_road_info": road}
    elif self.path in (service.MY_PAGE_PATH, service.MY_FRIENDS_PATH,
                       service.EQUIP_DATA_PATH, service.CHARA_BOOST_PATH,
                       service.CHARA_LEVEL_PATH, service.ADV_PART_PATH):
        character_id = service.supported_character(self.server.db, payload)
        if character_id is None:
            self.error_reason = "save_missing_or_tutorial_state_unsupported"
            if self.path == service.MY_PAGE_PATH:
                self.error_reason = ("save_missing" if not database.player.save_exists(
                    self.server.db, payload["user_id"]) else "tutorial_state_unsupported")
            self.respond(409, {"error": "tutorial state unavailable"})
            return RESPONDED
        if self.path == service.MY_PAGE_PATH:
            try:
                data = home_state.mypage(
                    self.server.db, payload["user_id"],
                    numeric_rules.load_commander_progression(self.server.db),
                    numeric_rules.load_recovery_rules(self.server.db),
                    catalog=getattr(self.server, "character_catalog", None),
                    assets=getattr(self.server, "resource_catalog", None))
            except (LookupError, recovery.RecoveryConflict):
                self.respond(409, {"error": "persisted home state unavailable"})
                return RESPONDED
            except OverflowError:
                self.respond(409, {"error": "home state exceeds client range"})
                return RESPONDED
            except ValueError:
                self.respond(503, {"error": "invalid home configuration or stored state"})
                return RESPONDED
            if data is None:
                self.error_reason = "save_unavailable"
                self.respond(409, {"error": "save unavailable"})
                return RESPONDED
        elif self.path == service.MY_FRIENDS_PATH:
            try:
                data = friends.my_friends(self.server.db, payload["user_id"])
            except (LookupError, ValueError):
                self.error_reason = "persisted_friend_data_unavailable"
                self.respond(409, {"error": "friend data unavailable"})
                return RESPONDED
        elif self.path == service.EQUIP_DATA_PATH:
            if not self.server.character_inventory_enabled or not self.server.character_catalog:
                self.error_reason = "character_inventory_not_configured"
                self.respond(503, {"error": "character inventory unavailable"})
                return RESPONDED
            user = payload["user_id"]
            if not character_inventory.starter_inventory_initialized(self.server.db, user):
                self.error_reason = "starter_inventory_not_initialized"
                self.respond(409, {"error": "character inventory unavailable"})
                return RESPONDED
            data = character_inventory.equip_data(self.server.db, user, self.server.character_catalog)
            if data is None:
                self.error_reason = "save_unavailable"
                self.respond(409, {"error": "save unavailable"})
                return RESPONDED
        elif self.path == service.CHARA_BOOST_PATH:
            try:
                data = character_boost.response(self.server.db, self.server.character_catalog)
            except ValueError:
                self.error_reason = "invalid_character_boost_configuration"
                self.respond(503, {"error": "character boost configuration unavailable"})
                return RESPONDED
        elif self.path == service.CHARA_LEVEL_PATH:
            try:
                data = character_synthesis.level_data(self.server.character_catalog, self.server.db)
            except (LookupError, ValueError, OverflowError):
                self.error_reason = "invalid_character_level_configuration"
                self.respond(503, {"error": "character level configuration unavailable"})
                return RESPONDED
        else:
            try:
                data = story_progress.lookup(self.server.db, payload)
                if data is None and payload["adv_part_id"] == 0 and payload["area_id"] > 0:
                    area = normal_battles.no_story(self.server.db, payload["user_id"], self.server.character_catalog,
                                                   payload["area_id"])
                    if area is None:
                        raise story_progress.StoryLocked("ordinary battle unassigned")
                    return area
                if data is None:
                    data = service.tutorial_story(
                        self.server.db, payload, getattr(self.server, "tutorial_definitions", None))
                if not any(data[field] > 0 for field in story_progress.EVENTS):
                    raise story_progress.StoryLocked("no assigned event")
            except story_progress.StoryLocked:
                self.error_reason = "story_part_unavailable"
                self.respond(404, {"error": "story part unavailable"})
                return RESPONDED
    else:
        return UNHANDLED
    return data
