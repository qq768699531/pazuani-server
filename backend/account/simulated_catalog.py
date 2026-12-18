"""Exact v63000 routes and wire templates populated per request."""

FRIENDS = frozenset("""
stock_friend friend_pending friend_pending_delete approval_friend delete_friend check_friend
request_friend battle_friend_list teaminfo invite_code
""".split())
INVENTORY = frozenset("""
stock_sell update_favorites_user_stock update_newflag_user_stock chara_costume_list
exchange_anitama_chara_status exchange_anitama
mypage_chara_storage_room_chara return_chara_wating_room send_chara_storage_room
""".split())
INACTIVE = frozenset("""
request_CharaParameter request_awake_event_reward request_awake_event_special_reward
request_awake_event_special_start request_awake_event_start
request_bigboss_battleSeq request_bigboss_help request_bigboss_ready
request_boss_get_persuasion request_box_gacha_reset request_costume_change
request_costume_change_bill request_costume_change_bill_apply
request_costume_change_bill_unity request_costume_change_cancel request_debug_cache_delete
request_evo_chara_id request_evo_compo request_exchange_anitama_execute
request_explorer_event_start request_grace_equip request_grace_hoju_synthesis
request_invitecode_check request_mission_cancel_sheet request_mission_element_data_update
request_mission_userdata_update request_quest_event_start
request_quest_event_start_symbol_encount
request_quest_user_update_for_lose request_quest_user_update_for_result
request_quest_user_update_symbol_encount request_stock_add
request_sugoroku_dice_throw_again request_sugoroku_event_start
request_survival_area_clear request_survival_event_start request_survival_reward
request_survival_stage request_survival_user_update request_syn_cam
request_tough_enemy_event_start request_tough_enemy_ready request_tough_enemy_useBp
request_tough_enemy_user_update request_unlock_keybattle
request_use_bp_awake_event request_use_item
request_user_account_delete
""".split())

