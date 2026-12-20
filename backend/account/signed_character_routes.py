"""Signed protocol routes for this business domain."""

from collections import ChainMap

import character_collection
import character_detail_simulation
import character_formation_protocol
import character_inventory
import character_synthesis
import character_synthesis_protocol
import database
import database.character
import database.activities
import database.gacha
import game_views
import database.player
import gacha
import server_clock
import logging
import service
import story_progress
from signed_result import RESPONDED, UNHANDLED


def _add_synthesis_data(self, user_id, data):
    synthesis_rules = character_synthesis.load_rules(self.server.db)
    with database.activities.transaction(self.server.db) as tx:
        campaign = character_synthesis.campaign(tx, user_id)
    data.update({
        "synCamData": campaign,
        "awakeRaccoonDog": synthesis_rules["awakening_materials"],
        "ryo_cost_rate": 1.0,
        "ryo_lv_rate": synthesis_rules["powerup_level_cost_rate"],
    })


def _draw_request(payload):
    group, use, num, app_time = (payload.get(k) for k in ("gacha_id", "use_item", "num", "app_time"))
    if (any(type(v) is not int for v in (group, use, num, app_time))
            or not -1 <= app_time < 2**31
            or ("local_request_id" in payload and not isinstance(payload["local_request_id"], str))):
        raise ValueError("invalid gacha request")
    if group == 1 and use == 0 and app_time == -1 and num in (1, 10):
        mode, count = "friend", num
    elif group in gacha.BILL_TABS and use == 1:
        mode, count, ticket = gacha.BILL_TABS[group]
        if not ticket or num not in (1, count):
            raise ValueError("invalid ticket request")
    else:
        raise ValueError("invalid gacha request")
    return mode, count


def _draw_parameters(self, user_id):
    with database.activities.transaction(self.server.db) as tx:
        configs = tx.draw_configs()
        now = server_clock.unix_seconds()
        catalog = gacha.draw_catalog(self.server)
        for kind, config in configs.items():
            if config.is_open(now) and not gacha.configured_pool(tx, catalog, kind)[0]:
                configs[kind] = config._replace(enabled=0)
        data = gacha.parameters(self.server.db, configs, now)
        game_views.draw_panels(tx, user_id, catalog, configs, now, data)
        kind = gacha.active_panel_kind(configs, now)
        if kind:
            config = configs[kind]
            cost = tx.draw_cost(kind)
            balance = gacha.material_balance(tx, user_id, cost)
            panel = data["box"]
            panel.update(title=config.title, txt=config.description, num=balance,
                         start_date=config.starts_at or 0, end_date=config.ends_at or 0,
                         nowCost=cost.amount, defCost=cost.amount)
            # v63000 的 boxMode 控制自动按钮，boxReset 控制同一位置的补充按钮。
            if kind == "box":
                box, _ = gacha.box_pool(tx, catalog, user_id)
                panel.update(boxMode=0, boxReset=1, numRemain=min(10, len(box)),
                             numExec=int(bool(box)), soldOut=int(not box))
            else:
                # 测试兼容：幻玉有放回抽取，仅提供服务端支持的单抽和十连。
                draws = balance // cost.amount
                panel.update(boxMode=1, boxReset=0, medalName=database.gacha.MEDAL_POOLS[kind],
                             numRemain=0, soldOut=0, numExec=10 if draws >= 10 else int(draws > 0))
    return data


