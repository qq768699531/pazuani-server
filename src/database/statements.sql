-- name: _require_save_01
SELECT 1 FROM player_saves WHERE user_id = ?

-- name: begin_write_transaction
START TRANSACTION

-- name: read_preferences_01
SELECT COALESCE(p.awake_picture, 0), COALESCE(p.rem_gacha, 0), COALESCE(p.rem_gacha_10, 0), COALESCE(p.rem_gacha_boss, 0), COALESCE(p.rem_battle, 0), COALESCE(p.rem_friend, 0), COALESCE(p.rem_help, 0), COALESCE(p.rem_evo, 0) FROM player_saves s LEFT JOIN player_preferences p ON p.user_id = s.user_id WHERE s.user_id = ?

-- name: read_wallet_balance_01
SELECT COALESCE(w.money, 0), COALESCE(w.anitama, 0) FROM player_saves s LEFT JOIN player_wallets w ON w.user_id = s.user_id WHERE s.user_id = ?

-- name: recoverytransaction_initial_bp_01
SELECT COALESCE(b.remaining, 1) FROM player_saves s JOIN tutorial_completed t ON t.user_id = s.user_id LEFT JOIN tutorial_bp b ON b.user_id = s.user_id WHERE s.user_id = ?

-- name: delete_save_gacha_result_nodes
DELETE FROM gacha_result_nodes WHERE draw_id IN (SELECT id FROM gacha_draws WHERE user_id = ?)

-- name: seed_friend_config
INSERT IGNORE INTO draw_pool_config(kind, enabled, title, description)
SELECT 'friend', 0,
       CASE title WHEN 'ローカル無料テスト' THEN '無料テスト' ELSE title END,
       CASE description WHEN '所持済み初期キャラのコピー' THEN '対象の武将から抽選' ELSE description END
FROM gacha_config WHERE id=1

-- name: close_empty_draw_pools
UPDATE draw_pool_config SET enabled=0
WHERE enabled=1 AND NOT EXISTS (
    SELECT 1 FROM draw_members e
    WHERE e.kind=CASE draw_pool_config.kind WHEN 'rare_10' THEN 'rare' ELSE draw_pool_config.kind END
)

-- name: grant_character_star
SELECT star_id FROM characters WHERE id=?

-- name: read_character_settings
SELECT s.character_id, EXISTS(SELECT 1 FROM starter_selections t WHERE t.user_id = s.user_id), EXISTS(SELECT 1 FROM draw_serials i WHERE i.user_id = s.user_id AND i.char_id = s.character_id), EXISTS(SELECT 1 FROM character_instances i WHERE i.user_id = s.user_id AND i.char_id = ? AND i.serial_no = ?), COALESCE(c.auto_sell, 0), COALESCE(c.auto_awake, 0), COALESCE(c.is_high_resolution, 0), COALESCE(r.manpuku_rate, 0), f.char_id, f.serial_no FROM player_saves s LEFT JOIN character_formation_slots f ON f.user_id = s.user_id AND f.tbl_id = 0 AND f.position = 0 LEFT JOIN character_settings c ON c.user_id = s.user_id AND c.char_id = ? LEFT JOIN restaurant_state r ON r.user_id = s.user_id WHERE s.user_id = ?

-- name: evolution_candidates
SELECT DISTINCT i.char_id FROM character_instances i
WHERE i.user_id = ? AND NOT EXISTS (
    SELECT 1 FROM stored_characters s
    WHERE (s.user_id,s.char_id,s.serial_no)=(i.user_id,i.char_id,i.serial_no))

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

-- name: remember_draw_serial
INSERT INTO draw_serials (user_id, char_id, last_serial) VALUES (?, ?, ?)
ON DUPLICATE KEY UPDATE last_serial = GREATEST(last_serial, VALUES(last_serial))

-- name: collection_owned
SELECT DISTINCT char_id FROM character_instances WHERE user_id = ?

