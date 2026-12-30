"""教程进度只能前进。首次通关必须同时核对结算、剧情和黑卷发放。"""

from database import core, gift_store, player_queries as queries, tables
from database.activities import Activities
from database.inventory import InventoryTransaction
from database.commander import CommanderTransaction
from game import commander_state, recovery
from game.player import validate_user_id

TUTORIAL_CLEAR = 9
BOSS_HP = 100
BLACK_SCROLL = 22


def advance(tx, user_id, progress):
    if type(progress) is not int or not 0 <= progress <= TUTORIAL_CLEAR:
        raise ValueError("invalid tutorial progress")
    state = tx.tutorial_state(user_id)
    if state is None:
        return False
    pending, completed, _ = state
    if completed:
        return progress == TUTORIAL_CLEAR
    if pending is None or progress < pending:
        return False
    if progress == TUTORIAL_CLEAR:
        tx.connection.add(tables.TutorialCompleted(user_id))
        tx.connection.remove(tables.TutorialPending, user_id=user_id)
    else:
        tx.connection.change(tables.TutorialPending, dict(progress=progress), user_id=user_id)
    return True


def add_topics(tx, user_id, seen):
    if type(seen) is not int or not 0 <= seen < 2 ** 32:
        raise ValueError("invalid tutorial topics")
    return tx.connection.execute(queries.add_topics(user_id, seen)).rowcount > 0


def title_state(db, user_id):
    # 标题跳转只读一次存档，避免在两次查询之间恰好完成教程。
    with core.transaction(db, InventoryTransaction, write=False) as tx:
        state = tx.tutorial_state(user_id)
    if state is None:
        return "new"
    pending, completed, _ = state
    if completed:
        return "completed"
    return "pending" if pending is not None else None


def tutorial_status(db, user_id):
    with core.transaction(db, InventoryTransaction, write=False) as tx:
        state = tx.tutorial_state(user_id)
    if not state:
        return {"progress": 0, "new_tutorial": False}
    pending, completed, _ = state
    return {"progress": TUTORIAL_CLEAR if completed else pending,
            "new_tutorial": pending is not None and not completed}


def update_tutorial_progress(db, user_id, progress):
    with core.transaction(db, InventoryTransaction) as transaction:
        return advance(transaction, user_id, progress)


def update_tutorial_topics(db, user_id, seen):
    with core.transaction(db, InventoryTransaction) as transaction:
        return add_topics(transaction, user_id, seen)


def finish_first_play(db, user_id, tutorials):
    """Consume the first-play result and grant the scroll in one transaction."""
    with core.transaction(db, Activities) as tx:
        if not tx.save_exists(user_id):
            return False
        pending, complete, _ = tx.tutorial_state(user_id)
        if complete:
            return True
        run = tx.snapshot(user_id, "tutorial.battle")
        if pending != 8 or not run or run["replay"] or not run["settled"]:
            return False
        conn = tx.connection
        selection = conn.fetch(tables.StarterSelections, tables.StarterSelections.selection, user_id=user_id).fetchone()
        if not selection or not tutorials or selection[0] not in tutorials:
            raise LookupError("tutorial mapping unavailable")
        played = set(conn.fetch(
                        tables.StoryPlayed, tables.StoryPlayed.adv_part_id, tables.StoryPlayed.event_type,
                        order_by=(tables.StoryPlayed.event_type,), user_id=user_id))
        if not any(row["area_id"] == -1 and all((row["adv_part_id"], kind) in played for kind in (1, 2))
                   for row in tutorials[selection[0]]["stories"]):
            return False
        item = conn.fetch(tables.ItemMaster, item_id=BLACK_SCROLL).fetchone()
        if not item or item[1] != BLACK_SCROLL or not item[2].strip():
            raise LookupError("tutorial scroll unavailable")
        held = gift_store.item_balance(conn, user_id, BLACK_SCROLL)
        if held and (held[1] != BLACK_SCROLL or not 0 <= held[0] < 2**31 - 1):
            return False
        if not advance(tx, user_id, TUTORIAL_CLEAR):
            return False
        gift_store.put_item(conn, user_id, BLACK_SCROLL, (held[0] if held else 0) + 1, item[1:])
        return True


