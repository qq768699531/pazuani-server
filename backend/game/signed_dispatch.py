"""Dispatch decoded signed requests without altering response handling."""

from game import service
from game import signed_character_routes
from game import signed_player_routes
from game import signed_session_routes
from game import signed_story_routes
from game import simulated_routes
from game.signed_result import RESPONDED, UNHANDLED, business_error

# 仅开放已核对的登录、账号管理、存档创建与读取和明确配置的首领线路。新路由默认关闭。
OPEN_ACTIONS = frozenset("""
request_token_credential request_root_flag_update request_exec_asset_update request_finish_asset_update
request_update_mobaname request_user_account_delete_check request_user_account_delete
request_title_param request_savedata_check request_savedata_create request_init_savedata
request_new_tutorial request_tutorial_progress request_mypage request_home_param request_my_friend_data
request_restaurant_home request_restaurant request_restaurant_give request_restaurant_exit
request_option_get request_remote_get
request_update_money request_option_set request_remote_set request_update_tutorial_topics
request_update_favorites_user_stock request_update_newflag_user_stock
request_mail_num request_mail_list request_user_item
request_item_param request_evo_item_stock request_num_stock_chara request_stock request_equip_data
request_chara_boost_data request_lvup_param request_adv_part_data request_loginbonus_itemget request_gift_param_list
request_mypage_chara_stockchara request_dukan request_chara_description request_chara_status
request_chara_name_model_id_list request_user_stock_chara_setting_get
request_boss_get_gacha_param request_boss_gacha create_bill_boss_gacha apply_bill_boss_gacha
""".split())
OPEN_PATHS = frozenset(f"/~app03/v63000/{action}.php" for action in OPEN_ACTIONS)


def _save(handler, payload):
    return service.save_request(
        handler.server.db, handler.path, payload, handler.server.character_catalog,
        getattr(handler.server, "tutorial_definitions", None))


_ROUTES = {
    "session": signed_session_routes.dispatch,
    "character": signed_character_routes.dispatch,
    "player": signed_player_routes.dispatch,
    "story": signed_story_routes.dispatch,
    "catalog": simulated_routes.dispatch,
    "save": _save,
}
if OPEN_PATHS - service.IMPLEMENTED_POST_PATHS or service.SIGNED_GROUPS.keys() != _ROUTES.keys():
    raise ValueError("inconsistent signed route configuration")


def dispatch(handler, payload):
    if handler.path not in OPEN_PATHS:
        return business_error(handler, 400, "feature_disabled", "Feature disabled")
    route = _ROUTES.get(service.SIGNED_OWNERS.get(handler.path))
    result = UNHANDLED if route is None else route(handler, payload)
    if result is UNHANDLED:
        handler.error_reason = "signed_route_unhandled"
        handler.respond(503, {"error": "service unavailable"})
        return RESPONDED
    return result
