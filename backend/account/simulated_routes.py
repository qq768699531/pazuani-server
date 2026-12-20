"""Signed v63000 local simulations. Unknown URLs never enter this dispatcher."""

import database.player
import logging
import database.activities
import battles
import event_battles
import raids
import play_actions
import game_views
import mobage_billing
import friends
import gacha
import recovery
import service
import stock_actions
import training
from signed_result import RESPONDED, draw_material_error
from simulated_catalog import EXTRA, FRIENDS, INACTIVE, INVENTORY, PATHS, VIEWS


def _unavailable(handler, action, reason=None, description="Unavailable"):
    # NETWORK_RESPONSE_ID from v63000. Avoid granting unverified rewards.
    codes = {"bigboss": 2010, "awake_event": 2011, "survival": 2012, "exchange_anitama": 2013,
             "tough_enemy": 2500, "sugoroku": 2501, "quest": 2502, "use_item": 2002}
    name = action.removeprefix("request_").removeprefix("use_bp_")
    code = reason or next((value for key, value in codes.items() if name.startswith(key)), 400)
    handler.error_reason = f"business_{action}_{code}"
    logging.info("Signed business error action=%s response_id=%d reason=%s", action, code, description)
    handler.original_response(service.response(handler.server.original_config, {},
                                              response_id=code, description=description))
    return RESPONDED


def dispatch(handler, payload):
    action = PATHS[handler.path]
    user = service.parse_user_id(payload)
    server = handler.server
    db = server.db
    if not database.player.save_exists(db, user):
        handler.error_reason = "save_missing"
        handler.respond(409, {"error": "save unavailable"})
        return RESPONDED
    if action in INACTIVE:
        return _unavailable(handler, action)
    catalog = getattr(server, "character_catalog", None)
    if ("gacha" in action or action.startswith("bigboss_") or action in event_battles.ACTIONS
            or action in training.ACTIONS or action in ("awake_event", "evo_chara_id", "evo_compo", "exchange_anitama",
                                        "exchange_anitama_execute", "stock_add", "boss_get_persuasion")):
        catalog = gacha.draw_catalog(server)
    try:
        enabled = getattr(server, "character_inventory_enabled", False) and getattr(
            server, "character_placeholder_defaults", False)
        if action in {"boss_get_gacha_param", "boss_gacha", "create_bill_boss_gacha", "apply_bill_boss_gacha"}:
            enabled = getattr(server, "character_inventory_enabled", False)
            if not enabled:
                raise gacha.BossUnavailable("Boss inventory unavailable")
        if action.startswith("bigboss_"):
            return raids.handle(db, user, action, payload, catalog)
        if action in event_battles.ACTIONS:
            return event_battles.handle(db, user, action, payload, catalog)
        if action in play_actions.ACTIONS:
            if action in ("evo_compo", "stock_add", "boss_get_persuasion", "exchange_anitama_execute",
                          "grace_equip", "grace_hoju_synthesis", "box_gacha_reset") and not enabled:
                return _unavailable(handler, action)
            if action.startswith("costume_change") and not enabled:
                return _unavailable(handler, action)
            return play_actions.handle(db, user, action, payload, catalog,
                                       resources=getattr(server, "resource_catalog", None))
        if action == "use_item":
            with database.activities.transaction(db) as tx:
                return battles.use_item(tx, user, payload)
        if action.startswith("create_bill_"):
            return mobage_billing.create(db, user, action, payload, catalog if enabled else None)
        if action in mobage_billing.APPLY:
            return mobage_billing.apply(db, user, action, payload, catalog if enabled else None)
        if action in VIEWS or (action in EXTRA and not action.endswith("_gacha")):
            return game_views.handle(db, user, action, payload, catalog, enabled)
        if action in training.ACTIONS:
            return training.handle(db, user, action, payload, catalog)
        if action in FRIENDS:
            return friends.handle(db, user, action, payload, catalog)
        if not server.character_inventory_enabled:
            return _unavailable(handler, action)
        if action in INVENTORY:
            return stock_actions.handle(db, user, action, payload, catalog)
        if action in ("campaign_gacha", "stepup_gacha", "boss_gacha") and enabled:
            group = payload.get("gacha_id", None if action == "campaign_gacha" else 1)
            if type(group) is not int or not 0 <= group < 2**31:
                raise ValueError("invalid campaign")
            if action == "stepup_gacha":
                gacha.validate_stepup(payload, use_item=True)
            target = payload.get("chara_id") if action == "boss_gacha" else None
            if action == "boss_gacha" and type(target) is not int:
                raise ValueError("invalid boss")
            request_id = payload.get("local_request_id")
            if "local_request_id" in payload and not isinstance(request_id, str):
                raise ValueError("invalid draw key")
            units = gacha.draw(db, user, 1, request_id, catalog=catalog, random_pool=True,
                               mode=action.removesuffix("_gacha"), target=target, group=group)
            return gacha.response(action.removesuffix("_gacha"), units, target=target)
    except gacha.BossUnavailable as error:
        return _unavailable(handler, action, description=str(error))
    except gacha.MissingTicket as error:
        return draw_material_error(handler, error.kind)
    except raids.RaidError as error:
        return _unavailable(handler, action, error.code)
    except (LookupError, OverflowError, gacha.RequestConflict, recovery.RecoveryConflict):
        if action.startswith("bigboss_"):
            return _unavailable(handler, action, 400)
        return _unavailable(handler, action)
    return _unavailable(handler, action)