def mypage_summary(reader, user_id):
    row = reader.execute(queries.tutorial_state(user_id, home=True)).fetchone()
    if row is None:
        return None
    mail, requests, stock, progress, complete, topics = row
    if progress is None:
        progress = TUTORIAL_CLEAR if complete else 0
    return {"new_mail_num": mail, "num_friend_request": requests, "numStockChara": stock,
            "saw_tutorial_topics": topics, "tutorial_step": progress, "new_tutorial": not complete}


def consume_bp(db, user_id, commander_rules, resource_rules, *, now=None):
    with core.transaction(db, CommanderTransaction) as transaction:
        if not transaction.tutorial_pending(user_id):
            return None
        progress = commander_state.position(transaction, user_id, commander_rules)
        rules = commander_state.recovery_rules(progress.level, resource_rules)
        previous = transaction.tutorial_resource_use(user_id)
        cost = resource_rules["bp_costs"]["boss_host"] if previous is None else 0
        resources = recovery.update_in_transaction(
            transaction, user_id, rules, resource="bp" if cost else None, amount=cost, now=now)
        if resources is None:
            raise LookupError("recovery state unavailable")
        if previous is None:
            transaction.record_tutorial_resource_use(user_id, resources["bp"])
        return {"m_bp_rec_all": resources["bp_full"]}


def boss_result(db, user_id, damage, rate):
    with core.transaction(db, CommanderTransaction) as transaction:
        if not transaction.tutorial_pending(user_id):
            return None
        receipt = transaction.tutorial_resource_use(user_id)
        if receipt is None:
            return None
        if receipt[1] is None:
            transaction.record_tutorial_resource_result(user_id, damage, rate)
        elif receipt[1:] != (damage, rate):
            return None
        return receipt[0], max(0, BOSS_HP - damage)


def _tutorial(transaction, user_id):
    row = transaction.tutorial_state(user_id)
    if row is None:
        raise LookupError("player not found")
    pending, completed, topics = row
    if (completed and pending is not None) or (not completed and pending is None):
        raise ValueError("tutorial state is inconsistent")
    values = {"progress": TUTORIAL_CLEAR if completed else pending, "topics": topics}
    return {"values": values, "revision": core.revision(row), "completed": bool(completed)}


def editable_state(path, user_id):
    validate_user_id(user_id)
    with core.transaction(path, InventoryTransaction, write=False) as transaction:
        return _tutorial(transaction, user_id)


def update_tutorial(path, user_id, changes, expected, confirmed_complete=False):
    validate_user_id(user_id)
    if (not isinstance(changes, dict) or not changes or not set(changes) <= {"progress", "topics"}
            or not isinstance(expected, str) or type(confirmed_complete) is not bool):
        raise ValueError("invalid tutorial changes")
    with core.transaction(path, InventoryTransaction) as transaction:
        current = _tutorial(transaction, user_id)
        if current["revision"] != expected:
            raise ValueError("tutorial changed since it was loaded")
        if "topics" in changes:
            topics = changes["topics"]
            if (type(topics) is not int or not 0 <= topics < 2 ** 32
                    or topics | current["values"]["topics"] != topics):
                raise ValueError("tutorial topic bits can only be added")
            add_topics(transaction, user_id, topics)
        if "progress" in changes:
            if (changes["progress"] == TUTORIAL_CLEAR
                    and not current["completed"] and not confirmed_complete):
                raise ValueError("tutorial completion requires explicit confirmation")
            if not advance(transaction, user_id, changes["progress"]):
                raise ValueError("tutorial progress cannot regress")
        return _tutorial(transaction, user_id)
