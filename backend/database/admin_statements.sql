-- name: begin_write
BEGIN IMMEDIATE
-- name: begin_read
BEGIN
-- name: resource_models
SELECT DISTINCT model_id FROM characters WHERE model_id BETWEEN 1 AND 2147483647
-- name: resource_specials
SELECT type_index + 1 FROM special_types WHERE type_index BETWEEN 0 AND 19
-- name: list_characters
SELECT c.id, c.name, c.star_id,
       COALESCE(json_extract(?6, '$."' || c.star_id || '"'), s.star_level) AS display_level, p.em_attribute,
       p.special_id, p.skill_1, p.skill_2, p.skill_3, p.skill_4,
       o.geo, o.attribute, o.icon_id, o.effect_id, c.collection_no
{source}
ORDER BY {order}, c.id LIMIT ? OFFSET ?
-- name: count_characters
SELECT count(*) {source}
-- name: character_source
FROM characters c JOIN character_parameters p ON p.id = c.id
LEFT JOIN stars s ON s.star_id = c.star_id
LEFT JOIN character_special_overrides o ON o.id = c.id
WHERE (?1 = '' OR instr(lower(c.name), lower(?1)) > 0 OR CAST(c.id AS TEXT) = ?1 OR CAST(c.collection_no AS TEXT) = ?2)
AND c.id NOT IN (SELECT value FROM json_each(?3))
AND (?4 IS NULL OR p.em_attribute = ?4)
AND (?5 IS NULL OR COALESCE(json_extract(?6, '$."' || c.star_id || '"'), s.star_level) = ?5)
AND (?7 IS NULL OR c.id >= ?7) AND (?8 IS NULL OR c.id <= ?8)
AND (?9 IS NULL OR c.collection_no >= ?9) AND (?10 IS NULL OR c.collection_no <= ?10)
-- name: grace_capability
SELECT max_slots FROM character_grace_capabilities WHERE char_id=?
-- name: update_grace_capability
INSERT INTO character_grace_capabilities (char_id, max_slots) VALUES (?, ?)
ON CONFLICT(char_id) DO UPDATE SET max_slots=excluded.max_slots
-- name: delete_grace_capability
DELETE FROM character_grace_capabilities WHERE char_id=?
-- name: grace_capability_conflict
SELECT user_id, serial_no FROM character_instances WHERE char_id=?
-- name: update_character_name
UPDATE characters SET name = ?, star_id = ?, collection_no = ? WHERE id = ?
-- name: temporary_collection_number
UPDATE characters SET collection_no = ? WHERE id = ?
-- name: update_character_parameters
UPDATE character_parameters SET em_name = ?, em_attribute = ?, star_id = ?, em_grace_max = ?, skill_1 = ?, skill_2 = ?, skill_3 = ?, skill_4 = ? WHERE id = ?
-- name: update_character_statistics
UPDATE character_parameters SET em_hpmini=?, em_hpmax=?, em_atmini=?, em_atmax=?, em_remini=?, em_remax=?, em_maxlv=?, em_hprate=?, em_atrate=?, em_rerate=?, em_defrate=?, cost=?, em_hpnow=? WHERE id=?
-- name: update_character_model
UPDATE characters SET model_id=? WHERE id=?
-- name: update_character_initial_values
UPDATE character_parameters SET model_id=?, awake_hp_up=?, awake_atk_up=?, awake_rec_up=?, awake_lv=?, awake_cost=?, awake_lv_max=? WHERE id=?
-- name: orphaned_story_model
SELECT EXISTS(SELECT 1 FROM story_characters WHERE model_id=?)
   AND NOT EXISTS(SELECT 1 FROM characters WHERE id<>? AND model_id=?)