-- name: collection_history
SELECT char_id FROM draw_serials WHERE user_id = ?1
UNION SELECT char_id FROM character_encounters WHERE user_id = ?1

-- name: inventorytransaction_deduct_evolution_items_01
UPDATE evolution_items SET evo_item_num = evo_item_num - ? WHERE user_id = ? AND evo_item_id = ?

-- name: inventorytransaction_story_gift_claim_01
SELECT gift_hash FROM story_gift_claims WHERE user_id = ? AND adv_part_id = ? AND event_type = ? AND gift_id = ?

-- name: inventory_transaction_01
START TRANSACTION

-- name: mailtransaction_delivered_mail_01
SELECT m.subject, m.body, m.received_at, m.is_html, r.money, r.anitama, r.item_id, r.item_num FROM player_mail m LEFT JOIN mail_rewards r ON r.user_id = m.user_id AND r.uid = m.uid WHERE m.user_id = ? AND m.uid = ?

-- name: mail_expire
DELETE m, r, a FROM player_mail m
LEFT JOIN mail_rewards r ON r.user_id=m.user_id AND r.uid=m.uid
LEFT JOIN activity_progress a ON a.user_id=m.user_id AND a.metric=CONCAT('mail.character.',m.uid)
WHERE m.user_id=? AND m.uid=?

-- name: mailtransaction_mark_rewards_claimed_01
UPDATE mail_rewards SET claimed = 1 WHERE user_id = ? AND uid = ?

-- name: mailtransaction_unread_count_01
SELECT count(m.uid) FROM player_saves s LEFT JOIN player_mail m ON m.user_id = s.user_id AND m.opened = 0 WHERE s.user_id = ? GROUP BY s.user_id

-- name: mailtransaction_mail_counts_01
SELECT count(*), count(CASE WHEN opened = 0 THEN 1 END) FROM player_mail WHERE user_id = ?

-- name: mailtransaction_mail_page_01
SELECT opened, received_at, subject, uid FROM player_mail WHERE user_id = ? ORDER BY received_at DESC, uid DESC LIMIT ? OFFSET ?

-- name: mailtransaction_mark_all_mail_opened_01
UPDATE player_mail m LEFT JOIN mail_rewards r ON r.user_id=m.user_id AND r.uid=m.uid
SET m.opened=1 WHERE m.user_id=? AND m.opened=0 AND (r.uid IS NULL OR r.claimed=1)

-- name: restaurant_edit_metrics
SELECT metric, value FROM activity_progress WHERE user_id = ?
AND metric IN ('meal.day','meal.decay_through','meal.paid','meal.leader','meal.serial','meal.inside')
ORDER BY metric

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

-- name: restauranttransaction_record_restaurant_exit_01
INSERT INTO restaurant_state (user_id, last_exit_at) VALUES (?, ?) ON DUPLICATE KEY UPDATE last_exit_at = VALUES(last_exit_at)

-- name: synthesis_character_in_formation
SELECT 1 FROM character_formation_slots WHERE user_id = ? AND char_id = ? AND serial_no = ? LIMIT 1

-- name: characterinventorytransaction_character_stock_01
SELECT i.char_id, i.serial_no, i.lv, i.exp, n.node, n.parent, n.field, n.kind, n.value
FROM character_instances i LEFT JOIN character_instance_nodes n
ON (n.user_id,n.char_id,n.serial_no) = (i.user_id,i.char_id,i.serial_no)
WHERE i.user_id = ? AND EXISTS(SELECT 1 FROM stored_characters r
    WHERE (r.user_id,r.char_id,r.serial_no) = (i.user_id,i.char_id,i.serial_no)) = ?
ORDER BY i.char_id, i.serial_no, n.node

-- name: storage_size
SELECT COUNT(*) FROM stored_characters WHERE user_id = ?

