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

-- name: update_picture_preference_01
INSERT INTO player_preferences (user_id, awake_picture) VALUES (?, ?) ON DUPLICATE KEY UPDATE awake_picture = VALUES(awake_picture)

-- name: update_remote_preferences_01
INSERT INTO player_preferences (user_id, rem_gacha, rem_gacha_10, rem_gacha_boss, rem_battle, rem_friend, rem_help, rem_evo) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON DUPLICATE KEY UPDATE rem_gacha = VALUES(rem_gacha), rem_gacha_10 = VALUES(rem_gacha_10), rem_gacha_boss = VALUES(rem_gacha_boss), rem_battle = VALUES(rem_battle), rem_friend = VALUES(rem_friend), rem_help = VALUES(rem_help), rem_evo = VALUES(rem_evo)

-- name: initialize_wallets_01
CREATE TABLE IF NOT EXISTS player_wallets (user_id VARCHAR(256) PRIMARY KEY,
    money BIGINT NOT NULL CHECK(money BETWEEN 0 AND 2147483647),
    anitama BIGINT NOT NULL CHECK(anitama BETWEEN 0 AND 2147483647)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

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

-- name: recoverytransaction_save_01
INSERT INTO player_recovery VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON DUPLICATE KEY UPDATE stamina=VALUES(stamina), stamina_anchor=VALUES(stamina_anchor), bp=VALUES(bp), bp_anchor=VALUES(bp_anchor)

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

-- name: create_boss_offer
CREATE TABLE IF NOT EXISTS boss_offer (
    id INTEGER PRIMARY KEY CHECK(id=1),
    price INTEGER CHECK(price BETWEEN 0 AND 2147483647),
    stock INTEGER CHECK(stock BETWEEN 0 AND 2147483647)) ENGINE=InnoDB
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

-- name: initialize_character_settings
CREATE TABLE IF NOT EXISTS character_settings (user_id VARCHAR(256) NOT NULL,
    char_id BIGINT NOT NULL CHECK(char_id BETWEEN 0 AND 2147483647),
    auto_sell BIGINT NOT NULL DEFAULT 0 CHECK(auto_sell IN (0, 1)),
    auto_awake BIGINT NOT NULL DEFAULT 0 CHECK(auto_awake IN (0, 1)),
    is_high_resolution BIGINT NOT NULL DEFAULT 0 CHECK(is_high_resolution IN (0, 1)), PRIMARY KEY(user_id, char_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: update_character_settings
INSERT INTO character_settings (user_id, char_id, auto_sell, auto_awake) VALUES (?, ?, ?, ?) ON DUPLICATE KEY UPDATE auto_sell = VALUES(auto_sell), auto_awake = VALUES(auto_awake)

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

-- name: backfill_character_history
INSERT INTO draw_serials(user_id, char_id, last_serial)
SELECT user_id, char_id, MAX(serial_no) FROM character_instances GROUP BY user_id, char_id
ON DUPLICATE KEY UPDATE last_serial = GREATEST(draw_serials.last_serial, VALUES(last_serial))

-- name: initialize_character_encounters
CREATE TABLE IF NOT EXISTS character_encounters (
    user_id VARCHAR(256) NOT NULL,
    char_id BIGINT NOT NULL, PRIMARY KEY(user_id, char_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: record_character_encounter
INSERT IGNORE INTO character_encounters VALUES (?, ?)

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

-- name: inventorytransaction_ensure_wallet_01
INSERT IGNORE INTO player_wallets (user_id, money, anitama) VALUES (?, 0, 0)

-- name: initialize_mail_rewards_01
CREATE TABLE IF NOT EXISTS mail_rewards (user_id VARCHAR(256) NOT NULL,
    uid VARCHAR(256) NOT NULL,
    money BIGINT NOT NULL CHECK(money BETWEEN 0 AND 2147483647),
    anitama BIGINT NOT NULL CHECK(anitama BETWEEN 0 AND 2147483647),
    claimed BIGINT NOT NULL CHECK(claimed IN (0, 1)), PRIMARY KEY (user_id, uid)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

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

-- name: restauranttransaction_update_restaurant_fullness_01
INSERT INTO restaurant_state (user_id, manpuku_rate) VALUES (?, ?) ON DUPLICATE KEY UPDATE manpuku_rate = VALUES(manpuku_rate)

-- name: restauranttransaction_record_restaurant_home_01
INSERT INTO restaurant_state (user_id, last_home_at, realtime_countdown_end) VALUES (?, ?, ?) ON DUPLICATE KEY UPDATE last_home_at = VALUES(last_home_at), realtime_countdown_end = VALUES(realtime_countdown_end)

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

-- name: reset_changed_restaurant_leader
UPDATE restaurant_state SET manpuku_rate=0
WHERE user_id=? AND NOT EXISTS (
    SELECT 1 FROM character_formation_slots f
    WHERE f.user_id=restaurant_state.user_id AND f.tbl_id=0 AND f.position=0
      AND f.char_id <=> ? AND f.serial_no <=> ?
)

-- name: characterinventorytransaction_replace_formation_01
INSERT IGNORE INTO character_formation_tables VALUES (?, ?)

-- name: characterinventorytransaction_select_formation_01
INSERT INTO character_formation VALUES (?, ?) ON DUPLICATE KEY UPDATE equip_tbl_id = VALUES(equip_tbl_id)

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

-- name: consume_recovery_item
UPDATE player_items SET num=num-?1 WHERE user_id=?2 AND item_id=?3 AND num>=?1

-- name: initialize_activity
CREATE TABLE IF NOT EXISTS activity_progress (
    user_id VARCHAR(256) NOT NULL,
    metric VARCHAR(480) NOT NULL,
    value BIGINT NOT NULL CHECK(value BETWEEN 0 AND 2147483647),
    PRIMARY KEY (user_id, metric)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: activity_put
INSERT INTO activity_progress VALUES (?, ?, ?)
ON DUPLICATE KEY UPDATE value=VALUES(value)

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

-- name: activity_retry
SELECT receipt, mode, sale, quantity, sub FROM local_orders
WHERE user_id=? AND request_key IS NULL AND mode=? AND sale=? AND quantity=? AND sub=? AND created>?
AND NOT EXISTS (
    SELECT 1 FROM activity_progress a WHERE a.user_id=local_orders.user_id
    AND a.metric=CONCAT('bank.canceled.', local_orders.receipt))
AND (mode!='item' OR NOT EXISTS (
    SELECT 1 FROM activity_progress a WHERE a.user_id=local_orders.user_id
    AND a.metric=CONCAT('item.applied.', local_orders.receipt)))
AND (mode='item' OR NOT EXISTS (
    SELECT 1 FROM gacha_draws g WHERE g.user_id=local_orders.user_id
    AND g.request_id=CONCAT('bill:', local_orders.receipt)))
ORDER BY created DESC LIMIT 1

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

-- name: initialize_training
CREATE TABLE IF NOT EXISTS training_runs (
    user_id VARCHAR(256) PRIMARY KEY,
    active_key VARCHAR(256),
    clears BIGINT NOT NULL DEFAULT 0
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: training_start
INSERT INTO training_runs(user_id, active_key) VALUES (?, ?)
ON DUPLICATE KEY UPDATE active_key = VALUES(active_key)

-- name: initialize_builtin_helpers
CREATE TABLE IF NOT EXISTS builtin_helpers (user_id VARCHAR(256) PRIMARY KEY) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_friend_ids
CREATE TABLE IF NOT EXISTS friend_ids (
    user_id VARCHAR(256) PRIMARY KEY,
    public_id BIGINT UNIQUE NOT NULL CHECK(public_id BETWEEN 1 AND 2147483647)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: friend_assign
INSERT IGNORE INTO friend_ids(user_id, public_id) VALUES (?, ?)

-- name: add_pending_friend_request
INSERT IGNORE INTO pending_friend_requests (recipient_id, sender_id)
SELECT recipient.user_id, sender.user_id FROM player_saves AS recipient, player_saves AS sender
WHERE recipient.user_id = ? AND sender.user_id = ? AND recipient.user_id <> sender.user_id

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

-- name: update_tutorial_topics_01
INSERT INTO tutorial_topics (user_id, seen) SELECT user_id, ? FROM player_saves WHERE user_id = ? ON DUPLICATE KEY UPDATE seen = seen | VALUES(seen)

-- name: initialize_item_master
CREATE TABLE IF NOT EXISTS item_master (
    item_id BIGINT PRIMARY KEY,
    use_item_id BIGINT NOT NULL,
    name TEXT NOT NULL,
    txt TEXT NOT NULL,
    ctgry_id BIGINT NOT NULL,
    icon_id BIGINT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: put_item_01
INSERT INTO player_items (user_id, item_id, num, use_item_id, name, txt, ctgry_id, icon_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON DUPLICATE KEY UPDATE num=VALUES(num), use_item_id=VALUES(use_item_id), name=VALUES(name), txt=VALUES(txt), ctgry_id=VALUES(ctgry_id), icon_id=VALUES(icon_id)

-- name: set_tutorial_bp_01
INSERT INTO tutorial_bp (user_id, remaining, consumed) VALUES (?, ?, ?) ON DUPLICATE KEY UPDATE remaining = VALUES(remaining), consumed = VALUES(consumed)

-- name: consume_tutorial_bp_02
INSERT INTO tutorial_bp (user_id, remaining, consumed) VALUES (?, 0, 1) ON DUPLICATE KEY UPDATE remaining = 0, consumed = 1

-- name: record_story_played_01
INSERT IGNORE INTO story_played (user_id, adv_part_id, event_type) VALUES (?, ?, ?)

-- name: create_save_01
INSERT IGNORE INTO player_saves (user_id, character_id) VALUES (?, ?)

-- name: initialize_starter_selections
CREATE TABLE IF NOT EXISTS starter_selections (user_id VARCHAR(256) PRIMARY KEY,
    selection BIGINT NOT NULL CHECK(selection BETWEEN 0 AND 2)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_commander_experience
CREATE TABLE IF NOT EXISTS commander_experience (user_id VARCHAR(256) PRIMARY KEY,
    experience TEXT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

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
    chara_id INTEGER NOT NULL CHECK(chara_id > 0),
    start_date INTEGER NOT NULL,
    end_date INTEGER NOT NULL,
    atk_rate DOUBLE NOT NULL CHECK(atk_rate > 1),
    normal_stage INTEGER NOT NULL CHECK(normal_stage IN (0, 1)),
    bigboss_stage INTEGER NOT NULL CHECK(bigboss_stage IN (0, 1)),
    survival_stage INTEGER NOT NULL CHECK(survival_stage IN (0, 1)),
    tough_enemy_stage INTEGER NOT NULL CHECK(tough_enemy_stage IN (0, 1)),
    PRIMARY KEY(chara_id, start_date),
    CHECK(start_date < end_date)
) ENGINE=InnoDB

-- name: seed_chara_boost_revision
INSERT IGNORE INTO chara_boost_revision(id, revision) VALUES (1, 0)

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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: create_mobage_account
INSERT INTO mobage_accounts () VALUES ()

-- name: mobage_login
INSERT INTO mobage_devices(device_id, user_id, session_id) VALUES (?, ?, ?)
ON DUPLICATE KEY UPDATE user_id = VALUES(user_id), session_id = VALUES(session_id)

-- name: initialize_account_display_names
CREATE TABLE IF NOT EXISTS account_display_names (
    user_id VARCHAR(256) PRIMARY KEY,
    display_name TEXT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: account_display_name_initialize
INSERT IGNORE INTO account_display_names (user_id, display_name) VALUES (?, ?)

-- name: initialize_tutorial_resource_uses
CREATE TABLE IF NOT EXISTS tutorial_resource_uses (user_id VARCHAR(256) PRIMARY KEY,
    bp_after BIGINT NOT NULL CHECK(bp_after >= 0),
    damage BIGINT,
    medal_boost_rate DOUBLE) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: initialize_home_migrations
CREATE TABLE IF NOT EXISTS home_state_migrations (user_id VARCHAR(256) PRIMARY KEY,
    snapshot_hash TEXT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin

-- name: delete_save_01
SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()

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

-- name: draw_weights
SELECT char_id, weight FROM draw_members WHERE kind=? ORDER BY sequence_no

-- name: insert_draw_entry
INSERT INTO draw_members(kind,char_id,weight) VALUES (?, ?, ?)

-- name: list_draw_configs
SELECT kind, title, description, starts_at, ends_at, enabled FROM draw_pool_config ORDER BY sequence_no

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

-- name: character_source
FROM characters c JOIN character_parameters p ON p.id = c.id
LEFT JOIN stars s ON s.star_id = c.star_id
LEFT JOIN character_special_overrides o ON o.id = c.id
WHERE (?1 = '' OR instr(lower(c.name), lower(?1)) > 0 OR CAST(c.id AS CHAR) = ?1 OR CAST(c.collection_no AS CHAR) = ?2)
AND c.id NOT IN (SELECT excluded_id FROM JSON_TABLE(?3, '$[*]' COLUMNS (excluded_id BIGINT PATH '$')) AS exclusions)
AND (?4 IS NULL OR p.em_attribute = ?4)
AND (?5 IS NULL OR COALESCE(CAST(JSON_EXTRACT(?6, CONCAT('$."', c.star_id, '"')) AS SIGNED), s.star_level) = ?5)
AND (?7 IS NULL OR c.id >= ?7) AND (?8 IS NULL OR c.id <= ?8)
AND (?9 IS NULL OR c.collection_no >= ?9) AND (?10 IS NULL OR c.collection_no <= ?10)

-- name: list_characters
SELECT c.id, c.name, c.star_id,
       COALESCE(CAST(JSON_EXTRACT(?6, CONCAT('$."', c.star_id, '"')) AS SIGNED), s.star_level) AS display_level, p.em_attribute,
       p.special_id, p.skill_1, p.skill_2, p.skill_3, p.skill_4,
       o.geo, o.attribute, o.icon_id, o.effect_id, c.collection_no
{source}
ORDER BY {order}, c.id LIMIT ? OFFSET ?

-- name: update_grace_capability
INSERT INTO character_grace_capabilities (char_id, max_slots) VALUES (?, ?)
ON DUPLICATE KEY UPDATE max_slots=VALUES(max_slots)

-- name: update_special_override
INSERT INTO character_special_overrides (id, geo, attribute, icon_id, effect_id) VALUES (?, ?, ?, ?, ?)
ON DUPLICATE KEY UPDATE geo=VALUES(geo), attribute=VALUES(attribute),
icon_id=VALUES(icon_id), effect_id=VALUES(effect_id)

-- name: upsert_story_character
INSERT INTO story_characters (id, name, model_id, star_id) VALUES (?, ?, ?, ?) ON DUPLICATE KEY UPDATE name=VALUES(name), model_id=VALUES(model_id), star_id=VALUES(star_id)

-- name: initialize_login_rewards
CREATE TABLE IF NOT EXISTS login_rewards (
    period CHAR(7) NOT NULL,
    ordinal INTEGER NOT NULL CHECK(ordinal BETWEEN 1 AND 31),
    kind VARCHAR(16) NOT NULL,
    amount INTEGER NOT NULL CHECK(amount > 0),
    revision CHAR(32) NOT NULL,
    PRIMARY KEY(period, ordinal)
) ENGINE=InnoDB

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
