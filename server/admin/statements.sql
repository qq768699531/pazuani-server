-- name: begin_write
BEGIN IMMEDIATE
-- name: begin_read
BEGIN
-- name: list_characters
SELECT c.id, c.name, c.rarity, s.star_level, p.param,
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
-- name: update_character_name
UPDATE characters SET name = ?, rarity = ?, collection_no = ?, collection_visible = ? WHERE id = ?
-- name: temporary_collection_number
UPDATE characters SET collection_no = ? WHERE id = ?
-- name: update_character_parameters
UPDATE character_parameters SET param = ?, skill_1 = ?, skill_2 = ?, skill_3 = ?, skill_4 = ? WHERE id = ?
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
SELECT m.uid, m.subject, m.received_at, m.opened, r.money, r.anitama, r.claimed
FROM player_mail m LEFT JOIN mail_rewards r ON r.user_id = m.user_id AND r.uid = m.uid
WHERE m.user_id = ? ORDER BY m.received_at DESC, m.uid DESC LIMIT 100
-- name: player_draws
SELECT id, count FROM gacha_draws WHERE user_id = ? ORDER BY id DESC LIMIT 100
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