VIEWS = {'adv_part_chara_get': {'isAdvPartGet': False, 'stageNameList': [], 'charaNameList': []},
 'awake_event': {'modelId': 0,
                 'charaName': '',
                 'attribute': 0,
                 'totalAwakeLv': 0,
                 'incidence': 0,
                 'cost': 0,
                 'areaId': 0,
                 'areaName': '',
                 'bonusTime': 0,
                 'eventId': 0,
                 'rewardName': '',
                 'nextPoint': 0,
                 'forcedWebview': False,
                 'advPartId': 0,
                 'advPartPlayFlag': 0},
 'awake_event_special': {'text00': '', 'text01': ''},
 'bigboss_history': {'bossParam': {'name': '',
                                   'lv': 0,
                                   'modelID': 0,
                                   'attributeID': 0,
                                   'raceName': '',
                                   'hp': 0,
                                   'hpMax': 0,
                                   'currentTime': 0,
                                   'escapeTime': 0,
                                   'escaped': True,
                                   'finderID': 0,
                                   'finderName': '',
                                   'helpUsable': False,
                                   'uniqueID': ''},
                     'historys': [],
                     'pageNo': 0,
                     'pageNum': 0,
                     'bigbossNum': 0},
 'bigboss_list': {'bossList': [], 'pageNo': 0, 'pageNum': 0, 'bossNum': 0, 'itemNum': 0},
 'bigboss_top': {'num': 0,
                 'rank': 0,
                 'point': 0,
                 'noEntry': True,
                 'failure': False,
                 'onSeason': False,
                 'e_month': '',
                 'e_day': '',
                 'e_hour': '',
                 'e_minute': '',
                 'next_txt': '',
                 'reward_name': '',
                 'next_point': 0,
                 'model_id': 0,
                 'adv_part_id': 0,
                 'advPartPlayFlag': 0,
                 'isStartEvent': False,
                 'isEndEvent': False,
                 'remaining_num': 0},
 'boss_get_gacha_param': {'cost': 0, 'stock': 0, 'web_page_view_chara_id': 0},
 'evo_chara': {'em_id_array': []},
 'gacha_param': {'friend_p': 0,
                 'syousyu': 0,
                 'daisyousyu': 0,
                 'campaign': {'active': False, 'txt': ''},
                 'cost': {'friendDef': 0,
                          'friendNow': 0,
                          'spDef': 0,
                          'spNow': 0,
                          'tenDef': 0,
                          'tenNow': 0,
                          'firstSp': False,
                          'firstTen': False,
                          'lunch': False,
                          'rare': False,
                          'getItem': False,
                          'getItemId': 0,
                          'getItemParam': None,
                          'firstSpTimer': 0,
                          'firstTenTimer': 0,
                          'lunchTimer': 0,
                          'rareTimer': 0,
                          'getItemTimer': 0}},
 'get_select_stepup_gacha': {'select_step_up_gacha_id': 0},
 'mission': {'m_user_data': [], 'm_user_mission_data': []},
 'moba_req': {'moba_num': 0},
 'quest': {'quest_present_num': 0,
           'quest_id': 0,
           'end_time': 0,
           'map_id': 0,
           'quest_player': {'model_id': 0,
                            'attribute': 0,
                            'pos_id_x': 0,
                            'pos_id_y': 0,
                            'search_point': 0,
                            'remaining_step_num': 0,
                            'hp_rate': 0,
                            'user_name': '',
                            'equip': None,
                            'movable_flag_array': [],
                            'damage_reduce_rate_array': [],
                            'encount_adjust_rate': 0,
                            'key_num_array': [],
                            'auto_recover_rate': 0},
           'quest_map_obj': [],
           'quest_map_mass': [],
           'quest_present': [],
           'quest_friend': [],
           'friend_step_param': [],
           'quest_search_point': [],
           'start_pos_id_x': 0,
           'start_pos_id_y': 0,
           'is_outside_period': True},
 'quest_board': {'text': ''},
 'quest_charge': {'base_step': 0, 'bonus_step': 0, 'is_outside_period': True},
 'quest_init': {'map_id': 0, 'is_outside_period': True},
 'quest_open_door': {'is_open': False,
                     'is_unlock_skill': False,
                     'unlock_skill_chara_name': '',
                     'unlock_skill_name': ''},
 'quest_user_add_present': {'is_stock_max': False,
                            'is_not_add': True,
                            'quest_present': [],
                            'quest_present_num': 0},
 'quest_user_get_present': {'quest_present': [], 'quest_present_num': 0},
 'quest_user_update': {'reward_param': [], 'is_reward_get': False, 'is_outside_period': True},
 'shop_item': {'shop_items': []},
 'shop_lucky_bag': {'m_bag_list': []},
 'shop_lucky_bag_contents': {'m_contents_list': []},
 'sugoroku': {'sugoroku_present_num': 0,
              'sugoroku_id': 0,
              'end_time': 0,
              'area_id': [],
              'dice_no_table': [],
              'start_pos_id': 0,
              'yoko_mass_max': 0,
              'tate_mass_max': 0,
              'map_move_rate_x': 0,
              'map_move_rate_y': 0,
              'map_move_end_left': 0,
              'map_move_end_right': 0,
              'map_move_end_up': 0,
              'map_move_end_down': 0,
              'sugoroku_player': {'model_id': 0,
                                  'attribute': 0,
                                  'pos_id': 0,
                                  'user_name': '',
                                  'equip': None,
                                  'dice_throw_flag': False,
                                  'lap_num': 0,
                                  'move_cnt': 0},
              'sugoroku_friend': [],
              'map_param': [],
              'friend_step_param': [],
              'sugoroku_present': [],
              'is_outside_period': True,
              'is_goal_reward': False,
              'goal_reward_name': ''},
 'sugoroku_user_add_present': {'is_stock_max': False},
 'sugoroku_user_get_present': {'sugoroku_present': [], 'sugoroku_present_num': 0},
 'support_bonus': {'friend_p_add': 0, 'friend_p_new': 0, 'friend_p_max': 99999},
 'survival': {'survival_id': 0,
              'survival_text': '',
              'data_num': 0,
              'survival_data': [],
              'advPartId': 0,
              'advPartPlayFlag': 0},
 'tough_enemy': {'tough_enemy_id': 0,
                 'tough_enemy_text': '',
                 'data_num': 0,
                 'tough_enemy_data': [],
                 'advPartId': 0,
                 'advPartPlayFlag': 0},
 'use_bp_quest': {'m_bp_rec_all': 0, 'is_outside_period': True}}

EXTRA = {"quest_user_move", "sugoroku_user_update", "use_bp_sugoroku", "stepup_gacha", "boss_gacha"}
PATHS = {f"/~app03/v63000/request_{name}.php": name
         for name in FRIENDS | INVENTORY | VIEWS.keys() | EXTRA | {"campaign_gacha", "mypage_area",
             "battle_return_check", "battleSeq", "battle_clr", "mypage_battle_start", "useStamina"}}
PATHS.update({f"/~app03/v63000/{name}.php": name for name in INACTIVE})
for product in ("item", "gacha", "stepup_gacha", "boss_gacha"):
    for operation in ("create", "apply"):
        action = f"{operation}_bill_{product}"
        PATHS[f"/~app03/v63000/{action}.php"] = action
PATHS["/~app03/v63000/apply_bill_item_unity.php"] = "apply_bill_item_unity"
