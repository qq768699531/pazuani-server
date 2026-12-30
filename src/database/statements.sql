-- name: _require_save_01
SELECT 1 FROM player_saves WHERE user_id = ?

-- name: begin_write_transaction
START TRANSACTION

-- name: initialize_preferences_01
CREATE TABLE IF NOT EXISTS player_preferences (user_id VARCHAR(256) PRIMARY KEY,
    awake_picture BIGINT NOT NULL DEFAULT 0,
    rem_gacha BIGINT NOT NULL DEFAULT 0,
    rem_gacha_10 BIGINT NOT NULL DEFAULT 0,
    rem_gacha_boss BIGINT NOT NULL DEFAULT 0,
    rem_battle BIGINT NOT NULL DEFAULT 0,
    rem_friend BIGINT NOT NULL DEFAULT 0,
    rem_help BIGINT NOT NULL DEFAULT 0,
    rem_evo BIGINT NOT NULL DEFAULT 0) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: read_preferences_01
SELECT COALESCE(p.awake_picture, 0), COALESCE(p.rem_gacha, 0), COALESCE(p.rem_gacha_10, 0), COALESCE(p.rem_gacha_boss, 0), COALESCE(p.rem_battle, 0), COALESCE(p.rem_friend, 0), COALESCE(p.rem_help, 0), COALESCE(p.rem_evo, 0) FROM player_saves s LEFT JOIN player_preferences p ON p.user_id = s.user_id WHERE s.user_id = ?

-- name: update_picture_preference_01
INSERT INTO player_preferences (user_id, awake_picture) VALUES (?, ?) ON DUPLICATE KEY UPDATE awake_picture = VALUES(awake_picture)

-- name: update_remote_preferences_01
INSERT INTO player_preferences (user_id, rem_gacha, rem_gacha_10, rem_gacha_boss, rem_battle, rem_friend, rem_help, rem_evo) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON DUPLICATE KEY UPDATE rem_gacha = VALUES(rem_gacha), rem_gacha_10 = VALUES(rem_gacha_10), rem_gacha_boss = VALUES(rem_gacha_boss), rem_battle = VALUES(rem_battle), rem_friend = VALUES(rem_friend), rem_help = VALUES(rem_help), rem_evo = VALUES(rem_evo)

