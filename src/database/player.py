from .core import TUTORIAL_CLEAR, _require_save, _sql, connect
from .inventory import inventory_transaction
from . import chara_boost, gift_store


# 来源和暂定字段见 docs/GIFTS.md 与 docs/SHOP_LIVE.md。库存 ID、名称、图标、日文说明。
BIG_BOSS_TICKET = 10
BIG_BOSS_TICKET_ICON = 54
BLACK_SCROLL = 22
ITEM_DEFINITIONS = (
    (0, "士気回復薬", 45, "士気を最大まで回復させます。"),
    (1, "不屈の薬", 46, "「不屈の薬」を使用し、バトルを続けます。"),
    (2, "拠点拡張", 47, "拠点を５マス拡張します。"),
    (3, "召集令状", 48, "１枚でレアガチャを１回無料で回せます。"),
    (4, "大召集令状", 49, "１枚で１０連レアガチャを１回無料で回せます。"),
    (5, "説得アイテム（小）", 50, "総大将を説得し仲間にします。"),
    (6, "説得アイテム（中）", 51, "総大将を説得し仲間にします。"),
    (7, "説得アイテム（大）", 52, "総大将を説得し仲間にします。"),
    (BIG_BOSS_TICKET, "妖魔符", BIG_BOSS_TICKET_ICON, "妖魔を召喚します。"),
    (11, "闘志回復薬（小）", 55, "闘志を１回復します。"),
    (12, "闘志回復薬（大）", 56, "闘志を最大まで回復させます。"),
    (14, "金の巻物", 57, "金ガチャをまわすことができます。"),
    (15, "銀の巻物", 58, "銀ガチャをまわすことができます。"),
    (17, "不可思議な神符", 140, "１００枚でガチャを１回まわせます。"),
    (18, "幻玉", 195, "幻ガチャで使用します。"),
    (19, "強敵幻玉", 196, "強敵戦の幻ガチャで使用します。"),
    (BLACK_SCROLL, "黒の巻物", 65, "「名前付き武将確定」の黒ガチャをまわすことができます。"),
    (24, "戦国絵巻", 147, "３連の戦国ガチャを回せるガチャ券です。"),
    (25, "銅ダルマの鍵", 180, "銅の扉を開けることができます。"),
    (26, "銀ダルマの鍵", 181, "銀の錠前を開けることができます。"),
    (27, "金ダルマの鍵", 182, "金の錠前を開けることができます。"),
    (29, "大戦国絵巻", 189, "１０連戦国ガチャを回せるガチャ券です。"),
    (37, "進化アイテム所持数拡張", 47, "進化アイテム所持数を１拡張します。"),
)


def initialize_saves(db):
    chara_boost.initialize(db)
    with connect(db) as connection:
        connection.execute(_sql("seed_gift_revision"))
        # 用户暂定 use_item_id、ctgry_id 均取库存 ID。不得覆盖已编辑的定义。
        connection.executemany(_sql("seed_item_definition"), [
            (key, key, name, description, key, icon) for key, name, icon, description in ITEM_DEFINITIONS
        ])
        connection.commit()

def tutorial_pending(db, user_id):
    with connect(db) as connection:
        return connection.execute(
            _sql("tutorial_pending_01"), (user_id,)
        ).fetchone() is not None

def is_tutorial_complete(db, user_id):
    with connect(db) as connection:
        return connection.execute(
            _sql("is_tutorial_complete_01"), (user_id,)
        ).fetchone() is not None

def tutorial_status(db, user_id):
    with inventory_transaction(db) as tx:
        state = tx.tutorial_state(user_id)
    if not state:
        return {"progress": 0, "new_tutorial": False}
    pending, completed, _ = state
    return {"progress": TUTORIAL_CLEAR if completed else pending,
            "new_tutorial": pending is not None and not completed}


def tutorial_progress(db, user_id):
    return tutorial_status(db, user_id)["progress"]

def update_tutorial_progress(db, user_id, progress):
    with inventory_transaction(db, write=True) as transaction:
        updated = transaction.advance_tutorial_progress(user_id, progress)
        if updated:
            transaction.commit()
        return updated

def tutorial_topics(db, user_id):
    with connect(db) as connection:
        row = connection.execute(
            _sql("tutorial_topics_01"), (user_id,)
        ).fetchone()
        return None if row is None else row[0]

def update_tutorial_topics(db, user_id, seen):
    with inventory_transaction(db, write=True) as transaction:
        changed = transaction.add_tutorial_topics(user_id, seen)
        transaction.commit()
        return changed

