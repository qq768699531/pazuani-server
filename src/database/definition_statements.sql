-- name: begin_read
START TRANSACTION

-- name: select_client_symbols
SELECT enum_name, value, symbol FROM client_symbols ORDER BY enum_name, value

-- name: insert_client_symbol
INSERT INTO client_symbols VALUES (?, ?, ?)

-- name: select_story_characters
SELECT id, name, model_id, star_id FROM story_characters ORDER BY id

-- name: upsert_story_character
INSERT INTO story_characters (id, name, model_id, star_id) VALUES (?, ?, ?, ?) ON DUPLICATE KEY UPDATE name=VALUES(name), model_id=VALUES(model_id), star_id=VALUES(star_id)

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

-- name: select_story_gift_definitions
SELECT adv_part_id, event_type, id, evolveitem_id, evolveitem_num, evolveitem_icon, ctgry_id, price, anitama, title, msg, evolveitem_name, evolveitem_message FROM story_gift_definitions ORDER BY adv_part_id, event_type, id

-- name: clear_story_gift_definitions
DELETE FROM story_gift_definitions

-- name: insert_story_gift_definition
INSERT INTO story_gift_definitions (adv_part_id, event_type, id, evolveitem_id, evolveitem_num, evolveitem_icon, ctgry_id, price, anitama, title, msg, evolveitem_name, evolveitem_message) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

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
SELECT c.id, c.name, m.model_id, c.star_id, m.awake_model_id, m.costume_model_id, c.collection_no
FROM characters c LEFT JOIN character_models m USING(id)
WHERE (?1 IS NULL OR c.id = ?1) ORDER BY c.id

-- name: select_parameters
SELECT p.id, named, em_attribute, em_race, em_crest, cost, em_cnt, em_maxlv, em_hpmini, em_hpmax, em_hpnow, em_hprate, em_atmini, em_atmax, em_atrate, em_remini, em_remax, em_rerate, em_darumadroprateid, em_itemdroprateid, em_money, em_exp, em_def, em_defrate, em_shadow, atk_effect, atk_num, anitama, anitama_awake, em_grace_max, awake_skill_change, grace_slot_get_list_id, em_race_name, has_description, c.id, c.name, m.model_id, c.star_id, c.collection_no, awake_hp_up, awake_atk_up, awake_rec_up, awake_sp_up, awake_lv, awake_lv_max, awake_cost, awake_sell, m.awake_model_id, special_id, skill_1, skill_2, skill_3, skill_4
FROM character_parameters p LEFT JOIN characters c USING(id)
LEFT JOIN character_models m USING(id) LEFT JOIN character_skills k USING(id)
WHERE (?1 IS NULL OR p.id = ?1) ORDER BY p.id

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
SELECT id, geo, attribute, icon_id, effect_id FROM character_special_overrides WHERE (?1 IS NULL OR id = ?1) ORDER BY id

-- name: select_local_skill_types
SELECT type_index FROM skill_types ORDER BY type_index

-- name: select_local_special_types
SELECT type_index FROM special_types ORDER BY type_index

-- name: has_model
SELECT 1 FROM character_models WHERE model_id = ? LIMIT 1

-- name: has_special
SELECT 1 FROM specials WHERE id = ?

-- name: update_character_special
UPDATE character_skills SET special_id = ? WHERE id = ?

-- name: insert_character
INSERT INTO characters VALUES (?, ?, ?, ?)

-- name: insert_character_model
INSERT INTO character_models VALUES (?, ?, ?, ?)

-- name: insert_character_skills
INSERT INTO character_skills VALUES (?, ?, ?, ?, ?, ?)

-- name: insert_parameter
INSERT INTO character_parameters VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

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
START TRANSACTION

-- name: update_local_ordinary_slots
UPDATE character_skills SET skill_1=?, skill_2=?, skill_3=?, skill_4=? WHERE id=?

-- name: appearance_levels
SELECT model_id, unlock_level FROM character_appearances

-- name: battle_profiles
SELECT model_id, book_no, name, attribute, hp, attack FROM battle_profiles

-- name: evolution_routes
SELECT src_book, src_model, src_name, src_stars, dst_book, dst_model, dst_name, dst_stars
FROM evolution_routes

-- name: evolution_recipes
SELECT book_no, model_id, slot_no, material_id, name FROM evolution_recipes
ORDER BY book_no, model_id, slot_no

-- name: awakening_rules
SELECT identity_type, identity_id, slot_no, skill_name, unlock_level FROM awakening_rules
