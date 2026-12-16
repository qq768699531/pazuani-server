-- name: begin_write
BEGIN IMMEDIATE
-- name: begin_read
BEGIN
-- name: list_characters
SELECT c.id, c.name, c.rarity, s.star_level, p.em_attribute,
       p.special_id, p.skill_1, p.skill_2, p.skill_3, p.skill_4,
       o.geo, o.attribute, o.icon_id, o.effect_id, c.collection_no, c.collection_visible
FROM characters c JOIN character_parameters p ON p.id = c.id
JOIN stars s ON s.rarity_id = c.rarity
LEFT JOIN character_special_overrides o ON o.id = c.id
WHERE (? = '' OR instr(lower(c.name), lower(?)) > 0 OR CAST(c.id AS TEXT) = ?)
ORDER BY c.id LIMIT ? OFFSET ?
-- name: count_characters
SELECT count(*) FROM characters
WHERE (? = '' OR instr(lower(name), lower(?)) > 0 OR CAST(id AS TEXT) = ?)
-- name: grace_capability
SELECT max_slots FROM character_grace_capabilities WHERE char_id=?
-- name: update_grace_capability
INSERT INTO character_grace_capabilities (char_id, max_slots) VALUES (?, ?)
ON CONFLICT(char_id) DO UPDATE SET max_slots=excluded.max_slots
-- name: delete_grace_capability
DELETE FROM character_grace_capabilities WHERE char_id=?
-- name: grace_capability_conflict
SELECT 1 FROM character_instances WHERE char_id=? AND COALESCE(json_extract(data, '$.grace_num'), 0)>? LIMIT 1
-- name: update_character_name
UPDATE characters SET name = ?, rarity = ?, collection_no = ?, collection_visible = ? WHERE id = ?
-- name: temporary_collection_number
UPDATE characters SET collection_no = ? WHERE id = ?
-- name: update_character_parameters
UPDATE character_parameters SET em_name = ?, em_attribute = ?, rarity_id = ?, skill_1 = ?, skill_2 = ?, skill_3 = ?, skill_4 = ? WHERE id = ?
-- name: update_special_override
INSERT INTO character_special_overrides (id, geo, attribute, icon_id, effect_id) VALUES (?, ?, ?, ?, ?)
ON CONFLICT(id) DO UPDATE SET geo=excluded.geo, attribute=excluded.attribute,
icon_id=excluded.icon_id, effect_id=excluded.effect_id
-- name: list_players
SELECT user_id, character_id FROM player_saves
WHERE (? = '' OR instr(lower(user_id), lower(?)) > 0)
ORDER BY user_id LIMIT ? OFFSET ?
-- name: count_players
SELECT count(*) FROM player_saves
WHERE (? = '' OR instr(lower(user_id), lower(?)) > 0)
-- name: player
SELECT user_id, character_id FROM player_saves WHERE user_id = ?
-- name: wallet
SELECT money, anitama FROM player_wallets WHERE user_id = ?
-- name: update_wallet
INSERT INTO player_wallets (user_id, money, anitama) VALUES (?, ?, ?)
ON CONFLICT(user_id) DO UPDATE SET money = excluded.money, anitama = excluded.anitama
-- name: player_items
SELECT item_id, name, num FROM player_items WHERE user_id = ? ORDER BY item_id LIMIT 200
-- name: update_player_item
UPDATE player_items SET num = ? WHERE user_id = ? AND item_id = ?
-- name: player_item
SELECT num FROM player_items WHERE user_id = ? AND item_id = ?
-- name: player_mail
SELECT m.uid, m.subject, m.received_at, m.opened, r.money, r.anitama, r.claimed, m.body, m.is_html
FROM player_mail m LEFT JOIN mail_rewards r ON r.user_id = m.user_id AND r.uid = m.uid
WHERE m.user_id = ? ORDER BY m.received_at DESC, m.uid DESC LIMIT 100
-- name: update_star
INSERT INTO stars (rarity_id, star_level) VALUES (?, ?)
ON CONFLICT(rarity_id) DO UPDATE SET star_level = excluded.star_level
-- name: list_stars
SELECT rarity_id, star_level FROM stars ORDER BY rarity_id
-- name: select_star
SELECT star_level FROM stars WHERE rarity_id = ?
-- name: update_skill_text
UPDATE skills SET name = ?, description = ? WHERE id = ?
-- name: update_special_text
UPDATE specials SET name = ?, description = ? WHERE id = ?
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
SELECT enabled, title, description, max_inventory FROM gacha_config WHERE id=1
-- name: update_gacha_config
UPDATE gacha_config SET enabled=?, title=?, description=?, max_inventory=? WHERE id=1
-- name: count_instances
SELECT COUNT(*) FROM character_instances WHERE user_id=?
-- name: list_instances
SELECT i.data, i.char_id, i.serial_no, c.name, p.em_maxlv, g.max_slots FROM character_instances i
LEFT JOIN characters c ON c.id=i.char_id LEFT JOIN character_parameters p ON p.id=i.char_id
LEFT JOIN character_grace_capabilities g ON g.char_id=i.char_id
WHERE i.user_id=? ORDER BY i.char_id,i.serial_no LIMIT ? OFFSET ?
-- name: instance
SELECT i.data, i.char_id, i.serial_no, c.name, p.em_maxlv, g.max_slots FROM character_instances i
LEFT JOIN characters c ON c.id=i.char_id LEFT JOIN character_parameters p ON p.id=i.char_id
LEFT JOIN character_grace_capabilities g ON g.char_id=i.char_id
WHERE i.user_id=? AND i.char_id=? AND i.serial_no=?
-- name: update_instance
UPDATE character_instances SET data=? WHERE user_id=? AND char_id=? AND serial_no=?
-- name: owned_choices
SELECT i.char_id, i.serial_no, c.name FROM character_instances i
LEFT JOIN characters c ON c.id=i.char_id WHERE i.user_id=? ORDER BY i.char_id,i.serial_no