def finish_first_play(db, user_id, tutorials):
    """Consume the first-play result and grant the scroll in one transaction."""
    from .activities import transaction

    with transaction(db) as tx:
        if not tx.save_exists(user_id):
            return False
        pending, complete, _ = tx.tutorial_state(user_id)
        if complete:
            return True
        run = tx.snapshot(user_id, "tutorial.battle")
        if pending != 8 or not run or run["replay"] or not run["settled"]:
            return False
        conn = tx.definition_connection()
        selection = conn.execute(_sql("starter_selection"), (user_id,)).fetchone()
        if not selection or not tutorials or selection[0] not in tutorials:
            raise LookupError("tutorial mapping unavailable")
        played = set(conn.execute(_sql("played_story_events_01"), (user_id,)))
        if not any(row["area_id"] == -1 and all((row["adv_part_id"], kind) in played for kind in (1, 2))
                   for row in tutorials[selection[0]]["stories"]):
            return False
        item = conn.execute(_sql("get_item_master"), (BLACK_SCROLL,)).fetchone()
        if not item or item[1] != BLACK_SCROLL or not item[2].strip():
            raise LookupError("tutorial scroll unavailable")
        held = gift_store.item_balance(conn, user_id, BLACK_SCROLL)
        if held and (held[1] != BLACK_SCROLL or not 0 <= held[0] < 2**31 - 1):
            return False
        if not tx.advance_tutorial_progress(user_id, TUTORIAL_CLEAR):
            return False
        gift_store.put_item(conn, user_id, BLACK_SCROLL, (held[0] if held else 0) + 1, item[1:])
        return True


def mark_tutorial_complete(db, user_id):
    """将待教程存档原子切换为完成状态，允许重复提交。"""
    with connect(db) as connection:
        connection.execute(_sql("begin_write_transaction"))
        if connection.execute(
            _sql("is_tutorial_complete_01"), (user_id,)
        ).fetchone():
            return True
        row = connection.execute(
            _sql("mark_tutorial_complete_01"), (user_id,)
        ).fetchone()
        if row is None:
            return False
        connection.execute(
            _sql("update_tutorial_progress_02"), (user_id,))
        connection.execute(
            _sql("update_tutorial_progress_03"), (user_id,))
        connection.commit()
        return True

def tutorial_character(db, user_id):
    with connect(db) as connection:
        row = connection.execute(
            _sql("tutorial_character_01"), (user_id,)
        ).fetchone()
    return row[0] if row else None

def supported_character(db, user_id):
    with connect(db) as connection:
        return supported_character_in_transaction(connection, user_id)


def supported_character_in_transaction(connection, user_id):
    row = connection.execute(_sql("supported_character_01"), (user_id,)).fetchone()
    return row[0] if row else None


def starter_selection(db, user_id):
    with connect(db) as connection:
        row = connection.execute(_sql("starter_selection"), (user_id,)).fetchone()
    return None if row is None else row[0]

def items(db, user_id):
    with connect(db) as connection:
        rows = connection.execute(
            _sql("items_01"),
            (user_id,)
        ).fetchall()
    if not rows:
        return None
    return [row for row in rows if row[0] is not None]

def put_item(db, user_id, item_id, num, use_item_id, name, txt, ctgry_id, icon_id):
    with connect(db) as connection:
        connection.execute(_sql("begin_write_transaction"))
        _require_save(connection, user_id)
        connection.execute(
            _sql("put_item_01"),
            (user_id, item_id, num, use_item_id, name, txt, ctgry_id, icon_id),
        )
        connection.commit()

def set_item_quantity(db, user_id, item_id, num):
    with connect(db) as connection:
        connection.execute(
            _sql("set_item_quantity_01"),
            (num, user_id, item_id),
        )
        connection.commit()

_MISSION_COUNTERS = (
    "max_chain_num", "sp_attack_num", "enemy_dead_num",
    "delete_block_fire_num", "delete_block_ice_num", "delete_block_storm_num",
    "delete_block_holy_num", "delete_block_magic_num", "delete_block_life_num",
)


def _mission_battle_parameters(connection, user_id):
    row = connection.execute(_sql("mission_battle_parameters_01"), (user_id,)).fetchone()
    if row is None:
        return None
    result = dict(zip(_MISSION_COUNTERS, row))
    result["defeat_enemy_array"] = [row[0] for row in connection.execute(
        _sql("mission_battle_enemies"), (user_id,))]
    return result


def mission_battle_parameters(db, user_id):
    with connect(db) as connection:
        connection.execute(_sql("inventory_transaction_01"))
        return _mission_battle_parameters(connection, user_id)

def played_story_events(db, user_id):
    with connect(db) as connection:
        return list(connection.execute(_sql("played_story_events_01"), (user_id,)))

def item_parameters(db, user_id, item_id):
    with connect(db) as connection:
        return connection.execute(
            _sql("item_parameters_01"),
            (item_id, user_id)
        ).fetchone()

def mypage_summary(reader, user_id):
    row = reader.execute(_sql("mypage_summary"), (user_id,)).fetchone()
    if row is None:
        return None
    mail, requests, stock, progress, complete, topics = row
    if progress is None:
        progress = TUTORIAL_CLEAR if complete else 0
    return {"new_mail_num": mail, "num_friend_request": requests, "numStockChara": stock,
            "saw_tutorial_topics": topics, "tutorial_step": progress, "new_tutorial": not complete}


def incoming_friend_request_count(db, user_id):
    with connect(db) as connection:
        row = connection.execute(_sql("incoming_friend_request_count"), (user_id,)).fetchone()
    return row[0] if row is not None else None


