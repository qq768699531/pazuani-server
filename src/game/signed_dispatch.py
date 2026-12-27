"""Dispatch decoded signed requests without altering response handling."""

from game import service
from game import signed_character_routes
from game import signed_player_routes
from game import signed_session_routes
from game import signed_story_routes
from game import simulated_routes
from game.signed_result import RESPONDED, UNHANDLED, business_error

# 按路径开放已核对的分支。具体玩法仍须检查配置、资格与存档。
OPEN_ACTIONS = frozenset("""
request_token_credential request_root_flag_update request_exec_asset_update request_finish_asset_update
request_update_mobaname request_user_account_delete_check request_user_account_delete
request_title_param request_savedata_check request_savedata_create request_init_savedata
request_new_tutorial request_tutorial_progress request_mypage request_home_param request_my_friend_data
request_tutorial_init_chara_id
request_tutorial_progress_update request_tutorial_clear
request_restaurant_home request_restaurant request_restaurant_give request_restaurant_exit
request_battle_compo request_equip request_battle_friend_list
request_friend_top request_stock_friend request_check_friend request_friend_pending
request_support_bonus request_support_notice
request_request_friend request_friend_pending_delete request_approval_friend request_delete_friend
request_option_get request_remote_get
request_mypage_stage request_mypage_area
request_mission_update_battle_param
request_mypage_battle_start request_battleSeq request_useStamina request_battle_return_check request_battle_clr
request_update_money request_option_set request_remote_set request_update_tutorial_topics
request_update_favorites_user_stock request_update_newflag_user_stock
request_mail_num request_mail_list request_user_item
request_mail_open request_mail_all_open
request_item_param request_evo_item_stock request_num_stock_chara request_stock request_equip_data
request_chara_boost_data request_lvup_param request_adv_part_data request_loginbonus_itemget request_gift_param_list
request_set_adv_part_play_flag
request_adv_part_chara_get
request_adv_part_all_user_stock_home
request_adv_part_present_item_user_add
request_adv_part_present_item_list
request_gacha_param2
request_campaign_gacha request_friend_gacha
request_mypage_chara_stockchara request_dukan request_chara_description request_chara_status
request_mypage_chara request_synth request_awake_synth request_grace_synth
request_evo_chara request_evo_chara_id request_evo_compo request_sell_evo_item
request_mypage_chara_storage_room_chara request_send_chara_storage_room
request_return_chara_wating_room request_stock_sell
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
