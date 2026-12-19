-- name: begin_read
BEGIN
-- name: set_application_id
PRAGMA application_id = 1348092994
-- name: set_schema_version
PRAGMA user_version = 7
-- name: create_client_symbols
CREATE TABLE client_symbols (enum_name TEXT NOT NULL, value INTEGER NOT NULL, symbol TEXT NOT NULL, PRIMARY KEY (enum_name, value)) WITHOUT ROWID
-- name: select_client_symbols
SELECT enum_name, value, symbol FROM client_symbols ORDER BY enum_name, value
-- name: insert_client_symbol
INSERT INTO client_symbols VALUES (?, ?, ?)
-- name: application_id
PRAGMA application_id
-- name: schema_version
PRAGMA user_version
-- name: integrity_check
PRAGMA quick_check
-- name: table_names
SELECT name FROM sqlite_master WHERE type = 'table'
-- name: create_characters
CREATE TABLE characters (id INTEGER PRIMARY KEY, name TEXT NOT NULL, model_id INTEGER NOT NULL, star_id INTEGER NOT NULL, awake_model_id INTEGER NOT NULL, collection_no INTEGER NOT NULL UNIQUE, collection_visible INTEGER NOT NULL CHECK(collection_visible IN (0, 1)))
-- name: create_character_parameters
CREATE TABLE character_parameters (id INTEGER PRIMARY KEY, named INTEGER NOT NULL, em_attribute INTEGER NOT NULL, em_race INTEGER NOT NULL, em_crest INTEGER NOT NULL, cost INTEGER NOT NULL, em_cnt INTEGER NOT NULL, em_maxlv INTEGER NOT NULL, em_hpmini INTEGER NOT NULL, em_hpmax INTEGER NOT NULL, em_hpnow INTEGER NOT NULL, em_hprate REAL NOT NULL, em_atmini INTEGER NOT NULL, em_atmax INTEGER NOT NULL, em_atrate REAL NOT NULL, em_remini INTEGER NOT NULL, em_remax INTEGER NOT NULL, em_rerate REAL NOT NULL, em_darumadroprateid INTEGER NOT NULL, em_itemdroprateid INTEGER NOT NULL, em_money INTEGER NOT NULL, em_exp INTEGER NOT NULL, em_def INTEGER NOT NULL, em_defrate REAL NOT NULL, em_shadow INTEGER NOT NULL, atk_effect INTEGER NOT NULL, atk_num INTEGER NOT NULL, anitama INTEGER NOT NULL, anitama_awake INTEGER NOT NULL, em_grace_max INTEGER NOT NULL, awake_skill_1 INTEGER NOT NULL, awake_skill_2 INTEGER NOT NULL, awake_skill_3 INTEGER NOT NULL, awake_skill_change INTEGER NOT NULL, costume_change_id INTEGER NOT NULL, grace_slot_get_list_id INTEGER NOT NULL, em_race_name TEXT NOT NULL, has_description INTEGER NOT NULL, em_id INTEGER NOT NULL, em_name TEXT NOT NULL, model_id INTEGER NOT NULL, star_id INTEGER NOT NULL, book_no INTEGER NOT NULL, awake_hp_up INTEGER NOT NULL, awake_atk_up INTEGER NOT NULL, awake_rec_up INTEGER NOT NULL, awake_sp_up INTEGER NOT NULL, awake_lv INTEGER NOT NULL, awake_lv_max INTEGER NOT NULL, awake_cost INTEGER NOT NULL, awake_sell INTEGER NOT NULL, awake_awake_model_id INTEGER NOT NULL, special_id INTEGER NOT NULL, skill_1 INTEGER NOT NULL, skill_2 INTEGER NOT NULL, skill_3 INTEGER NOT NULL, skill_4 INTEGER NOT NULL)
-- name: create_skills
CREATE TABLE skills (id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL, effect_id INTEGER NOT NULL)
-- name: create_skill_effects
CREATE TABLE skill_effects (id INTEGER PRIMARY KEY, em_cnattypeid INTEGER NOT NULL, em_cnat_pink INTEGER NOT NULL, em_cnat_countup INTEGER NOT NULL, em_cnat_ci INTEGER NOT NULL, em_cnat_red REAL NOT NULL, em_cnat_blue REAL NOT NULL, em_cnat_green REAL NOT NULL, em_cnat_yellow REAL NOT NULL, em_cnat_purple REAL NOT NULL, em_cnat_leaderat REAL NOT NULL, em_cnat_friendat REAL NOT NULL, em_cnat_leaderdf REAL NOT NULL, em_cnat_dropdaruma REAL NOT NULL, em_cnat_dropitem REAL NOT NULL, em_cnat_dropbox REAL NOT NULL, em_cnat_bossget REAL NOT NULL, em_cnat_cf REAL NOT NULL)
-- name: create_specials
CREATE TABLE specials (id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL, effect_id INTEGER NOT NULL)
-- name: create_special_effects
CREATE TABLE special_effects (id INTEGER PRIMARY KEY, em_geo INTEGER NOT NULL, em_spattribute INTEGER NOT NULL, em_spaticonid INTEGER NOT NULL, em_spateffectid INTEGER NOT NULL)
-- name: create_stars
CREATE TABLE stars (star_id INTEGER PRIMARY KEY, star_level INTEGER NOT NULL)
-- name: create_skill_types
CREATE TABLE skill_types (type_index INTEGER PRIMARY KEY)
-- name: create_special_types
CREATE TABLE special_types (type_index INTEGER PRIMARY KEY)
-- name: create_character_special_overrides
CREATE TABLE character_special_overrides (id INTEGER PRIMARY KEY, geo INTEGER, attribute INTEGER, icon_id INTEGER, effect_id INTEGER)
-- name: create_character_grace_capabilities
CREATE TABLE character_grace_capabilities (char_id INTEGER PRIMARY KEY, max_slots INTEGER NOT NULL CHECK(typeof(max_slots) = 'integer' AND max_slots BETWEEN 0 AND 2147483647))
-- name: create_story_characters
CREATE TABLE story_characters (id INTEGER PRIMARY KEY, name TEXT NOT NULL, model_id INTEGER NOT NULL, star_id INTEGER NOT NULL)
-- name: select_story_characters
SELECT id, name, model_id, star_id FROM story_characters ORDER BY id
-- name: upsert_story_character
INSERT INTO story_characters (id, name, model_id, star_id) VALUES (?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, model_id=excluded.model_id, star_id=excluded.star_id
-- name: create_tutorial_selections
CREATE TABLE tutorial_selections (selection INTEGER PRIMARY KEY, character_id INTEGER NOT NULL)
-- name: create_tutorial_stories
CREATE TABLE tutorial_stories (selection INTEGER NOT NULL, adv_part_id INTEGER NOT NULL, area_id INTEGER NOT NULL, top_event_id INTEGER NOT NULL, start_event_id INTEGER NOT NULL, end_event_id INTEGER NOT NULL, home_event_id INTEGER NOT NULL, PRIMARY KEY (selection, adv_part_id, area_id))
-- name: select_tutorial_selections
SELECT selection, character_id FROM tutorial_selections ORDER BY selection
-- name: select_tutorial_stories
SELECT selection, adv_part_id, area_id, top_event_id, start_event_id, end_event_id, home_event_id FROM tutorial_stories ORDER BY selection, adv_part_id, area_id
-- name: clear_tutorial_selections
DELETE FROM tutorial_selections
-- name: clear_tutorial_stories
DELETE FROM tutorial_stories
-- name: insert_tutorial_selection
INSERT INTO tutorial_selections (selection, character_id) VALUES (?, ?)
-- name: insert_tutorial_story
INSERT INTO tutorial_stories (selection, adv_part_id, area_id, top_event_id, start_event_id, end_event_id, home_event_id) VALUES (?, ?, ?, ?, ?, ?, ?)
-- name: create_story_gift_definitions
CREATE TABLE story_gift_definitions (adv_part_id INTEGER NOT NULL, event_type INTEGER NOT NULL, id INTEGER NOT NULL, evolveitem_id INTEGER NOT NULL, evolveitem_num INTEGER NOT NULL, evolveitem_icon INTEGER NOT NULL, ctgry_id INTEGER NOT NULL, price INTEGER NOT NULL, anitama INTEGER NOT NULL, title TEXT NOT NULL, msg TEXT NOT NULL, evolveitem_name TEXT NOT NULL, evolveitem_message TEXT NOT NULL, PRIMARY KEY (adv_part_id, event_type, id))
-- name: select_story_gift_definitions
SELECT adv_part_id, event_type, id, evolveitem_id, evolveitem_num, evolveitem_icon, ctgry_id, price, anitama, title, msg, evolveitem_name, evolveitem_message FROM story_gift_definitions ORDER BY adv_part_id, event_type, id
-- name: clear_story_gift_definitions
DELETE FROM story_gift_definitions
-- name: insert_story_gift_definition
INSERT INTO story_gift_definitions (adv_part_id, event_type, id, evolveitem_id, evolveitem_num, evolveitem_icon, ctgry_id, price, anitama, title, msg, evolveitem_name, evolveitem_message) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
-- name: create_commander_progression_rules
CREATE TABLE commander_progression_rules (path TEXT PRIMARY KEY, kind TEXT NOT NULL, value)
-- name: create_character_progression_rules
CREATE TABLE character_progression_rules (path TEXT PRIMARY KEY, kind TEXT NOT NULL, value)
-- name: create_character_synthesis_rules
CREATE TABLE character_synthesis_rules (path TEXT PRIMARY KEY, kind TEXT NOT NULL, value)
-- name: create_character_initial_values
CREATE TABLE character_initial_values (path TEXT PRIMARY KEY, kind TEXT NOT NULL, value)
-- name: create_recovery_rules
CREATE TABLE recovery_rules (path TEXT PRIMARY KEY, kind TEXT NOT NULL, value)
-- name: create_economy_rules
CREATE TABLE economy_rules (path TEXT PRIMARY KEY, kind TEXT NOT NULL, value)
-- name: create_boss_combat_rules
CREATE TABLE boss_combat_rules (path TEXT PRIMARY KEY, kind TEXT NOT NULL, value)
-- name: create_home_menu_rules
CREATE TABLE home_menu_rules (path TEXT PRIMARY KEY, kind TEXT NOT NULL, value)
-- name: select_commander_progression_rules
SELECT path, kind, value FROM commander_progression_rules
-- name: select_character_progression_rules
SELECT path, kind, value FROM character_progression_rules
-- name: select_character_synthesis_rules
SELECT path, kind, value FROM character_synthesis_rules
-- name: select_character_initial_values
SELECT path, kind, value FROM character_initial_values
-- name: select_recovery_rules
SELECT path, kind, value FROM recovery_rules
-- name: select_economy_rules
SELECT path, kind, value FROM economy_rules
-- name: select_boss_combat_rules
SELECT path, kind, value FROM boss_combat_rules
-- name: select_home_menu_rules
SELECT path, kind, value FROM home_menu_rules
-- name: clear_commander_progression_rules
DELETE FROM commander_progression_rules
-- name: clear_character_progression_rules
DELETE FROM character_progression_rules
-- name: clear_character_synthesis_rules
DELETE FROM character_synthesis_rules
-- name: clear_character_initial_values
DELETE FROM character_initial_values
-- name: clear_recovery_rules
DELETE FROM recovery_rules
-- name: clear_economy_rules
DELETE FROM economy_rules
-- name: clear_boss_combat_rules
DELETE FROM boss_combat_rules
-- name: clear_home_menu_rules
DELETE FROM home_menu_rules
-- name: insert_commander_progression_rules
INSERT INTO commander_progression_rules (path, kind, value) VALUES (?, ?, ?)
-- name: insert_character_progression_rules
INSERT INTO character_progression_rules (path, kind, value) VALUES (?, ?, ?)
-- name: insert_character_synthesis_rules
INSERT INTO character_synthesis_rules (path, kind, value) VALUES (?, ?, ?)
-- name: insert_character_initial_values
INSERT INTO character_initial_values (path, kind, value) VALUES (?, ?, ?)
-- name: insert_recovery_rules
INSERT INTO recovery_rules (path, kind, value) VALUES (?, ?, ?)
-- name: insert_economy_rules
INSERT INTO economy_rules (path, kind, value) VALUES (?, ?, ?)
-- name: insert_boss_combat_rules
INSERT INTO boss_combat_rules (path, kind, value) VALUES (?, ?, ?)
-- name: insert_home_menu_rules
INSERT INTO home_menu_rules (path, kind, value) VALUES (?, ?, ?)
-- name: select_characters
SELECT id, name, model_id, star_id, awake_model_id, collection_no, collection_visible FROM characters ORDER BY id
-- name: select_parameters
SELECT id, named, em_attribute, em_race, em_crest, cost, em_cnt, em_maxlv, em_hpmini, em_hpmax, em_hpnow, em_hprate, em_atmini, em_atmax, em_atrate, em_remini, em_remax, em_rerate, em_darumadroprateid, em_itemdroprateid, em_money, em_exp, em_def, em_defrate, em_shadow, atk_effect, atk_num, anitama, anitama_awake, em_grace_max, awake_skill_1, awake_skill_2, awake_skill_3, awake_skill_change, costume_change_id, grace_slot_get_list_id, em_race_name, has_description, em_id, em_name, model_id, star_id, book_no, awake_hp_up, awake_atk_up, awake_rec_up, awake_sp_up, awake_lv, awake_lv_max, awake_cost, awake_sell, awake_awake_model_id, special_id, skill_1, skill_2, skill_3, skill_4 FROM character_parameters ORDER BY id
-- name: select_skills
SELECT id, name, description, effect_id FROM skills ORDER BY id
-- name: select_skill_effects
SELECT id, em_cnattypeid, em_cnat_pink, em_cnat_countup, em_cnat_ci, em_cnat_red, em_cnat_blue, em_cnat_green, em_cnat_yellow, em_cnat_purple, em_cnat_leaderat, em_cnat_friendat, em_cnat_leaderdf, em_cnat_dropdaruma, em_cnat_dropitem, em_cnat_dropbox, em_cnat_bossget, em_cnat_cf FROM skill_effects ORDER BY id
-- name: select_specials
SELECT id, name, description, effect_id FROM specials ORDER BY id
-- name: select_special_effects
SELECT id, em_geo, em_spattribute, em_spaticonid, em_spateffectid FROM special_effects ORDER BY id
-- name: select_stars
SELECT star_id, star_level FROM stars ORDER BY star_id
-- name: select_skill_types
SELECT type_index FROM skill_types ORDER BY type_index
-- name: select_special_types
SELECT type_index FROM special_types ORDER BY type_index
-- name: select_character_special_overrides
SELECT id, geo, attribute, icon_id, effect_id FROM character_special_overrides ORDER BY id
-- name: select_local_skill_types
SELECT type_index FROM skill_types ORDER BY type_index
-- name: select_local_special_types
SELECT type_index FROM special_types ORDER BY type_index
-- name: has_model
SELECT 1 FROM characters WHERE model_id = ? LIMIT 1
-- name: has_special
SELECT 1 FROM specials WHERE id = ?
-- name: update_character_special
UPDATE character_parameters SET special_id = ? WHERE id = ?
-- name: insert_character
INSERT INTO characters VALUES (?, ?, ?, ?, ?, ?, ?)
-- name: insert_parameter
INSERT INTO character_parameters VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
-- name: insert_skill
INSERT INTO skills VALUES (?, ?, ?, ?)
-- name: insert_skill_effect
INSERT INTO skill_effects VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
-- name: insert_special
INSERT INTO specials VALUES (?, ?, ?, ?)
-- name: insert_special_effect
INSERT INTO special_effects VALUES (?, ?, ?, ?, ?)
-- name: insert_star
INSERT INTO stars VALUES (?, ?)
-- name: insert_character_special_override
INSERT INTO character_special_overrides VALUES (?, ?, ?, ?, ?)
-- name: insert_skill_type
INSERT INTO skill_types VALUES (?)
-- name: insert_special_type
INSERT INTO special_types VALUES (?)
-- name: begin_write
BEGIN IMMEDIATE
-- name: update_local_ordinary_slots
UPDATE character_parameters SET skill_1=?, skill_2=?, skill_3=?, skill_4=? WHERE id=?
-- name: create_gacha_config
CREATE TABLE gacha_config (id INTEGER PRIMARY KEY CHECK(id = 1), enabled INTEGER NOT NULL CHECK(enabled IN (0, 1)), title TEXT NOT NULL, description TEXT NOT NULL, max_inventory INTEGER NOT NULL CHECK(max_inventory BETWEEN 1 AND 2147483647))

-- name: initialize_gacha_config_default
INSERT INTO gacha_config VALUES (1, 1, 'ローカル無料テスト', '所持済み初期キャラのコピー', 2147483647)
-- name: atlas_tables
SELECT name FROM sqlite_master WHERE type='table' AND name IN ('monster_definitions','resource_only_characters')
-- name: atlas_create_monsters
CREATE TABLE IF NOT EXISTS monster_definitions (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, template_id INTEGER NOT NULL REFERENCES characters(id),
 model_id INTEGER NOT NULL, battle_model_id INTEGER NOT NULL,
 attribute INTEGER NOT NULL, hp INTEGER NOT NULL, attack INTEGER NOT NULL, defense INTEGER NOT NULL,
 money INTEGER NOT NULL, enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))
