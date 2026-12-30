-- name: begin_write
START TRANSACTION

-- name: begin_read
START TRANSACTION

-- name: resource_models
SELECT DISTINCT model_id FROM character_models WHERE model_id BETWEEN 1 AND 2147483647

-- name: resource_specials
SELECT type_index + 1 FROM special_types WHERE type_index BETWEEN 0 AND 19

-- name: list_characters
WITH filtered AS (
SELECT c.id, c.name, c.star_id,
       COALESCE(CAST(JSON_EXTRACT(?6, CONCAT('$."', c.star_id, '"')) AS SIGNED), s.star_level) AS display_level, p.em_attribute,
       k.special_id, k.skill_1, k.skill_2, k.skill_3, k.skill_4,
       o.geo, o.attribute, o.icon_id, o.effect_id, c.collection_no, g.max_slots
FROM characters c JOIN character_parameters p ON p.id = c.id
JOIN character_skills k ON k.id = c.id
LEFT JOIN stars s ON s.star_id = c.star_id
LEFT JOIN character_special_overrides o ON o.id = c.id
LEFT JOIN character_grace_capabilities g ON g.char_id = c.id
WHERE (?1 = '' OR instr(lower(c.name), lower(?1)) > 0 OR CAST(c.id AS CHAR) = ?1 OR CAST(c.collection_no AS CHAR) = ?2)
AND c.id NOT IN (SELECT excluded_id FROM JSON_TABLE(?3, '$[*]' COLUMNS (excluded_id BIGINT PATH '$')) AS exclusions)
AND (?4 IS NULL OR p.em_attribute = ?4)
AND (?5 IS NULL OR COALESCE(CAST(JSON_EXTRACT(?6, CONCAT('$."', c.star_id, '"')) AS SIGNED), s.star_level) = ?5)
AND (?7 IS NULL OR c.id >= ?7) AND (?8 IS NULL OR c.id <= ?8)
AND (?9 IS NULL OR c.collection_no >= ?9) AND (?10 IS NULL OR c.collection_no <= ?10)
), numbered AS (
    SELECT filtered.*, ROW_NUMBER() OVER (ORDER BY
        CASE WHEN ?11='id' AND ?12=0 THEN id END ASC,
        CASE WHEN ?11='id' AND ?12=1 THEN id END DESC,
        CASE WHEN ?11='name' AND ?12=0 THEN LOWER(name) END ASC,
        CASE WHEN ?11='name' AND ?12=1 THEN LOWER(name) END DESC,
        CASE WHEN ?11='collection_no' AND ?12=0 THEN collection_no END ASC,
        CASE WHEN ?11='collection_no' AND ?12=1 THEN collection_no END DESC,
        CASE WHEN ?11='attribute' AND ?12=0 THEN em_attribute END ASC,
        CASE WHEN ?11='attribute' AND ?12=1 THEN em_attribute END DESC,
        CASE WHEN ?11='star_level' AND ?12=0 THEN display_level END ASC,
        CASE WHEN ?11='star_level' AND ?12=1 THEN display_level END DESC, id) AS row_no
    FROM filtered
)
SELECT total, id,name,star_id,display_level,em_attribute,special_id,skill_1,skill_2,skill_3,skill_4,
       geo,attribute,icon_id,effect_id,collection_no,max_slots
FROM (SELECT COUNT(*) AS total FROM filtered) totals
LEFT JOIN numbered ON row_no > ? AND row_no <= ?
ORDER BY row_no

-- name: orphaned_story_model
SELECT EXISTS(SELECT 1 FROM story_characters WHERE model_id=?)
   AND NOT EXISTS(SELECT 1 FROM character_models WHERE id<>? AND model_id=?)

-- name: affected_star_owners
SELECT COUNT(DISTINCT user_id) FROM character_instances WHERE char_id=?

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

-- name: list_players
WITH filtered AS (
SELECT user_id, character_id
FROM player_saves
WHERE (?1 = '' OR instr(lower(user_id), lower(?1)) > 0)
AND (?2 IS NULL OR character_id = ?2)
AND (?3 IS NULL OR character_id >= ?3) AND (?4 IS NULL OR character_id <= ?4)
), numbered AS (
    SELECT filtered.*, ROW_NUMBER() OVER (ORDER BY
        CASE WHEN ?5='user_id' AND ?6=0 THEN user_id END ASC,
        CASE WHEN ?5='user_id' AND ?6=1 THEN user_id END DESC,
        CASE WHEN ?5='character_id' AND ?6=0 THEN character_id END ASC,
        CASE WHEN ?5='character_id' AND ?6=1 THEN character_id END DESC, user_id) AS row_no
    FROM filtered
)
SELECT total, user_id,character_id
FROM (SELECT COUNT(*) AS total FROM filtered) totals
LEFT JOIN numbered ON row_no > ? AND row_no <= ?
ORDER BY row_no

-- name: player_items
SELECT i.item_id, COALESCE(m.name, i.name), i.num FROM player_items i
LEFT JOIN item_master m ON m.item_id=i.item_id AND m.use_item_id=i.use_item_id
WHERE i.user_id = ? ORDER BY i.item_id LIMIT 200

-- name: player_mail
SELECT m.uid, m.subject, m.body, m.received_at, m.is_html, m.opened, r.money, r.anitama, r.claimed, r.item_id, r.item_num
FROM player_mail m LEFT JOIN mail_rewards r ON r.user_id = m.user_id AND r.uid = m.uid
WHERE m.user_id = ? ORDER BY m.received_at DESC, m.uid DESC LIMIT 100

-- name: edit_mail
SELECT m.subject, m.body, m.received_at, m.is_html, m.opened, r.money, r.anitama, r.claimed, r.item_id, r.item_num
FROM player_mail m LEFT JOIN mail_rewards r ON r.user_id=m.user_id AND r.uid=m.uid WHERE m.user_id=? AND m.uid=?

-- name: count_instances
SELECT COUNT(*) FROM character_instances WHERE user_id=?

-- name: list_instances
SELECT i.char_id, i.serial_no, i.lv, i.exp, n.node, n.parent, n.field, n.kind, n.value,
       c.name, p.em_maxlv, g.max_slots
FROM (SELECT user_id, char_id, serial_no, lv, exp FROM character_instances
      WHERE user_id=? ORDER BY char_id,serial_no LIMIT ? OFFSET ?) i
LEFT JOIN character_instance_nodes n
    ON (n.user_id,n.char_id,n.serial_no) = (i.user_id,i.char_id,i.serial_no)
LEFT JOIN characters c ON c.id=i.char_id
LEFT JOIN character_parameters p ON p.id=c.id
LEFT JOIN character_grace_capabilities g ON g.char_id=c.id
ORDER BY i.char_id,i.serial_no,n.node

-- name: instance
SELECT lv, char_id, serial_no FROM character_instances
WHERE user_id=? AND char_id=? AND serial_no=?

-- name: owned_choices
SELECT i.char_id, i.serial_no, c.name
FROM character_instances i LEFT JOIN characters c ON c.id=i.char_id
WHERE i.user_id=? AND NOT EXISTS (
    SELECT 1 FROM stored_characters s
    WHERE (s.user_id,s.char_id,s.serial_no) = (i.user_id,i.char_id,i.serial_no))
ORDER BY i.char_id,i.serial_no

-- name: instance_definition
SELECT c.name, p.em_maxlv, g.max_slots FROM characters c
LEFT JOIN character_parameters p ON p.id=c.id
LEFT JOIN character_grace_capabilities g ON g.char_id=c.id
WHERE c.id=?

-- name: has_skill_type
SELECT 1 FROM skill_types WHERE type_index=?