-- name: initialize_wallets_01
CREATE TABLE IF NOT EXISTS player_wallets (user_id VARCHAR(256) PRIMARY KEY,
    money BIGINT NOT NULL CHECK(money BETWEEN 0 AND 2147483647),
    anitama BIGINT NOT NULL CHECK(anitama BETWEEN 0 AND 2147483647)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: read_wallet_balance_01
SELECT COALESCE(w.money, 0), COALESCE(w.anitama, 0) FROM player_saves s LEFT JOIN player_wallets w ON w.user_id = s.user_id WHERE s.user_id = ?

-- name: initialize_recovery_01
CREATE TABLE IF NOT EXISTS player_recovery (user_id VARCHAR(256) PRIMARY KEY,
    stamina BIGINT NOT NULL CHECK(stamina >= 0),
    stamina_anchor BIGINT NOT NULL,
    bp BIGINT NOT NULL CHECK(bp >= 0),
    bp_anchor BIGINT NOT NULL,
    stamina_max BIGINT NOT NULL,
    stamina_interval BIGINT NOT NULL,
    bp_max BIGINT NOT NULL,
    bp_interval BIGINT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: recoverytransaction_initial_bp_01
SELECT COALESCE(b.remaining, 1) FROM player_saves s JOIN tutorial_completed t ON t.user_id = s.user_id LEFT JOIN tutorial_bp b ON b.user_id = s.user_id WHERE s.user_id = ?

-- name: recoverytransaction_read_01
SELECT stamina, stamina_anchor, bp, bp_anchor, stamina_max, stamina_interval, bp_max, bp_interval FROM player_recovery WHERE user_id = ?

-- name: recoverytransaction_save_01
INSERT INTO player_recovery VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON DUPLICATE KEY UPDATE stamina=VALUES(stamina), stamina_anchor=VALUES(stamina_anchor), bp=VALUES(bp), bp_anchor=VALUES(bp_anchor)

-- name: recoverytransaction_increase_stamina_cap
UPDATE player_recovery SET stamina_max = ? WHERE user_id = ? AND stamina_max = ? AND stamina_interval = ? AND bp_max = ? AND bp_interval = ?

-- name: initialize_gacha_01
CREATE TABLE IF NOT EXISTS gacha_draws (id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id VARCHAR(256) NOT NULL,
    request_id VARCHAR(256),
    count BIGINT NOT NULL, UNIQUE(user_id, request_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_gacha_result_nodes
CREATE TABLE IF NOT EXISTS gacha_result_nodes (
    draw_id BIGINT NOT NULL,
    node BIGINT NOT NULL,
    parent BIGINT,
    field TEXT,
    kind VARCHAR(96) NOT NULL,
    value MEDIUMTEXT,
    PRIMARY KEY (draw_id, node)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: insert_gacha_result_node
INSERT INTO gacha_result_nodes VALUES (?, ?, ?, ?, ?, ?)

-- name: select_gacha_result_nodes
SELECT node, parent, field, kind, value FROM gacha_result_nodes WHERE draw_id = ? ORDER BY node

-- name: delete_save_gacha_result_nodes
DELETE FROM gacha_result_nodes WHERE draw_id IN (SELECT id FROM gacha_draws WHERE user_id = ?)

-- name: create_boss_offer
CREATE TABLE IF NOT EXISTS boss_offer (
    id INTEGER PRIMARY KEY CHECK(id=1),
    price INTEGER CHECK(price BETWEEN 0 AND 2147483647),
    stock INTEGER CHECK(stock BETWEEN 0 AND 2147483647)) ENGINE=InnoDB

-- name: boss_offer
SELECT price,stock FROM boss_offer WHERE id=1

-- name: clear_boss_offer
DELETE FROM boss_offer WHERE id=1

-- name: insert_boss_offer
INSERT INTO boss_offer(id,price,stock) VALUES(1,?,?)

-- name: create_draw_config
CREATE TABLE IF NOT EXISTS draw_pool_config (
    sequence_no BIGINT AUTO_INCREMENT UNIQUE,
    kind VARCHAR(96) PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    starts_at BIGINT,
    ends_at BIGINT,
    enabled BIGINT NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
    CHECK (starts_at < ends_at)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: create_daily_draw_limits
CREATE TABLE IF NOT EXISTS daily_draw_limits (
    kind VARCHAR(96) PRIMARY KEY,
    free_singles BIGINT NOT NULL CHECK(free_singles BETWEEN 0 AND 2147483647)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: clear_daily_draw_limit
DELETE FROM daily_draw_limits WHERE kind=?

-- name: daily_draw_limit
SELECT free_singles FROM daily_draw_limits WHERE kind=?

-- name: set_daily_draw_limit
INSERT INTO daily_draw_limits(kind,free_singles) VALUES (?,?)
ON DUPLICATE KEY UPDATE free_singles=VALUES(free_singles)

-- name: seed_friend_config
INSERT IGNORE INTO draw_pool_config(kind, enabled, title, description)
SELECT 'friend', 0,
       CASE title WHEN 'ローカル無料テスト' THEN '無料テスト' ELSE title END,
       CASE description WHEN '所持済み初期キャラのコピー' THEN '対象の武将から抽選' ELSE description END
FROM gacha_config WHERE id=1

-- name: seed_extra_tab
INSERT IGNORE INTO draw_pool_config(kind, title, description, enabled) VALUES (?, ?, '対象の武将から抽選', 0)

-- name: seed_draw_config
INSERT IGNORE INTO draw_pool_config(kind, title, description, enabled) VALUES (?, ?, ?, 0)

-- name: close_empty_draw_pools
UPDATE draw_pool_config SET enabled=0
WHERE enabled=1 AND NOT EXISTS (
    SELECT 1 FROM draw_members e
    WHERE e.kind=CASE draw_pool_config.kind WHEN 'rare_10' THEN 'rare' ELSE draw_pool_config.kind END
)

-- name: draw_config
SELECT title, description, starts_at, ends_at, enabled FROM draw_pool_config WHERE kind=?

-- name: _starter_character_01
SELECT character_id FROM player_saves WHERE user_id = ?

-- name: grant_character_star
SELECT star_id FROM characters WHERE id=?

-- name: _add_character_01
INSERT INTO character_instances (user_id, char_id, serial_no, lv, exp) VALUES (?, ?, ?, ?, ?)

-- name: initialize_character_settings
CREATE TABLE IF NOT EXISTS character_settings (user_id VARCHAR(256) NOT NULL,
    char_id BIGINT NOT NULL CHECK(char_id BETWEEN 0 AND 2147483647),
    auto_sell BIGINT NOT NULL DEFAULT 0 CHECK(auto_sell IN (0, 1)),
    auto_awake BIGINT NOT NULL DEFAULT 0 CHECK(auto_awake IN (0, 1)),
    is_high_resolution BIGINT NOT NULL DEFAULT 0 CHECK(is_high_resolution IN (0, 1)), PRIMARY KEY(user_id, char_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: read_character_settings
SELECT s.character_id, EXISTS(SELECT 1 FROM starter_selections t WHERE t.user_id = s.user_id), EXISTS(SELECT 1 FROM draw_serials i WHERE i.user_id = s.user_id AND i.char_id = s.character_id), EXISTS(SELECT 1 FROM character_instances i WHERE i.user_id = s.user_id AND i.char_id = ? AND i.serial_no = ?), COALESCE(c.auto_sell, 0), COALESCE(c.auto_awake, 0), COALESCE(c.is_high_resolution, 0), COALESCE(r.manpuku_rate, 0), f.char_id, f.serial_no FROM player_saves s LEFT JOIN character_formation_slots f ON f.user_id = s.user_id AND f.tbl_id = 0 AND f.position = 0 LEFT JOIN character_settings c ON c.user_id = s.user_id AND c.char_id = ? LEFT JOIN restaurant_state r ON r.user_id = s.user_id WHERE s.user_id = ?

-- name: evolution_candidates
SELECT DISTINCT i.char_id FROM character_instances i
WHERE i.user_id = ? AND NOT EXISTS (
    SELECT 1 FROM stored_characters s
    WHERE (s.user_id,s.char_id,s.serial_no)=(i.user_id,i.char_id,i.serial_no))

-- name: update_character_settings
INSERT INTO character_settings (user_id, char_id, auto_sell, auto_awake) VALUES (?, ?, ?, ?) ON DUPLICATE KEY UPDATE auto_sell = VALUES(auto_sell), auto_awake = VALUES(auto_awake)

-- name: gachatransaction_previous_draw_01
SELECT count, id FROM gacha_draws WHERE user_id = ? AND request_id = ?

-- name: draw_character_settings
SELECT auto_sell, auto_awake FROM character_settings WHERE user_id = ? AND char_id = ?

-- name: draw_awakening_targets
SELECT i.serial_no FROM character_instances i
WHERE i.user_id = ? AND i.char_id = ? AND i.serial_no < ?
AND NOT EXISTS (SELECT 1 FROM stored_characters r WHERE (r.user_id,r.char_id,r.serial_no) =
    (i.user_id,i.char_id,i.serial_no))
ORDER BY i.serial_no

-- name: gachatransaction_first_owned_character_01
SELECT serial_no FROM character_instances WHERE user_id = ? AND char_id = ? ORDER BY serial_no LIMIT 1

-- name: gachatransaction_inventory_capacity_01
SELECT COUNT(*), MAX(CASE WHEN char_id = ?1 THEN serial_no END),
    (SELECT last_serial FROM draw_serials WHERE user_id = ?2 AND char_id = ?1)
FROM character_instances WHERE user_id = ?2

-- name: initialize_draw_serials
CREATE TABLE IF NOT EXISTS draw_serials (
    user_id VARCHAR(256) NOT NULL,
    char_id BIGINT NOT NULL,
    last_serial BIGINT NOT NULL,
    PRIMARY KEY(user_id, char_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: remember_draw_serial
INSERT INTO draw_serials VALUES (?, ?, ?)
ON DUPLICATE KEY UPDATE last_serial = GREATEST(last_serial, VALUES(last_serial))

-- name: delete_save_draw_serials
DELETE FROM draw_serials WHERE user_id = ?

-- name: collection_owned
SELECT DISTINCT char_id FROM character_instances WHERE user_id = ?

-- name: initialize_character_encounters
CREATE TABLE IF NOT EXISTS character_encounters (
    user_id VARCHAR(256) NOT NULL,
    char_id BIGINT NOT NULL, PRIMARY KEY(user_id, char_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: record_character_encounter
INSERT IGNORE INTO character_encounters VALUES (?, ?)

-- name: delete_save_character_encounters
DELETE FROM character_encounters WHERE user_id = ?

-- name: collection_history
SELECT char_id FROM draw_serials WHERE user_id = ?1
UNION SELECT char_id FROM character_encounters WHERE user_id = ?1

-- name: gachatransaction_record_draw_01
INSERT INTO gacha_draws (user_id, request_id, count) VALUES (?, ?, ?)

-- name: initialize_evolution_inventory_01
CREATE TABLE IF NOT EXISTS evolution_items (user_id VARCHAR(256) NOT NULL,
    evo_item_id BIGINT NOT NULL CHECK(evo_item_id BETWEEN 0 AND 2147483647),
    evo_item_num BIGINT NOT NULL CHECK(evo_item_num BETWEEN 0 AND 2147483647),
    entry_date BIGINT NOT NULL CHECK(entry_date BETWEEN -2147483648 AND 2147483647),
    ctgry_id BIGINT NOT NULL CHECK(ctgry_id BETWEEN -2147483648 AND 2147483647),
    icon_id BIGINT NOT NULL CHECK(icon_id BETWEEN -2147483648 AND 2147483647),
    price BIGINT NOT NULL CHECK(price BETWEEN 0 AND 2147483647),
    anitama BIGINT NOT NULL CHECK(anitama BETWEEN 0 AND 2147483647),
    evolveitem_name TEXT NOT NULL,
    evolveitem_message TEXT NOT NULL,
    got_flag BIGINT NOT NULL CHECK(got_flag IN (0, 1)), PRIMARY KEY(user_id, evo_item_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_story_gifts_01
CREATE TABLE IF NOT EXISTS story_gift_claims (user_id VARCHAR(256) NOT NULL,
    adv_part_id BIGINT NOT NULL,
    event_type BIGINT NOT NULL,
    gift_id BIGINT NOT NULL,
    gift_hash TEXT NOT NULL, PRIMARY KEY(user_id, adv_part_id, event_type, gift_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: inventorytransaction_evolution_items_01
SELECT evo_item_id, evo_item_num, entry_date, ctgry_id, icon_id, price, anitama, evolveitem_name, evolveitem_message, got_flag FROM evolution_items WHERE user_id = ? ORDER BY evo_item_id

-- name: inventorytransaction_evolution_item_sale_data_01
SELECT evo_item_num, price, anitama FROM evolution_items WHERE user_id = ? AND evo_item_id = ?

-- name: inventorytransaction_ensure_wallet_01
INSERT IGNORE INTO player_wallets (user_id, money, anitama) VALUES (?, 0, 0)

-- name: inventorytransaction_wallet_balance_01
SELECT money, anitama FROM player_wallets WHERE user_id = ?

-- name: inventorytransaction_create_wallet_01
INSERT INTO player_wallets (user_id, money, anitama) VALUES (?, ?, ?)

-- name: inventorytransaction_deduct_evolution_items_01
UPDATE evolution_items SET evo_item_num = evo_item_num - ? WHERE user_id = ? AND evo_item_id = ?

-- name: inventorytransaction_update_wallet_balance_01
UPDATE player_wallets SET money = ?, anitama = ? WHERE user_id = ?

-- name: inventorytransaction_remove_wallet_01
DELETE FROM player_wallets WHERE user_id = ?

-- name: inventorytransaction_story_gift_claims_01
SELECT gift_id, gift_hash FROM story_gift_claims WHERE user_id = ? AND adv_part_id = ? AND event_type = ?

-- name: inventorytransaction_story_gift_claim_01
SELECT gift_hash FROM story_gift_claims WHERE user_id = ? AND adv_part_id = ? AND event_type = ? AND gift_id = ?

-- name: inventorytransaction_evolution_item_details_01
SELECT evo_item_num, ctgry_id, icon_id, price, anitama, evolveitem_name, evolveitem_message FROM evolution_items WHERE user_id = ? AND evo_item_id = ?

-- name: inventorytransaction_set_gift_item_count_01
UPDATE evolution_items SET evo_item_num = ?, got_flag = 1 WHERE user_id = ? AND evo_item_id = ?

-- name: inventorytransaction_add_gift_item_01
INSERT INTO evolution_items VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)

-- name: inventorytransaction_record_story_gift_claim_01
INSERT INTO story_gift_claims VALUES (?, ?, ?, ?, ?)

-- name: inventory_transaction_01
START TRANSACTION

-- name: initialize_mail_rewards_01
CREATE TABLE IF NOT EXISTS mail_rewards (user_id VARCHAR(256) NOT NULL,
    uid VARCHAR(256) NOT NULL,
    money BIGINT NOT NULL CHECK(money BETWEEN 0 AND 2147483647),
    anitama BIGINT NOT NULL CHECK(anitama BETWEEN 0 AND 2147483647),
    item_id BIGINT DEFAULT NULL,
    item_num BIGINT NOT NULL DEFAULT 0,
    CHECK ((item_id IS NULL AND item_num=0) OR
           (item_id IS NOT NULL AND item_id BETWEEN 0 AND 2147483647 AND item_num BETWEEN 1 AND 2147483647)),
    claimed BIGINT NOT NULL CHECK(claimed IN (0, 1)), PRIMARY KEY (user_id, uid)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: mailtransaction_delivered_mail_01
SELECT m.subject, m.body, m.received_at, m.is_html, r.money, r.anitama, r.item_id, r.item_num FROM player_mail m LEFT JOIN mail_rewards r ON r.user_id = m.user_id AND r.uid = m.uid WHERE m.user_id = ? AND m.uid = ?

-- name: mail_expire
DELETE m, r, a FROM player_mail m
LEFT JOIN mail_rewards r ON r.user_id=m.user_id AND r.uid=m.uid
LEFT JOIN activity_progress a ON a.user_id=m.user_id AND a.metric=CONCAT('mail.character.',m.uid)
WHERE m.user_id=? AND m.uid=?

-- name: mailtransaction_deliver_mail_01
INSERT INTO player_mail (user_id, uid, subject, body, received_at, is_html, opened) VALUES (?, ?, ?, ?, ?, ?, 0)

-- name: mailtransaction_add_mail_reward_01
SELECT 1 FROM player_mail WHERE user_id = ? AND uid = ?

-- name: mailtransaction_add_mail_reward_02
INSERT INTO mail_rewards (user_id, uid, money, anitama, item_id, item_num, claimed) VALUES (?, ?, ?, ?, ?, ?, 0)

-- name: mailtransaction_mark_rewards_claimed_01
UPDATE mail_rewards SET claimed = 1 WHERE user_id = ? AND uid = ?

-- name: mailtransaction_unread_count_01
SELECT count(m.uid) FROM player_saves s LEFT JOIN player_mail m ON m.user_id = s.user_id AND m.opened = 0 WHERE s.user_id = ? GROUP BY s.user_id

-- name: mailtransaction_mail_counts_01
SELECT count(*), count(CASE WHEN opened = 0 THEN 1 END) FROM player_mail WHERE user_id = ?

-- name: mailtransaction_mail_page_01
SELECT opened, received_at, subject, uid FROM player_mail WHERE user_id = ? ORDER BY received_at DESC, uid DESC LIMIT ? OFFSET ?

-- name: mailtransaction_mail_content_01
SELECT subject, body, is_html FROM player_mail WHERE user_id = ? AND uid = ?

-- name: mailtransaction_mark_mail_opened_01
UPDATE player_mail SET opened = 1 WHERE user_id = ? AND uid = ?

-- name: mailtransaction_mark_all_mail_opened_01
UPDATE player_mail m LEFT JOIN mail_rewards r ON r.user_id=m.user_id AND r.uid=m.uid
SET m.opened=1 WHERE m.user_id=? AND m.opened=0 AND (r.uid IS NULL OR r.claimed=1)

-- name: initialize_restaurant_01
CREATE TABLE IF NOT EXISTS restaurant_state (
    user_id VARCHAR(256) PRIMARY KEY,
    manpuku_rate DOUBLE NOT NULL DEFAULT 0
        CHECK(manpuku_rate BETWEEN 0 AND 1),
    last_home_at TEXT,
    last_exit_at TEXT,
    realtime_countdown_end BIGINT NOT NULL DEFAULT 0
        CHECK(realtime_countdown_end IN (0, 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: restaurant_edit_metrics
SELECT metric, value FROM activity_progress WHERE user_id = ?
AND metric IN ('meal.day','meal.decay_through','meal.paid','meal.leader','meal.serial','meal.inside')
ORDER BY metric

-- name: restaurant_edit_state
UPDATE restaurant_state SET manpuku_rate = ?, realtime_countdown_end = ? WHERE user_id = ?

-- name: restauranttransaction_state_01
SELECT manpuku_rate, last_home_at, last_exit_at, realtime_countdown_end FROM restaurant_state WHERE user_id = ?

-- name: restauranttransaction_restaurant_details_01
SELECT f.char_id, f.serial_no, COALESCE(r.manpuku_rate, 0)
FROM character_formation_slots f
JOIN character_instances i ON i.user_id=f.user_id AND i.char_id=f.char_id AND i.serial_no=f.serial_no
LEFT JOIN restaurant_state r ON r.user_id=f.user_id
WHERE f.user_id=? AND f.tbl_id=0 AND f.position=0

-- name: restauranttransaction_restaurant_fullness_01
SELECT COALESCE(r.manpuku_rate, 0)
FROM character_formation_slots f
JOIN character_instances i ON i.user_id=f.user_id AND i.char_id=f.char_id AND i.serial_no=f.serial_no
LEFT JOIN restaurant_state r ON r.user_id=f.user_id
WHERE f.user_id=? AND f.tbl_id=0 AND f.position=0

-- name: restauranttransaction_spend_money_01
UPDATE player_wallets SET money = money - ? WHERE user_id = ? AND money >= ?

-- name: restauranttransaction_consume_item_01
UPDATE player_items SET num = num - 1 WHERE user_id = ? AND item_id = ? AND num >= 1

-- name: restauranttransaction_update_restaurant_fullness_01
INSERT INTO restaurant_state (user_id, manpuku_rate) VALUES (?, ?) ON DUPLICATE KEY UPDATE manpuku_rate = VALUES(manpuku_rate)

-- name: restauranttransaction_record_restaurant_home_01
INSERT INTO restaurant_state (user_id, last_home_at, realtime_countdown_end) VALUES (?, ?, ?) ON DUPLICATE KEY UPDATE last_home_at = VALUES(last_home_at), realtime_countdown_end = VALUES(realtime_countdown_end)

-- name: restauranttransaction_record_restaurant_home_02
SELECT manpuku_rate FROM restaurant_state WHERE user_id = ?

-- name: restauranttransaction_record_restaurant_exit_01
INSERT INTO restaurant_state (user_id, last_exit_at) VALUES (?, ?) ON DUPLICATE KEY UPDATE last_exit_at = VALUES(last_exit_at)

-- name: initialize_character_inventory_01
CREATE TABLE IF NOT EXISTS stored_characters (
    user_id VARCHAR(256) NOT NULL,
    char_id BIGINT NOT NULL,
    serial_no BIGINT NOT NULL,
    PRIMARY KEY(user_id, char_id, serial_no)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS character_instances (
    user_id VARCHAR(256) NOT NULL,
    char_id BIGINT NOT NULL CHECK(char_id BETWEEN 0 AND 2147483647),
    serial_no BIGINT NOT NULL CHECK(serial_no BETWEEN 0 AND 2147483647),
    lv BIGINT NOT NULL,
    exp BIGINT NOT NULL,
    PRIMARY KEY (user_id, char_id, serial_no)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS character_instance_nodes (
    user_id VARCHAR(256) NOT NULL,
    char_id BIGINT NOT NULL,
    serial_no BIGINT NOT NULL,
    node BIGINT NOT NULL,
    parent BIGINT,
    field TEXT,
    kind VARCHAR(96) NOT NULL,
    value MEDIUMTEXT,
    PRIMARY KEY (user_id, char_id, serial_no, node)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS character_inventory_initializations (
    user_id VARCHAR(256) PRIMARY KEY
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS character_formation (
    user_id VARCHAR(256) PRIMARY KEY,
    equip_tbl_id BIGINT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS character_formation_tables (
    user_id VARCHAR(256) NOT NULL,
    tbl_id BIGINT NOT NULL,
    PRIMARY KEY (user_id, tbl_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
CREATE TABLE IF NOT EXISTS character_formation_slots (
    user_id VARCHAR(256) NOT NULL,
    tbl_id BIGINT NOT NULL,
    position BIGINT NOT NULL,
    char_id BIGINT,
    serial_no BIGINT,
    PRIMARY KEY (user_id, tbl_id, position),
    CHECK ((char_id IS NULL AND serial_no IS NULL) OR
           (char_id IS NOT NULL AND serial_no IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: character_grace_capability
SELECT max_slots FROM character_grace_capabilities WHERE char_id = ?

-- name: grace_instances
SELECT user_id, serial_no, lv, exp FROM character_instances WHERE char_id=? ORDER BY user_id, serial_no

-- name: synthesis_character
SELECT lv, exp FROM character_instances WHERE user_id = ? AND char_id = ? AND serial_no = ?

-- name: insert_character_node
INSERT INTO character_instance_nodes VALUES (?, ?, ?, ?, ?, ?, ?, ?)

-- name: select_character_nodes
SELECT node, parent, field, kind, value FROM character_instance_nodes WHERE user_id = ? AND char_id = ? AND serial_no = ? ORDER BY node

-- name: delete_character_nodes
DELETE FROM character_instance_nodes WHERE user_id = ? AND char_id = ? AND serial_no = ?

-- name: delete_save_character_instance_nodes
DELETE FROM character_instance_nodes WHERE user_id = ?

-- name: synthesis_character_in_formation
SELECT 1 FROM character_formation_slots WHERE user_id = ? AND char_id = ? AND serial_no = ? LIMIT 1

-- name: synthesis_update_character
UPDATE character_instances SET lv = ?, exp = ? WHERE user_id = ? AND char_id = ? AND serial_no = ?

-- name: synthesis_delete_character
DELETE FROM character_instances WHERE user_id = ? AND char_id = ? AND serial_no = ?

-- name: characterinventorytransaction_starter_inventory_initialized_01
SELECT 1 FROM character_inventory_initializations WHERE user_id = ?

-- name: characterinventorytransaction_initialize_starter_formation_01
INSERT INTO character_formation_tables VALUES (?, 0)

-- name: characterinventorytransaction_initialize_starter_formation_02
INSERT INTO character_formation_slots VALUES (?, 0, 0, ?, ?)

-- name: characterinventorytransaction_initialize_starter_formation_03
INSERT INTO character_formation_slots VALUES (?, 0, ?, NULL, NULL)

-- name: characterinventorytransaction_initialize_starter_formation_04
INSERT INTO character_formation VALUES (?, 0)

-- name: characterinventorytransaction_initialize_starter_formation_05
INSERT INTO character_inventory_initializations VALUES (?)

-- name: characterinventorytransaction_character_stock_01
SELECT i.char_id, i.serial_no, i.lv, i.exp, n.node, n.parent, n.field, n.kind, n.value
FROM character_instances i LEFT JOIN character_instance_nodes n
ON (n.user_id,n.char_id,n.serial_no) = (i.user_id,i.char_id,i.serial_no)
WHERE i.user_id = ? AND EXISTS(SELECT 1 FROM stored_characters r
    WHERE (r.user_id,r.char_id,r.serial_no) = (i.user_id,i.char_id,i.serial_no)) = ?
ORDER BY i.char_id, i.serial_no, n.node

-- name: in_storage
SELECT 1 FROM stored_characters WHERE user_id = ? AND char_id = ? AND serial_no = ?

-- name: store_character
INSERT INTO stored_characters(user_id,char_id,serial_no) VALUES (?, ?, ?)

-- name: retrieve_character
DELETE FROM stored_characters WHERE user_id = ? AND char_id = ? AND serial_no = ?

-- name: storage_size
SELECT COUNT(*) FROM stored_characters WHERE user_id = ?

-- name: delete_save_stored_characters
DELETE FROM stored_characters WHERE user_id = ?

-- name: characterinventorytransaction_character_count_01
SELECT COUNT(*) FROM character_instances i WHERE user_id = ?
AND NOT EXISTS(SELECT 1 FROM stored_characters r WHERE (r.user_id,r.char_id,r.serial_no) =
    (i.user_id,i.char_id,i.serial_no))

-- name: characterinventorytransaction_selected_formation_01
SELECT equip_tbl_id FROM character_formation WHERE user_id = ?

-- name: characterinventorytransaction_owns_character_01
SELECT 1 FROM character_instances WHERE user_id = ? AND char_id = ? AND serial_no = ?

-- name: invalidate_restaurant_visit
DELETE FROM activity_progress
WHERE user_id=? AND metric IN ('meal.leader','meal.serial','meal.inside')
AND NOT EXISTS (
    SELECT 1 FROM character_formation_slots f WHERE f.user_id=activity_progress.user_id
    AND f.tbl_id=0 AND f.position=0 AND f.char_id=? AND f.serial_no=?
)

-- name: reset_changed_restaurant_leader
UPDATE restaurant_state SET manpuku_rate=0
WHERE user_id=? AND NOT EXISTS (
    SELECT 1 FROM character_formation_slots f
    WHERE f.user_id=restaurant_state.user_id AND f.tbl_id=0 AND f.position=0
      AND f.char_id <=> ? AND f.serial_no <=> ?
)

-- name: characterinventorytransaction_replace_formation_01
INSERT IGNORE INTO character_formation_tables VALUES (?, ?)

-- name: characterinventorytransaction_replace_formation_02
DELETE FROM character_formation_slots WHERE user_id = ? AND tbl_id = ?

-- name: characterinventorytransaction_replace_formation_03
INSERT INTO character_formation_slots VALUES (?, ?, ?, ?, ?)

-- name: characterinventorytransaction_formation_exists_01
SELECT 1 FROM character_formation_tables WHERE user_id = ? AND tbl_id = ?

-- name: characterinventorytransaction_select_formation_01
INSERT INTO character_formation VALUES (?, ?) ON DUPLICATE KEY UPDATE equip_tbl_id = VALUES(equip_tbl_id)

-- name: characterinventorytransaction_formation_data_01
SELECT t.tbl_id, s.position, s.char_id, s.serial_no
FROM character_formation_tables t LEFT JOIN character_formation_slots s
ON s.user_id = t.user_id AND s.tbl_id = t.tbl_id
WHERE t.user_id = ? ORDER BY t.tbl_id, s.position

-- name: formation_instances
SELECT i.char_id, i.serial_no, i.lv, i.exp, n.node, n.parent, n.field, n.kind, n.value
FROM (SELECT DISTINCT user_id, char_id, serial_no FROM character_formation_slots
      WHERE user_id = ? AND char_id IS NOT NULL) f
STRAIGHT_JOIN character_instances i FORCE INDEX (PRIMARY) USING (user_id, char_id, serial_no)
LEFT JOIN character_instance_nodes n FORCE INDEX (PRIMARY)
ON (n.user_id,n.char_id,n.serial_no) = (i.user_id,i.char_id,i.serial_no)
ORDER BY i.char_id, i.serial_no, n.node

-- name: owned_grace_capabilities
SELECT DISTINCT g.char_id, g.max_slots FROM character_instances i
JOIN character_grace_capabilities g ON g.char_id = i.char_id WHERE i.user_id = ?

-- name: initialize_saves_01
CREATE TABLE IF NOT EXISTS player_saves (user_id VARCHAR(256) PRIMARY KEY,
    character_id BIGINT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_pending_friend_requests
CREATE TABLE IF NOT EXISTS pending_friend_requests (
    recipient_id VARCHAR(256) NOT NULL,
    sender_id VARCHAR(256) NOT NULL, CHECK (sender_id <> recipient_id),
    PRIMARY KEY (recipient_id, sender_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_friendships
CREATE TABLE IF NOT EXISTS friendships (
    first_id VARCHAR(256) NOT NULL,
    second_id VARCHAR(256) NOT NULL, CHECK(first_id < second_id),
    since BIGINT NOT NULL, PRIMARY KEY(first_id, second_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_battle_nodes
CREATE TABLE IF NOT EXISTS battle_nodes (
    user_id VARCHAR(256) NOT NULL,
    slot VARCHAR(256) NOT NULL,
    node BIGINT NOT NULL,
    parent BIGINT,
    field TEXT,
    kind VARCHAR(96) NOT NULL,
    value MEDIUMTEXT, PRIMARY KEY(user_id, slot, node)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: delete_save_battle_nodes
DELETE FROM battle_nodes WHERE user_id=?

-- name: battle_read
SELECT node,parent,field,kind,value FROM battle_nodes WHERE user_id=? AND slot=? ORDER BY node

-- name: survival_expiry
SELECT field,value FROM battle_nodes
WHERE user_id=? AND slot='survival.battle' AND parent=0 AND field IN ('settled','expires')

-- name: battle_remove
DELETE FROM battle_nodes WHERE user_id=? AND slot=?

-- name: battle_save
INSERT INTO battle_nodes VALUES (?, ?, ?, ?, ?, ?, ?)

-- name: consume_recovery_item
UPDATE player_items SET num=num-?1 WHERE user_id=?2 AND item_id=?3 AND num>=?1

-- name: initialize_activity
CREATE TABLE IF NOT EXISTS activity_progress (
    user_id VARCHAR(256) NOT NULL,
    metric VARCHAR(480) NOT NULL,
    value BIGINT NOT NULL CHECK(value BETWEEN 0 AND 2147483647),
    PRIMARY KEY (user_id, metric)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: activity_value
SELECT value FROM activity_progress WHERE user_id = ? AND metric = ?

-- name: activity_item_count
SELECT num FROM player_items WHERE user_id=?1 AND item_id=?2 AND use_item_id=?2

-- name: activity_rank
SELECT 1 + COUNT(*) FROM activity_progress WHERE metric=? AND value>?

-- name: activity_put
INSERT INTO activity_progress VALUES (?, ?, ?)
ON DUPLICATE KEY UPDATE value=VALUES(value)

-- name: activity_ownership
SELECT char_id, COUNT(*) FROM character_instances WHERE user_id = ? GROUP BY char_id

-- name: delete_save_activity_progress
DELETE FROM activity_progress WHERE user_id = ?

-- name: initialize_activity_gifts
CREATE TABLE IF NOT EXISTS activity_gifts (
    uid BIGINT PRIMARY KEY AUTO_INCREMENT,
    sender VARCHAR(256) NOT NULL,
    recipient VARCHAR(256) NOT NULL,
    mode VARCHAR(96) NOT NULL,
    day BIGINT NOT NULL,
    sender_name TEXT NOT NULL,
    claimed BIGINT NOT NULL DEFAULT 0,
    UNIQUE(sender, recipient, mode, day)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: activity_send
INSERT IGNORE INTO activity_gifts(sender, recipient, mode, day, sender_name) VALUES (?, ?, ?, ?, ?)

-- name: activity_inbox
SELECT uid, sender_name, sender = recipient AS self_sent
FROM activity_gifts WHERE recipient = ? AND mode = ? AND claimed = 0 ORDER BY uid

-- name: activity_claim
UPDATE activity_gifts SET claimed = 1 WHERE recipient = ? AND mode = ? AND uid = ? AND claimed = 0

-- name: delete_save_activity_gifts
DELETE FROM activity_gifts WHERE sender = ?1 OR recipient = ?1

-- name: initialize_local_orders
CREATE TABLE IF NOT EXISTS local_orders (
    user_id VARCHAR(256) NOT NULL,
    receipt VARCHAR(256) PRIMARY KEY,
    request_key VARCHAR(256),
    mode VARCHAR(96) NOT NULL,
    sale BIGINT NOT NULL,
    quantity BIGINT NOT NULL,
    sub BIGINT NOT NULL,
    created BIGINT NOT NULL,
    UNIQUE(user_id, request_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: activity_order
SELECT receipt, mode, sale, quantity, sub FROM local_orders WHERE user_id=? AND request_key=?

-- name: activity_retry
SELECT receipt, mode, sale, quantity, sub FROM local_orders
WHERE user_id=? AND request_key IS NULL AND mode=? AND sale=? AND quantity=? AND sub=? AND created>?
AND NOT EXISTS (
    SELECT 1 FROM activity_progress a WHERE a.user_id=local_orders.user_id
    AND a.metric=CONCAT('bank.canceled.', local_orders.receipt))
AND NOT EXISTS (
    SELECT 1 FROM activity_progress a WHERE a.user_id=local_orders.user_id
    AND a.metric=CONCAT('item.applied.', local_orders.receipt))
AND NOT EXISTS (
    SELECT 1 FROM gacha_draws g WHERE g.user_id=local_orders.user_id
    AND g.request_id=CONCAT('bill:', local_orders.receipt))
ORDER BY created DESC LIMIT 1

-- name: activity_record
INSERT INTO local_orders VALUES (?, ?, ?, ?, ?, ?, ?, ?)

-- name: activity_lookup
SELECT sale, quantity, sub FROM local_orders WHERE user_id=? AND receipt=? AND mode=?
AND NOT EXISTS (
    SELECT 1 FROM activity_progress a WHERE a.user_id=local_orders.user_id
    AND a.metric=CONCAT('bank.canceled.', local_orders.receipt))

-- name: bank_order
WITH orders AS (
    SELECT o.receipt, o.mode, o.created,
        CASE WHEN canceled.value IS NOT NULL THEN 'canceled'
             WHEN applied.value IS NOT NULL OR g.id IS NOT NULL THEN 'closed'
             ELSE 'open' END AS state
    FROM local_orders o
    LEFT JOIN activity_progress canceled ON canceled.user_id=o.user_id
        AND canceled.metric=CONCAT('bank.canceled.', o.receipt)
    LEFT JOIN activity_progress applied ON applied.user_id=o.user_id
        AND applied.metric=CONCAT('item.applied.', o.receipt)
    LEFT JOIN gacha_draws g ON g.user_id=o.user_id AND g.request_id=CONCAT('bill:', o.receipt)
    WHERE o.user_id=?1 AND (?2 IS NULL OR o.receipt=?2)
)
SELECT receipt, mode, state FROM orders WHERE ?2 IS NOT NULL OR state='open'
ORDER BY created, receipt LIMIT 1

-- name: activity_grant
INSERT INTO player_items(user_id,item_id,num,use_item_id,name,txt,ctgry_id,icon_id)
VALUES (?, ?, ?, ?, ?, ?, 1, ?)
ON DUPLICATE KEY UPDATE num=num+VALUES(num)

-- name: delete_save_local_orders
DELETE FROM local_orders WHERE user_id=?

-- name: initialize_training
CREATE TABLE IF NOT EXISTS training_runs (
    user_id VARCHAR(256) PRIMARY KEY,
    active_key VARCHAR(256),
    clears BIGINT NOT NULL DEFAULT 0
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: training_state
SELECT active_key, clears FROM training_runs WHERE user_id = ?

-- name: training_start
INSERT INTO training_runs(user_id, active_key) VALUES (?, ?)
ON DUPLICATE KEY UPDATE active_key = VALUES(active_key)

-- name: training_clear
UPDATE training_runs SET active_key = NULL, clears = clears + 1 WHERE user_id = ? AND active_key IS NOT NULL

-- name: delete_save_training_runs
DELETE FROM training_runs WHERE user_id = ?

-- name: initialize_builtin_helpers
CREATE TABLE IF NOT EXISTS builtin_helpers (user_id VARCHAR(256) PRIMARY KEY) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: add_builtin_helper
INSERT INTO builtin_helpers(user_id) VALUES (?)

-- name: builtin_helpers
SELECT user_id FROM builtin_helpers JOIN player_saves USING(user_id) ORDER BY user_id

-- name: delete_save_builtin_helpers
DELETE FROM builtin_helpers WHERE user_id = ?

-- name: initialize_friend_ids
CREATE TABLE IF NOT EXISTS friend_ids (
    user_id VARCHAR(256) PRIMARY KEY,
    public_id BIGINT UNIQUE NOT NULL CHECK(public_id BETWEEN 1 AND 2147483647)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: delete_save_friendships
DELETE FROM friendships WHERE first_id = ?1 OR second_id = ?1

-- name: delete_save_friend_ids
DELETE FROM friend_ids WHERE user_id = ?

-- name: friend_public_id
SELECT public_id FROM friend_ids WHERE user_id = ?

-- name: friend_account
SELECT user_id FROM friend_ids WHERE public_id = ?

-- name: friend_assign
INSERT IGNORE INTO friend_ids(user_id, public_id) VALUES (?, ?)

-- name: friend_list
SELECT second_id, since FROM friendships WHERE first_id = ?1
UNION ALL SELECT first_id, since FROM friendships WHERE second_id = ?1 ORDER BY 2, 1

-- name: my_friend_data
SELECT h.display_name, f.other_id, i.public_id,
       COALESCE(p.rem_gacha, 0), COALESCE(p.rem_gacha_10, 0), COALESCE(p.rem_gacha_boss, 0),
       COALESCE(p.rem_battle, 0), COALESCE(p.rem_friend, 0), COALESCE(p.rem_help, 0), COALESCE(p.rem_evo, 0)
FROM player_home_settings h
LEFT JOIN (
    SELECT second_id AS other_id, since FROM friendships WHERE first_id = ?1
    UNION ALL
    SELECT first_id AS other_id, since FROM friendships WHERE second_id = ?1
) f ON 1 = 1
LEFT JOIN player_saves s ON s.user_id = f.other_id
LEFT JOIN friend_ids i ON i.user_id = s.user_id
LEFT JOIN player_preferences p ON p.user_id = s.user_id
WHERE h.user_id = ?1
ORDER BY f.since, f.other_id

-- name: friend_incoming
SELECT sender_id FROM pending_friend_requests WHERE recipient_id = ? ORDER BY sender_id

-- name: friend_outgoing
SELECT recipient_id FROM pending_friend_requests WHERE sender_id = ? ORDER BY recipient_id

-- name: friend_cancel
DELETE FROM pending_friend_requests WHERE sender_id = ? AND recipient_id = ?

-- name: friend_accept
INSERT INTO friendships(first_id, second_id, since) VALUES (?, ?, ?)

-- name: friend_remove
DELETE FROM friendships WHERE first_id = ? AND second_id = ?

-- name: mypage_summary
SELECT (SELECT COUNT(*) FROM player_mail WHERE user_id = s.user_id AND opened = 0),
       (SELECT COUNT(*) FROM pending_friend_requests WHERE recipient_id = s.user_id),
       (SELECT COUNT(*) FROM character_instances i WHERE i.user_id = s.user_id
        AND NOT EXISTS (SELECT 1 FROM stored_characters r
                        WHERE (r.user_id,r.char_id,r.serial_no) = (i.user_id,i.char_id,i.serial_no))),
       p.progress, c.user_id IS NOT NULL, COALESCE(t.seen, 0)
FROM player_saves s
LEFT JOIN tutorial_pending p ON p.user_id = s.user_id
LEFT JOIN tutorial_completed c ON c.user_id = s.user_id
LEFT JOIN tutorial_topics t ON t.user_id = s.user_id
WHERE s.user_id = ?

-- name: incoming_friend_request_count
SELECT (SELECT COUNT(*) FROM pending_friend_requests WHERE recipient_id = s.user_id)
FROM player_saves AS s WHERE s.user_id = ?

-- name: add_pending_friend_request
INSERT IGNORE INTO pending_friend_requests (recipient_id, sender_id)
SELECT recipient.user_id, sender.user_id FROM player_saves AS recipient, player_saves AS sender
WHERE recipient.user_id = ? AND sender.user_id = ? AND recipient.user_id <> sender.user_id

-- name: delete_save_pending_friend_requests
DELETE FROM pending_friend_requests WHERE recipient_id = ?1 OR sender_id = ?1

-- name: initialize_saves_02
CREATE TABLE IF NOT EXISTS tutorial_pending (user_id VARCHAR(256) PRIMARY KEY,
    progress BIGINT NOT NULL DEFAULT 0) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_saves_03
CREATE TABLE IF NOT EXISTS tutorial_completed (user_id VARCHAR(256) PRIMARY KEY) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_saves_04
CREATE TABLE IF NOT EXISTS tutorial_topics (user_id VARCHAR(256) PRIMARY KEY,
    seen BIGINT NOT NULL CHECK(seen BETWEEN 0 AND 4294967295)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_saves_05
CREATE TABLE IF NOT EXISTS story_played (user_id VARCHAR(256) NOT NULL,
    adv_part_id BIGINT NOT NULL,
    event_type BIGINT NOT NULL, PRIMARY KEY (user_id, adv_part_id, event_type)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_saves_06
CREATE TABLE IF NOT EXISTS player_items (user_id VARCHAR(256) NOT NULL,
    item_id BIGINT NOT NULL CHECK(item_id BETWEEN -2147483648 AND 2147483647),
    num BIGINT NOT NULL CHECK(num BETWEEN 0 AND 2147483647),
    use_item_id BIGINT NOT NULL CHECK(use_item_id BETWEEN -2147483648 AND 2147483647),
    name TEXT NOT NULL,
    txt TEXT NOT NULL,
    ctgry_id BIGINT NOT NULL CHECK(ctgry_id BETWEEN -2147483648 AND 2147483647),
    icon_id BIGINT NOT NULL CHECK(icon_id BETWEEN -2147483648 AND 2147483647), PRIMARY KEY (user_id, item_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_saves_07
CREATE TABLE IF NOT EXISTS tutorial_bp (user_id VARCHAR(256) PRIMARY KEY,
    remaining BIGINT NOT NULL CHECK(remaining BETWEEN 0 AND 1),
    consumed BIGINT NOT NULL CHECK(consumed IN (0, 1))) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_saves_08
CREATE TABLE IF NOT EXISTS tutorial_boss_results (user_id VARCHAR(256) PRIMARY KEY,
    damage BIGINT NOT NULL CHECK(damage >= 0),
    medal_boost_rate DOUBLE NOT NULL,
    remaining_bp BIGINT NOT NULL CHECK(remaining_bp BETWEEN 0 AND 1)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_saves_09
CREATE TABLE IF NOT EXISTS player_mail (user_id VARCHAR(256) NOT NULL,
    uid VARCHAR(256) NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    received_at TEXT NOT NULL,
    is_html BIGINT NOT NULL CHECK(is_html IN (0, 1)),
    opened BIGINT NOT NULL CHECK(opened IN (0, 1)), PRIMARY KEY (user_id, uid)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_saves_10
CREATE TABLE IF NOT EXISTS tutorial_mission_battles (
    user_id VARCHAR(256) PRIMARY KEY,
    max_chain_num BIGINT NOT NULL,
    sp_attack_num BIGINT NOT NULL,
    enemy_dead_num BIGINT NOT NULL,
    delete_block_fire_num BIGINT NOT NULL,
    delete_block_ice_num BIGINT NOT NULL,
    delete_block_storm_num BIGINT NOT NULL,
    delete_block_holy_num BIGINT NOT NULL,
    delete_block_magic_num BIGINT NOT NULL,
    delete_block_life_num BIGINT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_tutorial_mission_enemies
CREATE TABLE IF NOT EXISTS tutorial_mission_enemies (
    user_id VARCHAR(256) NOT NULL,
    position BIGINT NOT NULL,
    enemy BIGINT NOT NULL,
    PRIMARY KEY (user_id, position)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: tutorial_pending_01
SELECT 1 FROM tutorial_pending WHERE user_id = ?

-- name: tutorial_management_state
SELECT p.progress, EXISTS(SELECT 1 FROM tutorial_completed c WHERE c.user_id=s.user_id),
       COALESCE(t.seen, 0)
FROM player_saves s LEFT JOIN tutorial_pending p ON p.user_id=s.user_id
LEFT JOIN tutorial_topics t ON t.user_id=s.user_id WHERE s.user_id=?

-- name: is_tutorial_complete_01
SELECT 1 FROM tutorial_completed WHERE user_id = ?

-- name: tutorial_progress_01
SELECT progress FROM tutorial_pending WHERE user_id = ?

-- name: update_tutorial_progress_01
SELECT p.progress FROM tutorial_pending p JOIN player_saves s ON s.user_id = p.user_id WHERE p.user_id = ?

-- name: update_tutorial_progress_02
INSERT INTO tutorial_completed (user_id) VALUES (?)

-- name: update_tutorial_progress_03
DELETE FROM tutorial_pending WHERE user_id = ?

-- name: update_tutorial_progress_04
UPDATE tutorial_pending SET progress = ? WHERE user_id = ?

-- name: tutorial_topics_01
SELECT COALESCE(t.seen, 0) FROM player_saves s LEFT JOIN tutorial_topics t ON t.user_id = s.user_id WHERE s.user_id = ?

-- name: update_tutorial_topics_01
INSERT INTO tutorial_topics (user_id, seen) SELECT user_id, ? FROM player_saves WHERE user_id = ? ON DUPLICATE KEY UPDATE seen = seen | VALUES(seen)

-- name: mark_tutorial_complete_01
SELECT 1 FROM player_saves s JOIN tutorial_pending p ON p.user_id = s.user_id WHERE s.user_id = ?

-- name: tutorial_character_01
SELECT s.character_id FROM player_saves s JOIN tutorial_pending p ON p.user_id = s.user_id WHERE s.user_id = ?

-- name: supported_character_01
SELECT s.character_id FROM player_saves s WHERE s.user_id = ? AND (EXISTS (SELECT 1 FROM tutorial_pending p WHERE p.user_id = s.user_id) OR EXISTS (SELECT 1 FROM tutorial_completed c WHERE c.user_id = s.user_id))

-- name: initialize_item_master
CREATE TABLE IF NOT EXISTS item_master (
    item_id BIGINT PRIMARY KEY,
    use_item_id BIGINT NOT NULL,
    name TEXT NOT NULL,
    txt TEXT NOT NULL,
    ctgry_id BIGINT NOT NULL,
    icon_id BIGINT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: list_item_master
SELECT item_id, use_item_id, name, txt, ctgry_id, icon_id FROM item_master ORDER BY item_id

-- name: get_item_master
SELECT item_id, use_item_id, name, txt, ctgry_id, icon_id FROM item_master WHERE item_id = ?

-- name: update_item_master
UPDATE item_master SET name=?, txt=?, ctgry_id=?, icon_id=? WHERE item_id=?

-- name: items_01
SELECT i.item_id, i.num, i.use_item_id, COALESCE(m.name, i.name), COALESCE(m.txt, i.txt),
       COALESCE(m.ctgry_id, i.ctgry_id), COALESCE(m.icon_id, i.icon_id)
FROM player_saves s LEFT JOIN player_items i ON i.user_id = s.user_id
LEFT JOIN item_master m ON m.item_id=i.item_id AND m.use_item_id=i.use_item_id
WHERE s.user_id = ? ORDER BY i.item_id

-- name: put_item_01
INSERT INTO player_items (user_id, item_id, num, use_item_id, name, txt, ctgry_id, icon_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON DUPLICATE KEY UPDATE num=VALUES(num), use_item_id=VALUES(use_item_id), name=VALUES(name), txt=VALUES(txt), ctgry_id=VALUES(ctgry_id), icon_id=VALUES(icon_id)

-- name: set_item_quantity_01
UPDATE player_items SET num = ? WHERE user_id = ? AND item_id = ?

-- name: mission_battle_parameters_01
SELECT max_chain_num, sp_attack_num, enemy_dead_num, delete_block_fire_num, delete_block_ice_num,
       delete_block_storm_num, delete_block_holy_num, delete_block_magic_num, delete_block_life_num
FROM tutorial_mission_battles WHERE user_id = ?

-- name: mission_battle_enemies
SELECT enemy FROM tutorial_mission_enemies WHERE user_id = ? ORDER BY position

-- name: insert_mission_battle_enemy
INSERT INTO tutorial_mission_enemies (user_id, position, enemy) VALUES (?, ?, ?)

-- name: played_story_events_01
SELECT adv_part_id, event_type FROM story_played WHERE user_id = ? ORDER BY event_type

-- name: item_parameters_01
SELECT COALESCE(i.use_item_id, m.use_item_id), COALESCE(m.name, i.name), COALESCE(m.txt, i.txt),
       COALESCE(m.ctgry_id, i.ctgry_id), COALESCE(m.icon_id, i.icon_id)
FROM player_saves s LEFT JOIN player_items i ON i.user_id=s.user_id AND i.item_id=?1
LEFT JOIN item_master m ON m.item_id=?1 AND (i.item_id IS NULL OR m.use_item_id=i.use_item_id)
WHERE s.user_id=?2

-- name: tutorial_bp_01
SELECT COALESCE(b.remaining, 1) FROM player_saves s LEFT JOIN tutorial_bp b ON b.user_id = s.user_id WHERE s.user_id = ? AND (EXISTS (SELECT 1 FROM tutorial_pending p WHERE p.user_id = s.user_id) OR EXISTS (SELECT 1 FROM tutorial_completed c WHERE c.user_id = s.user_id))

-- name: set_tutorial_bp_01
INSERT INTO tutorial_bp (user_id, remaining, consumed) VALUES (?, ?, ?) ON DUPLICATE KEY UPDATE remaining = VALUES(remaining), consumed = VALUES(consumed)

-- name: consume_tutorial_bp_01
SELECT COALESCE(b.remaining, 1), COALESCE(b.consumed, 0) FROM player_saves s JOIN tutorial_pending p ON p.user_id = s.user_id LEFT JOIN tutorial_bp b ON b.user_id = s.user_id WHERE s.user_id = ?

-- name: consume_tutorial_bp_02
INSERT INTO tutorial_bp (user_id, remaining, consumed) VALUES (?, 0, 1) ON DUPLICATE KEY UPDATE remaining = 0, consumed = 1

-- name: record_tutorial_boss_result_01
SELECT r.damage, r.medal_boost_rate, r.remaining_bp, b.remaining, b.consumed FROM tutorial_pending p JOIN player_saves s ON s.user_id = p.user_id JOIN tutorial_bp b ON b.user_id = s.user_id LEFT JOIN tutorial_boss_results r ON r.user_id = s.user_id WHERE s.user_id = ?

-- name: record_tutorial_boss_result_02
INSERT INTO tutorial_boss_results (user_id, damage, medal_boost_rate, remaining_bp) VALUES (?, ?, ?, ?)

-- name: record_tutorial_mission_battle_01
SELECT m.user_id FROM tutorial_pending p LEFT JOIN tutorial_mission_battles m ON m.user_id = p.user_id WHERE p.user_id = ? AND (EXISTS (SELECT 1 FROM tutorial_boss_results b WHERE b.user_id = p.user_id) OR EXISTS (SELECT 1 FROM tutorial_resource_uses r WHERE r.user_id = p.user_id AND r.damage IS NOT NULL))

-- name: record_tutorial_mission_battle_02
INSERT INTO tutorial_mission_battles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

-- name: record_story_played_01
INSERT IGNORE INTO story_played (user_id, adv_part_id, event_type) VALUES (?, ?, ?)

-- name: starter_state
SELECT s.character_id, t.selection, i.user_id IS NOT NULL
FROM player_saves s LEFT JOIN starter_selections t ON t.user_id=s.user_id
LEFT JOIN character_inventory_initializations i ON i.user_id=s.user_id
WHERE s.user_id=?

-- name: create_save_01
INSERT IGNORE INTO player_saves (user_id, character_id) VALUES (?, ?)

-- name: initialize_starter_selections
CREATE TABLE IF NOT EXISTS starter_selections (user_id VARCHAR(256) PRIMARY KEY,
    selection BIGINT NOT NULL CHECK(selection BETWEEN 0 AND 2)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_commander_experience
CREATE TABLE IF NOT EXISTS commander_experience (user_id VARCHAR(256) PRIMARY KEY,
    experience TEXT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: commander_experience_read
SELECT experience FROM commander_experience WHERE user_id = ?

-- name: initialize_home_settings
CREATE TABLE IF NOT EXISTS player_home_settings (
    user_id VARCHAR(256) PRIMARY KEY,
    display_name TEXT,
    msn BIGINT NOT NULL,
    neko BIGINT NOT NULL,
    bgno BIGINT NOT NULL,
    fpno BIGINT NOT NULL,
    reduced_flag BIGINT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_chara_boost_revision
CREATE TABLE IF NOT EXISTS chara_boost_revision (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    revision BIGINT NOT NULL CHECK(revision >= 0)
) ENGINE=InnoDB

-- name: initialize_chara_boost
CREATE TABLE IF NOT EXISTS chara_boost (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    chara_id INTEGER NOT NULL CHECK(chara_id > 0),
    start_date INTEGER NOT NULL,
    end_date INTEGER NOT NULL,
    atk_rate DOUBLE NOT NULL CHECK(atk_rate > 1),
    normal_stage INTEGER NOT NULL CHECK(normal_stage IN (0, 1)),
    bigboss_stage INTEGER NOT NULL CHECK(bigboss_stage IN (0, 1)),
    survival_stage INTEGER NOT NULL CHECK(survival_stage IN (0, 1)),
    tough_enemy_stage INTEGER NOT NULL CHECK(tough_enemy_stage IN (0, 1)),
    UNIQUE KEY uq_chara_boost(chara_id, start_date),
    CHECK(start_date < end_date)
) ENGINE=InnoDB

-- name: seed_chara_boost_revision
INSERT IGNORE INTO chara_boost_revision(id, revision) VALUES (1, 0)

-- name: chara_boost_revision
SELECT revision FROM chara_boost_revision WHERE id = 1

-- name: chara_boost_all
SELECT chara_id, start_date, end_date, atk_rate, normal_stage, bigboss_stage, survival_stage, tough_enemy_stage
FROM chara_boost ORDER BY chara_id, start_date

-- name: chara_boost_active
SELECT chara_id, start_date, end_date, atk_rate, normal_stage, bigboss_stage, survival_stage, tough_enemy_stage
FROM chara_boost WHERE start_date <= ? AND end_date > ? ORDER BY chara_id, start_date

-- name: chara_boost_keys
SELECT chara_id, start_date FROM chara_boost

-- name: chara_boost_remove
DELETE FROM chara_boost WHERE chara_id=? AND start_date=?

-- name: chara_boost_insert
INSERT INTO chara_boost(chara_id, start_date, end_date, atk_rate, normal_stage, bigboss_stage, survival_stage, tough_enemy_stage)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
ON DUPLICATE KEY UPDATE end_date=VALUES(end_date), atk_rate=VALUES(atk_rate),
    normal_stage=VALUES(normal_stage), bigboss_stage=VALUES(bigboss_stage),
    survival_stage=VALUES(survival_stage), tough_enemy_stage=VALUES(tough_enemy_stage)

-- name: chara_boost_advance
UPDATE chara_boost_revision SET revision = revision + 1 WHERE id = 1

-- name: initialize_account_deletions
CREATE TABLE IF NOT EXISTS account_deletions (
    user_id VARCHAR(256) PRIMARY KEY, deadline BIGINT NOT NULL, INDEX (deadline)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_mobage_devices
CREATE TABLE IF NOT EXISTS mobage_devices (
    device_id VARCHAR(256) PRIMARY KEY NOT NULL,
    user_id VARCHAR(256) NOT NULL,
    session_id VARCHAR(256) UNIQUE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_mobage_accounts
CREATE TABLE IF NOT EXISTS mobage_accounts (
    user_id INT PRIMARY KEY AUTO_INCREMENT
) ENGINE=InnoDB AUTO_INCREMENT=100000000 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: create_mobage_account
INSERT INTO mobage_accounts () VALUES ()

-- name: mobage_device
SELECT user_id, session_id FROM mobage_devices WHERE device_id = ?

-- name: mobage_login
INSERT INTO mobage_devices(device_id, user_id, session_id) VALUES (?, ?, ?)
ON DUPLICATE KEY UPDATE user_id = VALUES(user_id), session_id = VALUES(session_id)

-- name: mobage_logout
UPDATE mobage_devices SET session_id = NULL WHERE device_id = ? AND session_id = ?

-- name: initialize_account_display_names
CREATE TABLE IF NOT EXISTS account_display_names (
    user_id VARCHAR(256) PRIMARY KEY,
    display_name TEXT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: account_display_name_read
SELECT display_name FROM account_display_names WHERE user_id = ?

-- name: account_display_name_initialize
INSERT IGNORE INTO account_display_names (user_id, display_name) VALUES (?, ?)

-- name: home_settings_read
SELECT display_name, msn, neko, bgno, fpno, reduced_flag FROM player_home_settings WHERE user_id = ?

-- name: home_settings_insert
INSERT INTO player_home_settings (user_id, display_name, msn, neko, bgno, fpno, reduced_flag) VALUES (?, ?, ?, ?, ?, ?, ?)

-- name: home_settings_update
UPDATE player_home_settings SET display_name = ?, msn = ?, neko = ?, bgno = ?, fpno = ?, reduced_flag = ? WHERE user_id = ?

-- name: home_display_name_initialize
UPDATE player_home_settings SET display_name = ? WHERE user_id = ? AND display_name IS NULL

-- name: delete_save_player_home_settings
DELETE FROM player_home_settings WHERE user_id = ?

-- name: initialize_tutorial_resource_uses
CREATE TABLE IF NOT EXISTS tutorial_resource_uses (user_id VARCHAR(256) PRIMARY KEY,
    bp_after BIGINT NOT NULL CHECK(bp_after >= 0),
    damage BIGINT,
    medal_boost_rate DOUBLE) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: tutorial_resource_use_read
SELECT bp_after, damage, medal_boost_rate FROM tutorial_resource_uses WHERE user_id = ?

-- name: tutorial_resource_use_insert
INSERT INTO tutorial_resource_uses (user_id, bp_after) VALUES (?, ?)

-- name: tutorial_resource_use_result
UPDATE tutorial_resource_uses SET damage = ?, medal_boost_rate = ? WHERE user_id = ?

-- name: delete_save_tutorial_resource_uses
DELETE FROM tutorial_resource_uses WHERE user_id = ?

-- name: initialize_home_migrations
CREATE TABLE IF NOT EXISTS home_state_migrations (user_id VARCHAR(256) PRIMARY KEY,
    snapshot_hash TEXT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: home_migration_read
SELECT snapshot_hash FROM home_state_migrations WHERE user_id = ?

-- name: home_migration_insert
INSERT INTO home_state_migrations (user_id, snapshot_hash) VALUES (?, ?)

-- name: delete_save_home_state_migrations
DELETE FROM home_state_migrations WHERE user_id = ?

-- name: commander_experience_insert
INSERT INTO commander_experience (user_id, experience) VALUES (?, ?)

-- name: commander_experience_update
UPDATE commander_experience SET experience = ? WHERE user_id = ?

-- name: delete_save_commander_experience
DELETE FROM commander_experience WHERE user_id = ?

-- name: starter_selection
SELECT selection FROM starter_selections WHERE user_id = ?

-- name: create_starter_selection
INSERT INTO starter_selections (user_id, selection) VALUES (?, ?)

-- name: delete_save_starter_selections
DELETE FROM starter_selections WHERE user_id = ?

-- name: create_save_02
INSERT INTO tutorial_pending (user_id) VALUES (?)

-- name: deletion_deadline
SELECT deadline FROM account_deletions WHERE user_id = ?

-- name: deletion_schedule
INSERT INTO account_deletions(user_id, deadline) VALUES (?, ?)

-- name: deletion_remove
DELETE FROM account_deletions WHERE user_id = ? AND deadline = ?

-- name: deletion_due
SELECT user_id FROM account_deletions WHERE deadline <= ? ORDER BY deadline

-- name: active_sdk_sessions
SELECT session_id FROM mobage_devices WHERE user_id = ? AND session_id IS NOT NULL

-- name: erase_devices
DELETE FROM mobage_devices WHERE user_id = ?

-- name: erase_name
DELETE FROM account_display_names WHERE user_id = ?

-- name: erase_account
DELETE FROM mobage_accounts WHERE user_id = ?

-- name: delete_save_admin_mail_drafts
DELETE FROM admin_mail_drafts WHERE user_id = ?

-- name: delete_save_01
SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()

-- name: delete_save_02
DELETE FROM player_saves WHERE user_id = ?

-- name: unclaimed_rewards_one
SELECT r.uid, r.money, r.anitama, r.item_id, r.item_num, a.value FROM mail_rewards r
JOIN player_mail m ON m.user_id = r.user_id AND m.uid = r.uid
LEFT JOIN activity_progress a ON a.user_id=r.user_id AND a.metric=CONCAT('mail.character.',r.uid)
WHERE r.user_id = ? AND r.claimed = 0 AND m.opened = 0 AND r.uid = ?

-- name: unclaimed_rewards_all
SELECT r.uid, r.money, r.anitama, r.item_id, r.item_num, a.value FROM mail_rewards r
JOIN player_mail m ON m.user_id = r.user_id AND m.uid = r.uid
LEFT JOIN activity_progress a ON a.user_id=r.user_id AND a.metric=CONCAT('mail.character.',r.uid)
WHERE r.user_id = ? AND r.claimed = 0 AND m.opened = 0
ORDER BY m.received_at, m.uid

-- name: has_inventory_character_instances
SELECT 1 FROM character_instances WHERE user_id = ? LIMIT 1

-- name: has_inventory_character_formation
SELECT 1 FROM character_formation WHERE user_id = ? LIMIT 1

-- name: has_inventory_character_formation_tables
SELECT 1 FROM character_formation_tables WHERE user_id = ? LIMIT 1

-- name: delete_save_mail_rewards
DELETE FROM mail_rewards WHERE user_id = ?

-- name: delete_save_player_mail
DELETE FROM player_mail WHERE user_id = ?

-- name: delete_save_character_formation_slots
DELETE FROM character_formation_slots WHERE user_id = ?

-- name: delete_save_character_formation_tables
DELETE FROM character_formation_tables WHERE user_id = ?

-- name: delete_save_character_formation
DELETE FROM character_formation WHERE user_id = ?

-- name: delete_save_character_inventory_initializations
DELETE FROM character_inventory_initializations WHERE user_id = ?

-- name: delete_save_character_instances
DELETE FROM character_instances WHERE user_id = ?

-- name: delete_save_character_settings
DELETE FROM character_settings WHERE user_id = ?

-- name: delete_save_player_preferences
DELETE FROM player_preferences WHERE user_id = ?

-- name: delete_save_player_wallets
DELETE FROM player_wallets WHERE user_id = ?

-- name: delete_save_player_recovery
DELETE FROM player_recovery WHERE user_id = ?

-- name: delete_save_gacha_draws
DELETE FROM gacha_draws WHERE user_id = ?

-- name: delete_save_evolution_items
DELETE FROM evolution_items WHERE user_id = ?

-- name: delete_save_story_gift_claims
DELETE FROM story_gift_claims WHERE user_id = ?

-- name: delete_save_restaurant_state
DELETE FROM restaurant_state WHERE user_id = ?

-- name: delete_save_tutorial_pending
DELETE FROM tutorial_pending WHERE user_id = ?

-- name: delete_save_tutorial_completed
DELETE FROM tutorial_completed WHERE user_id = ?

-- name: delete_save_tutorial_topics
DELETE FROM tutorial_topics WHERE user_id = ?

-- name: delete_save_story_played
DELETE FROM story_played WHERE user_id = ?

-- name: delete_save_player_items
DELETE FROM player_items WHERE user_id = ?

-- name: delete_save_tutorial_bp
DELETE FROM tutorial_bp WHERE user_id = ?

-- name: delete_save_tutorial_boss_results
DELETE FROM tutorial_boss_results WHERE user_id = ?

-- name: delete_save_tutorial_mission_battles
DELETE FROM tutorial_mission_battles WHERE user_id = ?

-- name: delete_save_tutorial_mission_enemies
DELETE FROM tutorial_mission_enemies WHERE user_id = ?

-- name: initialize_admin_mail_drafts
CREATE TABLE IF NOT EXISTS admin_mail_drafts (user_id VARCHAR(256) PRIMARY KEY,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    money BIGINT NOT NULL,
    anitama BIGINT NOT NULL,
    revision BIGINT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: create_rosters
CREATE TABLE IF NOT EXISTS draw_rosters (kind VARCHAR(96) PRIMARY KEY,
    revision BIGINT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: create_members
CREATE TABLE IF NOT EXISTS draw_members (
    sequence_no BIGINT AUTO_INCREMENT UNIQUE,
    kind VARCHAR(96) NOT NULL,
    char_id BIGINT NOT NULL,
    weight BIGINT NOT NULL CHECK(weight BETWEEN 1 AND 1000000),
    PRIMARY KEY(kind, char_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: new_roster
INSERT IGNORE INTO draw_rosters VALUES (?, 0)

-- name: roster_revision
SELECT revision FROM draw_rosters WHERE kind=?

-- name: draw_weights
SELECT char_id, weight FROM draw_members WHERE kind=? ORDER BY sequence_no

-- name: replace_draw_settings
UPDATE draw_rosters SET revision=revision+1 WHERE kind=? AND revision=?

-- name: clear_draw_entries
DELETE FROM draw_members WHERE kind=?

-- name: insert_draw_entry
INSERT INTO draw_members(kind,char_id,weight) VALUES (?, ?, ?)

-- name: list_draw_configs
SELECT kind, title, description, starts_at, ends_at, enabled FROM draw_pool_config ORDER BY sequence_no

-- name: delete_draw_config
DELETE FROM draw_pool_config WHERE kind=?

-- name: stepup_numbers
SELECT kind FROM draw_rosters WHERE kind LIKE 'stepup%'

-- name: gacha_config
SELECT title, description, starts_at, ends_at, enabled FROM draw_pool_config WHERE kind=?

-- name: close_shared_pool
UPDATE draw_pool_config SET enabled=0 WHERE kind=?

-- name: update_gacha_config
UPDATE draw_pool_config SET title=?, description=?, starts_at=?, ends_at=?, enabled=? WHERE kind=?

-- name: begin_pool_snapshot
START TRANSACTION

-- name: activity_party_members
SELECT s.char_id, COALESCE((
    SELECT CAST(l.value AS SIGNED) FROM character_instance_nodes a
    JOIN character_instance_nodes l ON (l.user_id,l.char_id,l.serial_no,l.parent) =
                                       (a.user_id,a.char_id,a.serial_no,a.node)
    WHERE (a.user_id,a.char_id,a.serial_no)=(s.user_id,s.char_id,s.serial_no)
    AND a.parent=0 AND a.field='awake_param' AND l.field='lv' AND l.kind='integer'
), 0) FROM character_formation f
JOIN character_formation_slots s ON s.user_id=f.user_id AND s.tbl_id=f.equip_tbl_id
JOIN character_instances c ON (c.user_id,c.char_id,c.serial_no)=(s.user_id,s.char_id,s.serial_no)
WHERE f.user_id=? AND s.position BETWEEN 0 AND 4
AND NOT EXISTS (SELECT 1 FROM stored_characters r
                WHERE (r.user_id,r.char_id,r.serial_no)=(s.user_id,s.char_id,s.serial_no))
ORDER BY s.position

-- name: activity_party_grace_effects
SELECT CAST(e.value AS SIGNED), CAST(rank_node.value AS SIGNED)
FROM character_formation f
JOIN character_formation_slots s ON s.user_id=f.user_id AND s.tbl_id=f.equip_tbl_id
JOIN character_instance_nodes a ON (a.user_id,a.char_id,a.serial_no)=(s.user_id,s.char_id,s.serial_no)
JOIN character_instance_nodes g ON (g.user_id,g.char_id,g.serial_no,g.parent)=(a.user_id,a.char_id,a.serial_no,a.node)
JOIN character_instance_nodes e ON (e.user_id,e.char_id,e.serial_no,e.parent)=(g.user_id,g.char_id,g.serial_no,g.node)
JOIN character_instance_nodes rank_node ON (rank_node.user_id,rank_node.char_id,rank_node.serial_no,rank_node.parent)=
                                          (g.user_id,g.char_id,g.serial_no,g.node)
WHERE f.user_id=? AND s.position BETWEEN 0 AND 4
AND a.parent=0 AND a.field='grace' AND e.field='em_effect_id' AND e.kind='integer'
AND rank_node.field='em_rarity' AND rank_node.kind='integer'
AND NOT EXISTS (SELECT 1 FROM stored_characters r
                WHERE (r.user_id,r.char_id,r.serial_no)=(s.user_id,s.char_id,s.serial_no))

-- name: initialize_login_rewards
CREATE TABLE IF NOT EXISTS login_rewards (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    period CHAR(7) NOT NULL,
    ordinal INTEGER NOT NULL CHECK(ordinal BETWEEN 1 AND 31),
    kind VARCHAR(16) NOT NULL,
    amount INTEGER NOT NULL CHECK(amount > 0),
    revision CHAR(32) NOT NULL,
    UNIQUE KEY uq_login_rewards(period, ordinal)
) ENGINE=InnoDB

-- name: login_rewards_month
SELECT ordinal,kind,amount,revision FROM login_rewards WHERE period=? ORDER BY ordinal

-- name: login_rewards_clear
DELETE FROM login_rewards WHERE period=?

-- name: login_rewards_insert
INSERT INTO login_rewards(period,ordinal,kind,amount,revision) VALUES (?,?,?,?,?)
ON DUPLICATE KEY UPDATE kind=VALUES(kind), amount=VALUES(amount), revision=VALUES(revision)

-- name: initialize_gift_revision
CREATE TABLE IF NOT EXISTS gift_revision (
    id INTEGER PRIMARY KEY, revision BIGINT NOT NULL
) ENGINE=InnoDB

-- name: initialize_gift_materials
CREATE TABLE IF NOT EXISTS gift_materials (
    id INTEGER PRIMARY KEY, category INTEGER NOT NULL, icon INTEGER NOT NULL,
    price INTEGER NOT NULL, anitama INTEGER NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL
) ENGINE=InnoDB

-- name: initialize_gift_campaigns
CREATE TABLE IF NOT EXISTS gift_campaigns (
    id CHAR(32) PRIMARY KEY, position_no INTEGER NOT NULL, kind VARCHAR(16) NOT NULL,
    title TEXT NOT NULL, msg TEXT NOT NULL, starts INTEGER NOT NULL, ends INTEGER NOT NULL,
    offline_days INTEGER NOT NULL
) ENGINE=InnoDB

-- name: initialize_gift_rewards
CREATE TABLE IF NOT EXISTS gift_rewards (
    campaign CHAR(32) NOT NULL, ordinal INTEGER NOT NULL, kind VARCHAR(16) NOT NULL,
    resource_id INTEGER NOT NULL, amount INTEGER NOT NULL, unit_level INTEGER NOT NULL,
    PRIMARY KEY(campaign, ordinal)
) ENGINE=InnoDB

-- name: seed_gift_revision
INSERT IGNORE INTO gift_revision(id,revision) VALUES(1,0)

-- name: begin_gift_snapshot
START TRANSACTION

-- name: gift_revision
SELECT revision FROM gift_revision WHERE id=1

-- name: gift_advance
UPDATE gift_revision SET revision=revision+1 WHERE id=1

-- name: gift_campaigns
SELECT id,kind,title,msg,starts,ends,offline_days FROM gift_campaigns ORDER BY position_no

-- name: gift_active
SELECT id,kind,title,msg,starts,ends,offline_days FROM gift_campaigns WHERE starts<=? AND ends>? ORDER BY position_no

-- name: gift_qualified
SELECT id FROM gift_campaigns WHERE kind='return' AND starts<=? AND ends>? AND offline_days<=?

-- name: scheduled_character_rewards
SELECT c.id,r.ordinal,r.unit_level FROM gift_campaigns c
JOIN gift_rewards r ON r.campaign=c.id
WHERE c.ends>? AND r.kind='character' AND r.resource_id=?
ORDER BY c.position_no,r.ordinal

-- name: gift_rewards
SELECT kind,resource_id,amount,unit_level FROM gift_rewards WHERE campaign=? ORDER BY ordinal

-- name: gift_inventory_materials
SELECT DISTINCT evo_item_id, ctgry_id, icon_id, price, anitama, evolveitem_name, evolveitem_message
FROM evolution_items

-- name: gift_materials
SELECT id,category,icon,price,anitama,name,description FROM gift_materials ORDER BY id

-- name: gift_clear_campaigns
DELETE FROM gift_campaigns

-- name: gift_retire_eligibility
DELETE FROM activity_progress WHERE metric IN (?, ?)

-- name: gift_clear_rewards
DELETE FROM gift_rewards

-- name: gift_clear_materials
DELETE FROM gift_materials

-- name: gift_insert_campaign
INSERT INTO gift_campaigns VALUES (?,?,?,?,?,?,?,?)

-- name: gift_insert_reward
INSERT INTO gift_rewards VALUES (?,?,?,?,?,?)

-- name: gift_insert_material
INSERT INTO gift_materials VALUES (?,?,?,?,?,?,?)

-- name: gift_item_balance
SELECT num,use_item_id FROM player_items WHERE user_id=? AND item_id=?

-- name: seed_item_definition
INSERT INTO item_master (item_id,use_item_id,name,txt,ctgry_id,icon_id) VALUES (?,?,?,?,?,?) ON DUPLICATE KEY UPDATE item_id=item_id

-- name: lock_login_device
INSERT INTO mobage_devices (device_id,user_id) VALUES (?, '')
ON DUPLICATE KEY UPDATE device_id=device_id

-- name: bound_login_device
SELECT user_id,session_id FROM mobage_devices WHERE device_id=? AND user_id<>'' FOR UPDATE

-- name: consumed_item_type
SELECT use_item_id FROM player_items WHERE user_id=? AND item_id=?

-- name: grant_balance
SELECT num,use_item_id FROM player_items WHERE user_id=? AND item_id=? FOR UPDATE