-- name: atlas_create_resources
CREATE TABLE IF NOT EXISTS resource_only_characters (id INTEGER PRIMARY KEY REFERENCES characters(id))
-- name: atlas_monsters
SELECT id,name,template_id,model_id,battle_model_id,attribute,hp,attack,defense,money,enabled
FROM monster_definitions ORDER BY id
-- name: atlas_resources
SELECT id FROM resource_only_characters ORDER BY id
-- name: atlas_save_monster
INSERT INTO monster_definitions VALUES (:id,:name,:template_id,:model_id,:battle_model_id,:attribute,:hp,:attack,:defense,:money,:enabled)
ON CONFLICT(id) DO UPDATE SET name=excluded.name,template_id=excluded.template_id,
 model_id=excluded.model_id,battle_model_id=excluded.battle_model_id,attribute=excluded.attribute,
 hp=excluded.hp,attack=excluded.attack,defense=excluded.defense,money=excluded.money,enabled=excluded.enabled
-- name: atlas_delete_monster
DELETE FROM monster_definitions WHERE id=?
-- name: atlas_archive
INSERT INTO resource_only_characters VALUES (?)
-- name: atlas_restore
DELETE FROM resource_only_characters WHERE id=?
-- name: atlas_model
SELECT model_id FROM characters WHERE id=?
-- name: atlas_begin_write
BEGIN IMMEDIATE
-- name: atlas_transfer_source
SELECT c.name, c.model_id, p.em_attribute, p.em_hpmini, p.em_atmini, p.em_def, p.em_money
FROM characters c JOIN character_parameters p ON p.id=c.id WHERE c.id=?
