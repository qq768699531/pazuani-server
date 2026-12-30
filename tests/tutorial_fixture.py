from game import tutorial_catalog


def build_tutorial_battle(character_id):
    character = {
        "em_id": character_id,
        "model_id": character_id,
        "em_name": "Local test",
        "em_race_name": "",
        "em_attribute": 0,
        "em_cnt": 3,
        "em_maxlv": 1,
        "em_hpmini": 100,
        "em_hpmax": 100,
        "em_hprate": 1.0,
        "em_atmini": 10,
        "em_atmax": 10,
        "em_atrate": 1.0,
        "em_remini": 5,
        "em_remax": 5,
        "em_rerate": 1.0,
        "em_def": 0,
        "em_defrate": 1.0,
        "atk_num": 1,
    }
    friend = {
        "char_id": character_id,
        "lv": 1,
        "param": character.copy(),
        "awake_param": {},
        "grace": [],
        "skill": [],
    }
    return tutorial_catalog.battle_response(friend, character_id, character)