-- name: characterinventorytransaction_character_count_01
SELECT COUNT(*) FROM character_instances i WHERE user_id = ?
AND NOT EXISTS(SELECT 1 FROM stored_characters r WHERE (r.user_id,r.char_id,r.serial_no) =
    (i.user_id,i.char_id,i.serial_no))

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

-- name: survival_expiry
SELECT field,value FROM battle_nodes
WHERE user_id=? AND slot='survival.battle' AND parent=0 AND field IN ('settled','expires')

-- name: consume_recovery_item
UPDATE player_items SET num=num-?1 WHERE user_id=?2 AND item_id=?3 AND num>=?1

-- name: activity_item_count
SELECT num FROM player_items WHERE user_id=?1 AND item_id=?2 AND use_item_id=?2

-- name: activity_rank
SELECT 1 + COUNT(*) FROM activity_progress WHERE metric=? AND value>?

-- name: activity_ownership
SELECT char_id, COUNT(*) FROM character_instances WHERE user_id = ? GROUP BY char_id

-- name: activity_inbox
SELECT uid, sender_name, sender = recipient AS self_sent
FROM activity_gifts WHERE recipient = ? AND mode = ? AND claimed = 0 ORDER BY uid

-- name: delete_save_activity_gifts
DELETE FROM activity_gifts WHERE sender = ?1 OR recipient = ?1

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

-- name: training_start
INSERT INTO training_runs(user_id, active_key) VALUES (?, ?)
ON DUPLICATE KEY UPDATE active_key = VALUES(active_key)

-- name: training_clear
UPDATE training_runs SET active_key = NULL, clears = clears + 1 WHERE user_id = ? AND active_key IS NOT NULL

-- name: builtin_helpers
SELECT user_id FROM builtin_helpers JOIN player_saves USING(user_id) ORDER BY user_id

-- name: delete_save_friendships
DELETE FROM friendships WHERE first_id = ?1 OR second_id = ?1

-- name: friend_public_id
SELECT public_id FROM friend_ids WHERE user_id = ?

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

-- name: tutorial_management_state
SELECT p.progress, EXISTS(SELECT 1 FROM tutorial_completed c WHERE c.user_id=s.user_id),
       COALESCE(t.seen, 0)
FROM player_saves s LEFT JOIN tutorial_pending p ON p.user_id=s.user_id
LEFT JOIN tutorial_topics t ON t.user_id=s.user_id WHERE s.user_id=?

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

-- name: update_item_master
UPDATE item_master SET name=?, txt=?, ctgry_id=?, icon_id=? WHERE item_id=?

-- name: items_01
SELECT i.item_id, i.num, i.use_item_id, COALESCE(m.name, i.name), COALESCE(m.txt, i.txt),
       COALESCE(m.ctgry_id, i.ctgry_id), COALESCE(m.icon_id, i.icon_id)
FROM player_saves s LEFT JOIN player_items i ON i.user_id = s.user_id
LEFT JOIN item_master m ON m.item_id=i.item_id AND m.use_item_id=i.use_item_id
WHERE s.user_id = ? ORDER BY i.item_id

-- name: item_parameters_01
SELECT COALESCE(i.use_item_id, m.use_item_id), COALESCE(m.name, i.name), COALESCE(m.txt, i.txt),
       COALESCE(m.ctgry_id, i.ctgry_id), COALESCE(m.icon_id, i.icon_id)
FROM player_saves s LEFT JOIN player_items i ON i.user_id=s.user_id AND i.item_id=?1
LEFT JOIN item_master m ON m.item_id=?1 AND (i.item_id IS NULL OR m.use_item_id=i.use_item_id)
WHERE s.user_id=?2

-- name: tutorial_bp_01
SELECT COALESCE(b.remaining, 1) FROM player_saves s LEFT JOIN tutorial_bp b ON b.user_id = s.user_id WHERE s.user_id = ? AND (EXISTS (SELECT 1 FROM tutorial_pending p WHERE p.user_id = s.user_id) OR EXISTS (SELECT 1 FROM tutorial_completed c WHERE c.user_id = s.user_id))