-- name: delete_skill_effect
DELETE FROM skill_effects WHERE id=?
-- name: update_skill_effect
UPDATE skill_effects SET em_cnattypeid=?, em_cnat_pink=?, em_cnat_countup=?, em_cnat_ci=?, em_cnat_red=?, em_cnat_blue=?, em_cnat_green=?, em_cnat_yellow=?, em_cnat_purple=?, em_cnat_leaderat=?, em_cnat_friendat=?, em_cnat_leaderdf=?, em_cnat_dropdaruma=?, em_cnat_dropitem=?, em_cnat_dropbox=?, em_cnat_bossget=?, em_cnat_cf=? WHERE id=?
-- name: update_special_effect
UPDATE special_effects SET em_geo=?, em_spattribute=?, em_spaticonid=?, em_spateffectid=? WHERE id=?
-- name: insert_character_copy
INSERT INTO characters VALUES (?, ?, ?, ?, ?, ?, 1)
-- name: insert_character_parameter_copy
INSERT INTO character_parameters VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
-- name: character_definition_references
SELECT EXISTS(SELECT 1 FROM tutorial_selections WHERE character_id = ?)
    OR EXISTS(SELECT 1 FROM character_parameters WHERE id <> ? AND costume_change_id = ?)
    OR (EXISTS(SELECT 1 FROM story_characters WHERE model_id = ?)
        AND NOT EXISTS(SELECT 1 FROM characters WHERE id <> ? AND model_id = ?))
-- name: any_player_character_history
SELECT EXISTS(SELECT 1 FROM player_saves)
    OR EXISTS(SELECT 1 FROM character_instances)
    OR EXISTS(SELECT 1 FROM character_instance_nodes)
    OR EXISTS(SELECT 1 FROM character_settings)
    OR EXISTS(SELECT 1 FROM character_formation_slots WHERE char_id IS NOT NULL)
    OR EXISTS(SELECT 1 FROM gacha_draws)
    OR EXISTS(SELECT 1 FROM gacha_result_nodes)
    OR EXISTS(SELECT 1 FROM starter_selections)
    OR EXISTS(SELECT 1 FROM tutorial_mission_enemies)