def dispatch(self, payload):
    if self.path in (service.CHARACTER_COUNT_PATH, service.CHARACTER_STOCK_PATH,
                       service.CHARACTER_PAGE_PATH,
                       service.CHARACTER_MYPAGE_STOCK_PATH):
        user_id = service.parse_user_id(payload)
        character_id = database.player.supported_character(self.server.db, user_id)
        if character_id is None:
            self.error_reason = "save_missing_or_tutorial_state_unsupported"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        if not self.server.character_inventory_enabled:
            if self.path != service.CHARACTER_COUNT_PATH:
                self.respond(503, {"error": "character inventory test not enabled"})
                return RESPONDED
            data = {"num": 1}
        else:
            if not self.prepare_starter_inventory(user_id, character_id):
                return RESPONDED
            if self.path == service.CHARACTER_COUNT_PATH:
                data = character_inventory.count(self.server.db, user_id)
            elif self.path == service.CHARACTER_STOCK_PATH:
                data = character_inventory.stock(self.server.db, user_id, self.server.character_catalog)
            else:
                data = character_inventory.mypage_stock(
                    self.server.db, user_id, self.server.character_catalog)
            if data is None:
                self.error_reason = "character_inventory_read_returned_none"
                self.respond(409, {"error": "save unavailable"})
                return RESPONDED
            if self.path == service.CHARACTER_PAGE_PATH:
                _add_synthesis_data(self, user_id, data)
    elif self.path in (service.CHARACTER_SYNTHESIS_PATH, service.CHARACTER_AWAKE_SYNTHESIS_PATH,
                       service.CHARACTER_GRACE_SYNTHESIS_PATH):
        user_id = service.parse_user_id(payload)
        if not self.server.character_inventory_enabled:
            self.respond(503, {"error": "character inventory not enabled"})
            return RESPONDED
        target, materials = character_synthesis_protocol.decode(payload)
        mode = {service.CHARACTER_SYNTHESIS_PATH: "level",
                service.CHARACTER_AWAKE_SYNTHESIS_PATH: "awake",
                service.CHARACTER_GRACE_SYNTHESIS_PATH: "grace"}[self.path]
        data = character_synthesis.synthesize(
            self.server.db, user_id, target, materials, mode, catalog=getattr(self.server, "character_catalog", None))
    elif self.path in (service.CHARACTER_STATUS_PATH, service.CHARACTER_DESCRIPTION_PATH):
        user_id = service.parse_user_id(payload)
        character_id = database.player.supported_character(self.server.db, user_id)
        if character_id is None:
            self.error_reason = "save_missing_or_tutorial_state_unsupported"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        if not self.server.character_inventory_enabled or not self.server.character_placeholder_defaults:
            self.respond(503, {"error": "character detail simulation not enabled"})
            return RESPONDED
        if not self.prepare_starter_inventory(user_id, character_id):
            return RESPONDED
        stock = character_inventory.stock(self.server.db, user_id, self.server.character_catalog)
        if stock is None:
            self.error_reason = "character_stock_returned_none"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        if type(payload.get("em_id")) is not int:
            raise ValueError("invalid character identifier")
        entry = (self.server.character_catalog or {}).get(payload["em_id"])
        if character_collection.is_costume(payload["em_id"], entry or {}):
            self.respond(404, {"error": "character detail unavailable"})
            return RESPONDED
        if entry and not entry.get("resource_only"):
            resources = getattr(self.server, "resource_catalog", None)
            paths = () if resources is None else resources.files
            stock = character_collection.detail_stock(
                stock, self.server.character_catalog, paths, payload.get("em_id"))
        try:
            if self.path == service.CHARACTER_STATUS_PATH:
                data = character_detail_simulation.status(payload, {}, stock)
            else:
                data = character_detail_simulation.description(payload, {}, stock)
        except LookupError:
            self.respond(404, {"error": "character detail unavailable"})
            return RESPONDED
        logging.warning("Character details use synthetic test data")
    elif self.path in (service.CHARACTER_SETTING_GET_PATH, service.CHARACTER_SETTING_UPDATE_PATH):
        update = self.path == service.CHARACTER_SETTING_UPDATE_PATH
        args = service.character_setting_request(payload, self.server.character_catalog, update=update)
        user_id = args[0]
        if database.player.supported_character(self.server.db, user_id) is None:
            self.error_reason = "save_missing_or_tutorial_state_unsupported"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        if not self.server.character_inventory_enabled:
            self.respond(503, {"error": "character inventory test not enabled"})
            return RESPONDED
        if update:
            if not database.character.update_character_settings(self.server.db, *args):
                self.error_reason = "starter_character_instance_unavailable"
                self.respond(409, {"error": "starter character unavailable"})
                return RESPONDED
            data = None
        else:
            row = database.character.read_character_settings(self.server.db, *args)
            if row is None or not row[1] or not row[2]:
                self.error_reason = "starter_character_instance_unavailable"
                self.respond(409, {"error": "starter character unavailable"})
                return RESPONDED
            character_id, serial_no = args[1:]
            is_restaurant = row[8:10] == (character_id, serial_no)
            data = {
                "auto_sell": bool(row[4]), "auto_awake": bool(row[5]),
                "is_high_resolution": bool(row[6]), "is_own": bool(row[3]),
                "is_restaurant": is_restaurant,
                "manpuku_rate": float(row[7]) if is_restaurant else 0.0,
            }
    elif self.path == service.CHARACTER_COLLECTION_PATH:
        user_id = service.parse_user_id(payload)
        character_id = database.player.supported_character(self.server.db, user_id)
        if character_id is None:
            self.error_reason = "save_missing_or_tutorial_state_unsupported"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        if not self.server.character_inventory_enabled:
            self.respond(503, {"error": "character inventory test not enabled"})
            return RESPONDED
        state = database.character.collection_state(self.server.db, user_id)
        if state is None:
            self.error_reason = "character_stock_returned_none"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        owned, history = state
        data = character_collection.from_ids(owned, history, self.server.character_catalog)
    elif self.path in (service.GACHA_PARAM_PATH, service.FRIEND_GACHA_PATH):
        user_id = service.parse_user_id(payload)
        character_id = database.player.supported_character(self.server.db, user_id)
        if character_id is None:
            self.error_reason = "save_missing_or_tutorial_state_unsupported"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        if not self.server.character_inventory_enabled or not self.server.character_placeholder_defaults:
            self.respond(503, {"error": "gacha test not enabled"})
            return RESPONDED
        if self.path == service.FRIEND_GACHA_PATH:
            mode, count = _draw_request(payload)
        if not self.prepare_starter_inventory(user_id, character_id):
            return RESPONDED
        if self.path == service.GACHA_PARAM_PATH:
            data = _draw_parameters(self, user_id)
        else:
            try:
                catalog = gacha.draw_catalog(self.server)
                characters = gacha.draw(
                    self.server.db, user_id, count, payload.get("local_request_id"), mode=mode,
                    catalog=catalog, random_pool=True)
            except gacha.RequestConflict:
                self.respond(409, {"error": "request id conflict"})
                return RESPONDED
            except character_inventory.FormationUnavailable:
                self.respond(409, {"error": "gacha unavailable"})
                return RESPONDED
            except (LookupError, OverflowError):
                self.respond(409, {"error": "gacha unavailable"})
                return RESPONDED
            data = {"chara_array": characters, "first_flag": [int(c.get("is_first", False)) for c in characters],
                    "getItemParam": None, "getItemNum": 0, "daruma_type": None,
                    "contents_array": None}
    elif self.path == service.EQUIP_SAVE_PATH:
        user_id = service.parse_user_id(payload)
        character_id = database.player.supported_character(self.server.db, user_id)
        if character_id is None:
            self.error_reason = "save_missing_or_tutorial_state_unsupported"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        if not self.server.character_inventory_enabled:
            self.respond(503, {"error": "character inventory test not enabled"})
            return RESPONDED
        if not self.prepare_starter_inventory(user_id, character_id):
            return RESPONDED
        selected, tables = character_formation_protocol.decode(payload)
        try:
            saved = character_inventory.save_formation(
                self.server.db, user_id, selected, tables)
        except LookupError:
            self.respond(409, {"error": "formation unavailable"})
            return RESPONDED
        if saved is None:
            self.error_reason = "save_formation_returned_none"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
        data = None
    elif self.path == service.ITEM_PARAM_PATH:
        try:
            data = service.item_parameters(self.server.db, payload)
        except LookupError:
            self.respond(404, {"error": "item data unavailable"})
            return RESPONDED
        if data is None:
            self.error_reason = "item_parameters_returned_none"
            self.respond(409, {"error": "save unavailable"})
            return RESPONDED
    elif self.path == service.CHARACTER_LIST_PATH:
        starter_id = service.supported_character(self.server.db, payload)
        if starter_id is None:
            self.error_reason = "save_missing_or_tutorial_state_unsupported"
            self.respond(409, {"error": "tutorial state unavailable"})
            return RESPONDED
        actors = story_progress.characters(self.server.db)
        catalog = self.server.character_catalog
        if actors and catalog is not None:
            catalog = ChainMap(actors, catalog)
        try:
            data = service.character_list(payload, catalog,
                                          self.server.character_placeholder_defaults,
                                          getattr(self.server, "story_characters", None),
                                          starter_id=starter_id)
        except KeyError as error:
            self.error_reason = "character_catalog_response_field_missing"
            if len(error.args) == 1 and error.args[0] in ("name", "model_id", "star_id"):
                self.error_reason += "_" + error.args[0]
            self.respond(404, {"error": "character data unavailable"})
            return RESPONDED
        except LookupError:
            self.error_reason = "requested_character_id_not_in_catalog"
            self.respond(404, {"error": "character data unavailable"})
            return RESPONDED
        if data is None:
            self.error_reason = "character_catalog_not_configured"
            self.respond(503, {"error": "character catalog not configured"})
            return RESPONDED
    else:
        return UNHANDLED
    return data