def add_pending_friend_request(db, sender_id, recipient_id):
    with connect(db) as connection:
        added = connection.execute(_sql("add_pending_friend_request"), (recipient_id, sender_id))
        connection.commit()
        return added.rowcount == 1


def unopened_mail_count(db, user_id):
    with connect(db) as connection:
        row = connection.execute(
            _sql("mailtransaction_unread_count_01"), (user_id,)
        ).fetchone()
    return row[0] if row is not None else None

def tutorial_bp(db, user_id):
    with connect(db) as connection:
        row = connection.execute(
            _sql("tutorial_bp_01"),
            (user_id,)
        ).fetchone()
    return row[0] if row is not None else None

def set_tutorial_bp(db, user_id, remaining, consumed):
    with connect(db) as connection:
        connection.execute(_sql("begin_write_transaction"))
        _require_save(connection, user_id)
        connection.execute(
            _sql("set_tutorial_bp_01"),
            (user_id, remaining, consumed),
        )
        connection.commit()

def consume_tutorial_bp(db, user_id):
    with connect(db) as connection:
        connection.execute(_sql("begin_write_transaction"))
        row = connection.execute(
            _sql("consume_tutorial_bp_01"), (user_id,)
        ).fetchone()
        if row is None or (row[0] < 1 and not row[1]):
            return False
        if not row[1]:
            connection.execute(
                _sql("consume_tutorial_bp_02"), (user_id,)
            )
        connection.commit()
        return True

def record_tutorial_boss_result(db, user_id, damage, rate):
    with connect(db) as connection:
        connection.execute(_sql("begin_write_transaction"))
        row = connection.execute(
            _sql("record_tutorial_boss_result_01"), (user_id,)
        ).fetchone()
        if row is None or not row[4]:
            return None
        if row[0] is not None:
            return row[2] if row[0] == damage and row[1] == rate else None
        connection.execute(
            _sql("record_tutorial_boss_result_02"),
            (user_id, damage, rate, row[3])
        )
        connection.commit()
        return row[3]

def record_tutorial_mission_battle(db, user_id, parameters):
    with connect(db) as connection:
        connection.execute(_sql("begin_write_transaction"))
        row = connection.execute(
            _sql("record_tutorial_mission_battle_01"), (user_id,)
        ).fetchone()
        if row is None:
            return False
        if row[0] is not None:
            return _mission_battle_parameters(connection, user_id) == parameters
        connection.execute(
            _sql("record_tutorial_mission_battle_02"),
            (user_id, *(parameters[key] for key in _MISSION_COUNTERS))
        )
        connection.executemany(
            _sql("insert_mission_battle_enemy"),
            ((user_id, position, enemy)
             for position, enemy in enumerate(parameters["defeat_enemy_array"])))
        connection.commit()
        return True

def record_story_played(db, user_id, adv_part_id, event_type):
    with connect(db) as connection:
        connection.execute(_sql("begin_write_transaction"))
        row = connection.execute(
            _sql("supported_character_01"), (user_id,)
        ).fetchone()
        if row is None:
            return False
        connection.execute(
            _sql("record_story_played_01"),
            (user_id, adv_part_id, event_type)
        )
        connection.commit()
        return True

def create_save(db, user_id, character_id):
    with connect(db) as connection:
        created = connection.execute(
            _sql("create_save_01"), (user_id, character_id)
        )
        if created.rowcount:
            connection.execute(
                _sql("create_save_02"), (user_id,)
            )
        connection.commit()

def delete_save(db, user_id):
    with connect(db) as connection:
        connection.execute(_sql("begin_write_transaction"))
        deleted = delete_save_rows(connection, user_id)
        connection.commit()
        return deleted


def delete_save_rows(connection, user_id):
    tables = (
        "mail_rewards", "player_mail", "character_formation_slots", "character_formation_tables",
        "character_formation", "character_inventory_initializations", "character_instances", "character_settings",
        "player_preferences", "player_wallets", "player_recovery", "gacha_result_nodes", "gacha_draws",
        "evolution_items", "story_gift_claims", "restaurant_state", "tutorial_pending",
        "tutorial_completed", "tutorial_topics", "story_played", "player_items", "tutorial_bp",
        "tutorial_boss_results", "tutorial_mission_battles", "tutorial_mission_enemies", "starter_selections",
        "commander_experience", "player_home_settings", "tutorial_resource_uses", "home_state_migrations",
        "character_instance_nodes", "stored_characters", "pending_friend_requests", "friendships", "friend_ids",
        "training_runs", "draw_serials", "character_encounters", "activity_progress", "activity_gifts", "local_orders",
        "battle_nodes", "builtin_helpers", "admin_mail_drafts",
    )
    existing = {row[0] for row in connection.execute(
        _sql("delete_save_01")
    )}
    for table in tables:
        if table in existing:
            connection.execute(_sql("delete_save_" + table), (user_id,))
    deleted = connection.execute(_sql("delete_save_02"), (user_id,)).rowcount
    return deleted == 1


def save_exists(db, user_id):
    with connect(db) as connection:
        return connection.execute(
            _sql("_require_save_01"), (user_id,)
        ).fetchone() is not None