-- name: delete_character_definition
DELETE FROM characters WHERE id = ?
-- name: delete_character_parameter
DELETE FROM character_parameters WHERE id = ?
-- name: delete_character_override
DELETE FROM character_special_overrides WHERE id = ?
-- name: update_special_override
INSERT INTO character_special_overrides (id, geo, attribute, icon_id, effect_id) VALUES (?, ?, ?, ?, ?)
ON CONFLICT(id) DO UPDATE SET geo=excluded.geo, attribute=excluded.attribute,
icon_id=excluded.icon_id, effect_id=excluded.effect_id
-- name: list_players
SELECT user_id, character_id {source}
ORDER BY {order}, user_id LIMIT ? OFFSET ?
-- name: count_players
SELECT count(*) {source}
-- name: player_source
FROM player_saves
WHERE (?1 = '' OR instr(lower(user_id), lower(?1)) > 0)
AND (?2 IS NULL OR character_id = ?2)
AND (?3 IS NULL OR character_id >= ?3) AND (?4 IS NULL OR character_id <= ?4)
-- name: player
SELECT user_id, character_id FROM player_saves WHERE user_id = ?
-- name: wallet
SELECT money, anitama FROM player_wallets WHERE user_id = ?
-- name: update_wallet
INSERT INTO player_wallets (user_id, money, anitama) VALUES (?, ?, ?)
ON CONFLICT(user_id) DO UPDATE SET money = excluded.money, anitama = excluded.anitama
-- name: player_items
SELECT i.item_id, COALESCE(m.name, i.name), i.num FROM player_items i
LEFT JOIN item_master m ON m.item_id=i.item_id AND m.use_item_id=i.use_item_id
WHERE i.user_id = ? ORDER BY i.item_id LIMIT 200
-- name: update_player_item
UPDATE player_items SET num = ? WHERE user_id = ? AND item_id = ?
-- name: player_item
SELECT num FROM player_items WHERE user_id = ? AND item_id = ?
-- name: player_mail
SELECT m.uid, m.subject, m.received_at, m.opened, r.money, r.anitama, r.claimed, m.body, m.is_html
FROM player_mail m LEFT JOIN mail_rewards r ON r.user_id = m.user_id AND r.uid = m.uid
WHERE m.user_id = ? ORDER BY m.received_at DESC, m.uid DESC LIMIT 100
-- name: update_skill_text
UPDATE skills SET name = ?, description = ? WHERE id = ?
-- name: update_special_text
UPDATE specials SET name = ?, description = ? WHERE id = ?
-- name: delete_special_effect
DELETE FROM special_effects WHERE id=?
-- name: skill_references
SELECT EXISTS(SELECT 1 FROM character_parameters
WHERE special_id = ? OR skill_1 = ? OR skill_2 = ? OR skill_3 = ? OR skill_4 = ?
OR awake_skill_change = ?)
-- name: delete_skill
DELETE FROM skills WHERE id = ?
-- name: delete_special
DELETE FROM specials WHERE id = ?
-- name: mail_draft
SELECT subject, body, money, anitama, revision FROM admin_mail_drafts WHERE user_id = ?
-- name: update_mail_draft
INSERT INTO admin_mail_drafts (user_id, subject, body, money, anitama, revision) VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT(user_id) DO UPDATE SET subject=excluded.subject, body=excluded.body,
money=excluded.money, anitama=excluded.anitama, revision=excluded.revision
-- name: player_preferences
SELECT awake_picture, rem_gacha, rem_gacha_10, rem_gacha_boss, rem_battle, rem_friend, rem_help, rem_evo FROM player_preferences WHERE user_id = ?
-- name: update_preferences
INSERT INTO player_preferences VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(user_id) DO UPDATE SET awake_picture=excluded.awake_picture, rem_gacha=excluded.rem_gacha,
rem_gacha_10=excluded.rem_gacha_10, rem_gacha_boss=excluded.rem_gacha_boss, rem_battle=excluded.rem_battle,
rem_friend=excluded.rem_friend, rem_help=excluded.rem_help, rem_evo=excluded.rem_evo
-- name: player_restaurant
SELECT manpuku_rate, last_home_at, last_exit_at, realtime_countdown_end FROM restaurant_state WHERE user_id = ?
-- name: update_restaurant
UPDATE restaurant_state SET manpuku_rate = ?, realtime_countdown_end = ? WHERE user_id = ?
-- name: update_recovery
UPDATE player_recovery SET stamina = ?, bp = ?, stamina_anchor = ?, bp_anchor = ?, stamina_max = ? WHERE user_id = ?
-- name: edit_mail
SELECT m.subject, m.body, m.received_at, m.is_html, m.opened, r.money, r.anitama, r.claimed
FROM player_mail m LEFT JOIN mail_rewards r ON r.user_id=m.user_id AND r.uid=m.uid WHERE m.user_id=? AND m.uid=?
-- name: update_mail_content
UPDATE player_mail SET subject=?, body=?, received_at=?, is_html=?, opened=? WHERE user_id=? AND uid=?
-- name: update_mail_reward
UPDATE mail_rewards SET money=?, anitama=? WHERE user_id=? AND uid=? AND claimed=0
-- name: gacha_config
SELECT title, description, starts_at, ends_at, enabled FROM draw_pool_config WHERE kind=?
-- name: update_gacha_config
UPDATE draw_pool_config SET title=?, description=?, starts_at=?, ends_at=?, enabled=? WHERE kind=?
-- name: count_instances
SELECT COUNT(*) FROM character_instances WHERE user_id=?
-- name: list_instances
SELECT i.lv, i.char_id, i.serial_no, c.name, p.em_maxlv, g.max_slots FROM character_instances i
LEFT JOIN characters c ON c.id=i.char_id LEFT JOIN character_parameters p ON p.id=i.char_id
LEFT JOIN character_grace_capabilities g ON g.char_id=i.char_id
WHERE i.user_id=? ORDER BY i.char_id,i.serial_no LIMIT ? OFFSET ?
-- name: instance
SELECT i.lv, i.char_id, i.serial_no, c.name, p.em_maxlv, g.max_slots FROM character_instances i
LEFT JOIN characters c ON c.id=i.char_id LEFT JOIN character_parameters p ON p.id=i.char_id
LEFT JOIN character_grace_capabilities g ON g.char_id=i.char_id
WHERE i.user_id=? AND i.char_id=? AND i.serial_no=?
-- name: owned_choices
SELECT i.char_id, i.serial_no, c.name FROM character_instances i
LEFT JOIN characters c ON c.id=i.char_id WHERE i.user_id=? ORDER BY i.char_id,i.serial_no
