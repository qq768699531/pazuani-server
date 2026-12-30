CREATE TABLE boss_combat_rules (path VARCHAR(512) PRIMARY KEY,
    kind TEXT NOT NULL,
    value LONGTEXT) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE character_grace_capabilities (char_id BIGINT PRIMARY KEY,
    max_slots BIGINT NOT NULL CHECK(max_slots BETWEEN 0 AND 2147483647)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE character_initial_values (path VARCHAR(512) PRIMARY KEY,
    kind TEXT NOT NULL,
    value LONGTEXT) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE character_models (id BIGINT PRIMARY KEY,
    model_id BIGINT NOT NULL,
    awake_model_id BIGINT NOT NULL,
    costume_model_id BIGINT CHECK(costume_model_id BETWEEN 1 AND 2147483647)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE character_parameters (id BIGINT PRIMARY KEY,
    named BIGINT NOT NULL,
    em_attribute BIGINT NOT NULL,
    em_race BIGINT NOT NULL,
    em_crest BIGINT NOT NULL,
    cost BIGINT NOT NULL,
    em_cnt BIGINT NOT NULL,
    em_maxlv BIGINT NOT NULL,
    em_hpmini BIGINT NOT NULL,
    em_hpmax BIGINT NOT NULL,
    em_hpnow BIGINT NOT NULL,
    em_hprate DOUBLE NOT NULL,
    em_atmini BIGINT NOT NULL,
    em_atmax BIGINT NOT NULL,
    em_atrate DOUBLE NOT NULL,
    em_remini BIGINT NOT NULL,
    em_remax BIGINT NOT NULL,
    em_rerate DOUBLE NOT NULL,
    em_darumadroprateid BIGINT NOT NULL,
    em_itemdroprateid BIGINT NOT NULL,
    em_money BIGINT NOT NULL,
    em_exp BIGINT NOT NULL,
    em_def BIGINT NOT NULL,
    em_defrate DOUBLE NOT NULL,
    em_shadow BIGINT NOT NULL,
    atk_effect BIGINT NOT NULL,
    atk_num BIGINT NOT NULL,
    anitama BIGINT NOT NULL,
    anitama_awake BIGINT NOT NULL,
    em_grace_max BIGINT NOT NULL,
    awake_skill_change BIGINT NOT NULL,
    grace_slot_get_list_id BIGINT NOT NULL,
    em_race_name TEXT NOT NULL,
    has_description BIGINT NOT NULL,
    awake_hp_up BIGINT NOT NULL,
    awake_atk_up BIGINT NOT NULL,
    awake_rec_up BIGINT NOT NULL,
    awake_sp_up BIGINT NOT NULL,
    awake_lv BIGINT NOT NULL,
    awake_lv_max BIGINT NOT NULL,
    awake_cost BIGINT NOT NULL,
    awake_sell BIGINT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE character_skills (id BIGINT PRIMARY KEY,
    special_id BIGINT NOT NULL,
    skill_1 BIGINT NOT NULL,
    skill_2 BIGINT NOT NULL,
    skill_3 BIGINT NOT NULL,
    skill_4 BIGINT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE character_progression_rules (path VARCHAR(512) PRIMARY KEY,
    kind TEXT NOT NULL,
    value LONGTEXT) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE character_special_overrides (id BIGINT PRIMARY KEY,
    geo BIGINT,
    attribute BIGINT,
    icon_id BIGINT,
    effect_id BIGINT) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE character_synthesis_rules (path VARCHAR(512) PRIMARY KEY,
    kind TEXT NOT NULL,
    value LONGTEXT) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE characters (id BIGINT PRIMARY KEY,
    name TEXT NOT NULL,
    star_id BIGINT NOT NULL,
    collection_no BIGINT NOT NULL UNIQUE) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE client_symbols (enum_name VARCHAR(160) NOT NULL,
    value BIGINT NOT NULL,
    symbol TEXT NOT NULL, PRIMARY KEY (enum_name, value))
 ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE commander_progression_rules (path VARCHAR(512) PRIMARY KEY,
    kind TEXT NOT NULL,
    value LONGTEXT) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE economy_rules (path VARCHAR(512) PRIMARY KEY,
    kind TEXT NOT NULL,
    value LONGTEXT) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE gacha_config (id BIGINT PRIMARY KEY CHECK(id = 1),
    enabled BIGINT NOT NULL CHECK(enabled IN (0, 1)),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    max_inventory BIGINT NOT NULL CHECK(max_inventory BETWEEN 1 AND 2147483647)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE home_menu_rules (path VARCHAR(512) PRIMARY KEY,
    kind TEXT NOT NULL,
    value LONGTEXT) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE monster_definitions (
 id BIGINT PRIMARY KEY,
    name TEXT NOT NULL,
    template_id BIGINT NOT NULL,
 model_id BIGINT NOT NULL,
    battle_model_id BIGINT NOT NULL,
 attribute BIGINT NOT NULL,
    hp BIGINT NOT NULL,
    attack BIGINT NOT NULL,
    defense BIGINT NOT NULL,
 money BIGINT NOT NULL,
    enabled BIGINT NOT NULL CHECK(enabled IN (0,1))) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE recovery_rules (path VARCHAR(512) PRIMARY KEY,
    kind TEXT NOT NULL,
    value LONGTEXT) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE resource_only_characters (id BIGINT PRIMARY KEY) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE skill_effects (id BIGINT PRIMARY KEY,
    em_cnattypeid BIGINT NOT NULL,
    em_cnat_pink BIGINT NOT NULL,
    em_cnat_countup BIGINT NOT NULL,
    em_cnat_ci BIGINT NOT NULL,
    em_cnat_red DOUBLE NOT NULL,
    em_cnat_blue DOUBLE NOT NULL,
    em_cnat_green DOUBLE NOT NULL,
    em_cnat_yellow DOUBLE NOT NULL,
    em_cnat_purple DOUBLE NOT NULL,
    em_cnat_leaderat DOUBLE NOT NULL,
    em_cnat_friendat DOUBLE NOT NULL,
    em_cnat_leaderdf DOUBLE NOT NULL,
    em_cnat_dropdaruma DOUBLE NOT NULL,
    em_cnat_dropitem DOUBLE NOT NULL,
    em_cnat_dropbox DOUBLE NOT NULL,
    em_cnat_bossget DOUBLE NOT NULL,
    em_cnat_cf DOUBLE NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE skill_types (type_index BIGINT PRIMARY KEY) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE skills (id BIGINT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    effect_id BIGINT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE special_effects (id BIGINT PRIMARY KEY,
    em_geo BIGINT NOT NULL,
    em_spattribute BIGINT NOT NULL,
    em_spaticonid BIGINT NOT NULL,
    em_spateffectid BIGINT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE special_types (type_index BIGINT PRIMARY KEY) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE specials (id BIGINT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    effect_id BIGINT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE stars (star_id BIGINT PRIMARY KEY,
    star_level BIGINT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE story_characters (id BIGINT PRIMARY KEY,
    name TEXT NOT NULL,
    model_id BIGINT NOT NULL,
    star_id BIGINT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE story_gift_definitions (adv_part_id BIGINT NOT NULL,
    event_type BIGINT NOT NULL,
    id BIGINT NOT NULL,
    evolveitem_id BIGINT NOT NULL,
    evolveitem_num BIGINT NOT NULL,
    evolveitem_icon BIGINT NOT NULL,
    ctgry_id BIGINT NOT NULL,
    price BIGINT NOT NULL,
    anitama BIGINT NOT NULL,
    title TEXT NOT NULL,
    msg TEXT NOT NULL,
    evolveitem_name TEXT NOT NULL,
    evolveitem_message TEXT NOT NULL, PRIMARY KEY (adv_part_id, event_type, id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE tutorial_selections (selection BIGINT PRIMARY KEY,
    character_id BIGINT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE tutorial_stories (selection BIGINT NOT NULL,
    adv_part_id BIGINT NOT NULL,
    area_id BIGINT NOT NULL,
    top_event_id BIGINT NOT NULL,
    start_event_id BIGINT NOT NULL,
    end_event_id BIGINT NOT NULL,
    home_event_id BIGINT NOT NULL, PRIMARY KEY (selection, adv_part_id, area_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE skill_type_labels (type_index BIGINT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE story_schedule (part_id BIGINT PRIMARY KEY, position BIGINT NOT NULL UNIQUE, payload LONGTEXT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE story_actors (id BIGINT PRIMARY KEY, payload LONGTEXT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE story_edits (id BIGINT PRIMARY KEY, revision BIGINT NOT NULL, payload LONGTEXT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE character_appearances (model_id BIGINT PRIMARY KEY,
    unlock_level INT NOT NULL CHECK(unlock_level > 0)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE battle_profiles (model_id BIGINT PRIMARY KEY,
    book_no BIGINT NOT NULL,
    name VARCHAR(255) NOT NULL,
    attribute INT NOT NULL CHECK(attribute BETWEEN 0 AND 4),
    hp BIGINT CHECK(hp > 0),
    attack BIGINT CHECK(attack > 0)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE evolution_routes (src_book BIGINT NOT NULL,
    src_model BIGINT NOT NULL, src_name VARCHAR(255) NOT NULL, src_stars INT NOT NULL,
    dst_book BIGINT NOT NULL, dst_model BIGINT NOT NULL, dst_name VARCHAR(255) NOT NULL,
    dst_stars INT NOT NULL, CHECK(dst_stars = src_stars + 1),
    PRIMARY KEY (src_book, src_model, src_name, src_stars, dst_book, dst_model, dst_name, dst_stars))
    ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE evolution_recipes (book_no BIGINT NOT NULL, model_id BIGINT NOT NULL,
    slot_no INT NOT NULL CHECK(slot_no > 0), material_id BIGINT NOT NULL, name VARCHAR(255) NOT NULL,
    PRIMARY KEY (book_no, model_id, slot_no)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE awakening_rules (identity_type VARCHAR(8) NOT NULL CHECK(identity_type IN ('model','book')),
    identity_id BIGINT NOT NULL, slot_no INT NOT NULL CHECK(slot_no BETWEEN 1 AND 3),
    skill_name VARCHAR(255) NOT NULL, unlock_level INT NOT NULL CHECK(unlock_level >= 0),
    PRIMARY KEY (identity_type, identity_id, slot_no)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE normal_campaign (area_id BIGINT PRIMARY KEY, position INT NOT NULL UNIQUE,
    stage_id BIGINT NOT NULL, stage_name VARCHAR(255) NOT NULL, area_name VARCHAR(255) NOT NULL,
    adv_part_id BIGINT NOT NULL, area_consumption INT NOT NULL, money BIGINT NOT NULL, exp BIGINT NOT NULL,
    bg_id INT NOT NULL, bgm_id INT NOT NULL, boss_bgm_id INT NOT NULL, game_time INT NOT NULL,
    prerequisites LONGTEXT NOT NULL, enemies LONGTEXT NOT NULL, drops LONGTEXT, options LONGTEXT NOT NULL)
    ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE quest_map_override (id INT PRIMARY KEY CHECK(id=1), map_data LONGTEXT NOT NULL,
    boards LONGTEXT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
