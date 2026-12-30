"""Dispatch signed v63000 activity, inventory and shop requests."""

import database.activities
import database.player
from client import action_fields, draw_protocol, game_views, mobage_billing, service
from client.network_response import NETWORK_RESPONSE_ID
from client.signed_result import business_error, draw_material_error, RAID_CODES, RESPONDED
from client.simulated_catalog import EXTRA, FRIENDS, INACTIVE, INVENTORY, PATHS, VIEWS
from game import (
    battles, challenge_battles, character_inventory, event_battles, friends, gacha, play_actions,
    raids, recovery, shop_catalog, stock_actions, training, wallet,
)


def _unavailable(handler, action, reason=None, description="Unavailable"):
    # NETWORK_RESPONSE_ID from v63000. Avoid granting unverified rewards.
    codes = {
        "bigboss": NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_SEASON_END,
        "awake_event": NETWORK_RESPONSE_ID.RETCODE_AWAKEEVENT_OUTSIDE_PERIOD,
        "survival": NETWORK_RESPONSE_ID.RETCODE_SURVIVAL_OUTSIDE_PERIOD,
        "exchange_anitama": NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_INVALID,
        "tough_enemy": NETWORK_RESPONSE_ID.RETCODE_TOUGH_ENEMY_OUTSIDE_PERIOD,
        "sugoroku": NETWORK_RESPONSE_ID.RETCODE_SUGOROKU_OUTSIDE_PERIOD,
        "quest": NETWORK_RESPONSE_ID.RETCODE_QUEST_OUTSIDE_PERIOD,
        "use_item": NETWORK_RESPONSE_ID.RETCODE_USEITEM_DONT_HAVE,
    }
    name = action.removeprefix("request_").removeprefix("use_bp_")
    code = reason or next((value for key, value in codes.items() if name.startswith(key)), NETWORK_RESPONSE_ID.DATABASE_NO_RESOURCE)
    return business_error(handler, code, f"business_{action}_{code}", description)


BOSS_ACTIONS = frozenset({
    "boss_get_gacha_param", "boss_gacha", "create_bill_boss_gacha", "apply_bill_boss_gacha",
})


def _boss_request(server, user, action, payload):
    if not getattr(server, "character_inventory_enabled", False):
        raise gacha.BossUnavailable("Boss inventory unavailable")
    catalog = server.character_catalog
    db = server.db
    if action == "boss_get_gacha_param":
        return game_views.handle(db, user, action, payload, catalog, True)
    if action == "create_bill_boss_gacha":
        return mobage_billing.create(db, user, action, payload, catalog)
    if action == "apply_bill_boss_gacha":
        return mobage_billing.apply(db, user, action, payload, catalog)
    if action != "boss_gacha":
        raise ValueError("unknown boss request")
    return _direct_draw(db, user, action, payload, catalog)


def _direct_draw(db, user, action, payload, catalog):
    group = payload.get("gacha_id", None if action == "campaign_gacha" else 1)
    if type(group) is not int or not 0 <= group < 2**31:
        raise ValueError("invalid campaign")
    if action == "campaign_gacha" and (
            group not in gacha.CAMPAIGN or not gacha.published_pool(gacha.CAMPAIGN[group][0])):
        raise LookupError("campaign unavailable")
    if action == "stepup_gacha":
        draw_protocol.validate_stepup(payload, use_item=True)
        draw = gacha.draw_stepup(db, user, group, payload.get("local_request_id"), catalog)
        return draw_protocol.response(draw)
    target = payload.get("chara_id") if action == "boss_gacha" else None
    if action == "boss_gacha" and type(target) is not int:
        raise ValueError("invalid boss")
    request_id = payload.get("local_request_id")
    if "local_request_id" in payload and not isinstance(request_id, str):
        raise ValueError("invalid draw key")
    units = gacha.draw(db, user, 1, request_id, catalog=catalog, random_pool=True,
                       mode=action.removesuffix("_gacha"), target=target, group=group,
                       area=payload.get("area_id"), level=payload.get("chara_lv"))
    return draw_protocol.response(gacha.DrawResult(units, target=target))


