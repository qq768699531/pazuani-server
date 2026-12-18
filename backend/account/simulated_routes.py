"""Signed v63000 local simulations. Unknown URLs never enter this dispatcher."""

import database.player
import game_views
import local_mobage
import friends
import gacha
import recovery
import service
import stock_actions
import training
from signed_result import RESPONDED
from simulated_catalog import EXTRA, FRIENDS, INACTIVE, INVENTORY, PATHS, VIEWS


def _unavailable(handler, action):
    # NETWORK_RESPONSE_ID from v63000. Avoid granting unverified rewards.
    codes = {"bigboss": 2010, "awake_event": 2011, "survival": 2012, "exchange_anitama": 2013,
             "tough_enemy": 2500, "sugoroku": 2501, "quest": 2502, "use_item": 2002}
    name = action.removeprefix("request_").removeprefix("use_bp_")
    code = next((value for key, value in codes.items() if name.startswith(key)), 400)
    handler.original_response(service.response(handler.server.original_config, {},
                                              response_id=code, description="Local mode: unavailable"))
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
    if "gacha" in action:
        catalog = gacha.draw_catalog(server)
    try:
        enabled = getattr(server, "character_inventory_enabled", False) and getattr(
            server, "character_placeholder_defaults", False)
        if action.startswith("create_bill_"):
            return local_mobage.create(db, user, action, payload, catalog if enabled else None)
        if action in local_mobage.APPLY:
            return local_mobage.apply(db, user, action, payload, catalog if enabled else None)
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
            if action == "stepup_gacha" and group != 1:
                raise LookupError("unknown stepup")
            target = payload.get("chara_id") if action == "boss_gacha" else None
            if action == "boss_gacha" and type(target) is not int:
                raise ValueError("invalid boss")
            request_id = payload.get("local_request_id")
            if "local_request_id" in payload and not isinstance(request_id, str):
                raise ValueError("invalid draw key")
            units = gacha.draw(db, user, 1, request_id, catalog=catalog, random_pool=True,
                               mode=action.removesuffix("_gacha"), target=target)
            return gacha.response(action.removesuffix("_gacha"), units)
    except (LookupError, OverflowError, gacha.RequestConflict, recovery.RecoveryConflict):
        return _unavailable(handler, action)
    return _unavailable(handler, action)