-- name: consume_tutorial_bp_01
SELECT COALESCE(b.remaining, 1), COALESCE(b.consumed, 0) FROM player_saves s JOIN tutorial_pending p ON p.user_id = s.user_id LEFT JOIN tutorial_bp b ON b.user_id = s.user_id WHERE s.user_id = ?

-- name: record_tutorial_boss_result_01
SELECT r.damage, r.medal_boost_rate, r.remaining_bp, b.remaining, b.consumed FROM tutorial_pending p JOIN player_saves s ON s.user_id = p.user_id JOIN tutorial_bp b ON b.user_id = s.user_id LEFT JOIN tutorial_boss_results r ON r.user_id = s.user_id WHERE s.user_id = ?

-- name: record_tutorial_mission_battle_01
SELECT m.user_id FROM tutorial_pending p LEFT JOIN tutorial_mission_battles m ON m.user_id = p.user_id WHERE p.user_id = ? AND (EXISTS (SELECT 1 FROM tutorial_boss_results b WHERE b.user_id = p.user_id) OR EXISTS (SELECT 1 FROM tutorial_resource_uses r WHERE r.user_id = p.user_id AND r.damage IS NOT NULL))

-- name: starter_state
SELECT s.character_id, t.selection, i.user_id IS NOT NULL
FROM player_saves s LEFT JOIN starter_selections t ON t.user_id=s.user_id
LEFT JOIN character_inventory_initializations i ON i.user_id=s.user_id
WHERE s.user_id=?

-- name: create_save_01
INSERT IGNORE INTO player_saves (user_id, character_id) VALUES (?, ?)

-- name: chara_boost_remove
DELETE FROM chara_boost WHERE chara_id=? AND start_date=?

-- name: chara_boost_advance
UPDATE chara_boost_revision SET revision = revision + 1 WHERE id = 1

-- name: create_mobage_account
INSERT INTO mobage_accounts () VALUES ()

-- name: mobage_logout
UPDATE mobage_devices SET session_id = NULL WHERE device_id = ? AND session_id = ?

-- name: account_display_name_initialize
INSERT IGNORE INTO account_display_names (user_id, display_name) VALUES (?, ?)

-- name: home_display_name_initialize
UPDATE player_home_settings SET display_name = ? WHERE user_id = ? AND display_name IS NULL

-- name: create_starter_selection
INSERT INTO starter_selections (user_id, selection) VALUES (?, ?)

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

-- name: replace_draw_settings
UPDATE draw_rosters SET revision=revision+1 WHERE kind=? AND revision=?

-- name: stepup_numbers
SELECT kind FROM draw_rosters WHERE kind LIKE 'stepup%'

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

-- name: begin_gift_snapshot
START TRANSACTION

-- name: gift_advance
UPDATE gift_revision SET revision=revision+1 WHERE id=1

-- name: gift_qualified
SELECT id FROM gift_campaigns WHERE kind='return' AND starts<=? AND ends>? AND offline_days<=?

-- name: scheduled_character_rewards
SELECT c.id,r.ordinal,r.unit_level FROM gift_campaigns c
JOIN gift_rewards r ON r.campaign=c.id
WHERE c.ends>? AND r.kind='character' AND r.resource_id=?
ORDER BY c.position_no,r.ordinal

-- name: gift_inventory_materials
SELECT DISTINCT evo_item_id, ctgry_id, icon_id, price, anitama, evolveitem_name, evolveitem_message
FROM evolution_items

-- name: gift_retire_eligibility
DELETE FROM activity_progress WHERE metric IN (?, ?)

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

-- name: lock_friend_public_id
SELECT public_id FROM friend_ids WHERE user_id = ? FOR UPDATE

-- name: ensure_account
INSERT IGNORE INTO mobage_accounts(user_id) VALUES (?)