def dispatch(handler, payload):
    action = PATHS[handler.path]
    user = service.parse_user_id(payload)
    server = handler.server
    db = server.db
    # TitleDirector checks the device's BattleSaveData before first-play
    # creation. training.handle validates the key and reads only this user's
    # actual battle snapshots, even when there is no save yet.
    if action != "battle_return_check" and not database.player.save_exists(db, user):
        handler.error_reason = "save_missing"
        handler.respond(409, {"error": "save unavailable"})
        return RESPONDED
    if action in INACTIVE:
        return _unavailable(handler, action)
    try:
        if action in BOSS_ACTIONS:
            return _boss_request(server, user, action, payload)
        catalog = getattr(server, "character_catalog", None)
        enabled = bool(getattr(server, "character_inventory_enabled", False) and catalog)
        if action.startswith("bigboss_") or (action == "use_item" and type(payload.get("item_id")) is int
                                             and payload["item_id"] == database.player.BIG_BOSS_TICKET):
            return raids.handle(db, user, action, payload, catalog)
        if action in challenge_battles.ACTIONS:
            return challenge_battles.handle(db, user, action, payload, catalog)
        if action in event_battles.ACTIONS:
            payload = action_fields.board(action, payload)
            return event_battles.handle(db, user, action, payload, catalog,
                                        assets=getattr(server, "resource_catalog", None))
        if action in ("evo_chara", "evo_chara_id", "evo_compo") and not (
                getattr(server, "character_inventory_enabled", False) and catalog):
            return _unavailable(handler, action)
        if action in play_actions.ACTIONS:
            if action in ("CharaParameter", "exchange_anitama_execute",
                          "grace_equip", "grace_hoju_synthesis", "box_gacha_reset") and not enabled:
                return _unavailable(handler, action)
            if action.startswith("costume_change") and not enabled:
                return _unavailable(handler, action)
            payload = action_fields.play(action, payload)
            return play_actions.handle(db, user, action, payload, catalog,
                                       resources=getattr(server, "resource_catalog", None))
        if action == "use_item":
            with database.activities.transaction(db) as tx:
                return battles.use_item(tx, user, payload)
        if action.startswith("create_bill_") or action == "costume_change_bill":
            return mobage_billing.create(db, user, action, payload, catalog if enabled else None)
        if action in mobage_billing.APPLY:
            return mobage_billing.apply(db, user, action, payload, catalog if enabled else None)
        if action == "support_bonus":
            return friends.support_bonus(db, user, payload)
        if action in VIEWS or (action in EXTRA and not action.endswith("_gacha")):
            return game_views.handle(db, user, action, payload, catalog, enabled)
        if action in training.ACTIONS:
            payload = action_fields.battle(action, payload)
            return training.handle(db, user, action, payload, catalog)
        if action in FRIENDS:
            return friends.handle(db, user, action, payload, catalog,
                                  assets=getattr(server, "resource_catalog", None))
        if not server.character_inventory_enabled:
            return _unavailable(handler, action)
        if action == "mypage_chara_storage_room_chara":
            stock = character_inventory.stock(db, user, catalog, stored=True)
            if stock is None:
                raise LookupError("missing save")
            return {"stockCharaList": stock, "limitNum": stock_actions.STORAGE_LIMIT}
        if action in INVENTORY:
            payload = action_fields.stock(action, payload)
            return stock_actions.handle(db, user, action, payload, catalog)
        if action == "campaign_gacha" or (action == "stepup_gacha" and enabled):
            return _direct_draw(db, user, action, payload, catalog)
    except shop_catalog.ExchangeDestinationFull:
        # Inventory limits are not a sold-out offer (2015).
        return _unavailable(handler, action, NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_FAILED)
    except character_inventory.FavoriteError:
        return _unavailable(handler, action, NETWORK_RESPONSE_ID.RETCODE_FAVORITE_ERROR)
    except gacha.BossUnavailable as error:
        return _unavailable(handler, action, description=str(error))
    except gacha.MissingTicket as error:
        return draw_material_error(handler, error.kind)
    except raids.RaidError as error:
        return _unavailable(handler, action, RAID_CODES[error.reason])
    except (LookupError, OverflowError, gacha.RequestConflict, recovery.RecoveryConflict) as error:
        # MyPageAnitamaExchange 0x71B188 dispatches 2013–2016 to distinct messages.
        if action == "exchange_anitama_execute" and isinstance(error, wallet.InsufficientFunds):
            return _unavailable(handler, action, NETWORK_RESPONSE_ID.RETCODE_EXCHANGE_ANITAMA_NOANITAMA)
        if action.startswith("bigboss_"):
            return _unavailable(handler, action, NETWORK_RESPONSE_ID.DATABASE_NO_RESOURCE)
        return _unavailable(handler, action)
    return _unavailable(handler, action)
