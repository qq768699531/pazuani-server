"""Manage friendships through the same transactions and limits as gameplay."""

import database.activities
import friends
import numeric_rules
import server_clock
from database.admin_definitions import _user_id
from database.admin_player import revision


def _state(tx, user, rules):
    if not tx.save_exists(user):
        raise LookupError("player not found")
    linked = tx.friends(user)
    data = {"user_id": user, "capacity": friends.limits(tx, user, rules)[2],
            "friends": [{"user_id": other, "since": since} for other, since in linked.items()],
            "incoming": tx.incoming(user), "outgoing": tx.outgoing(user)}
    return {**data, "revision": revision(data)}


def detail(db, user_id):
    rules = numeric_rules.load_commander_progression(db)
    with database.activities.transaction(db) as tx:
        return _state(tx, _user_id(user_id), rules)


def change(db, user_id, target, action, expected):
    if _user_id(user_id) == _user_id(target):
        raise ValueError("不能添加自己")
    rules = numeric_rules.load_commander_progression(db)
    with database.activities.transaction(db) as tx:
        state = _state(tx, user_id, rules)
        if state["revision"] != expected:
            raise ValueError("好友关系已变更，请重新读取")
        if not tx.save_exists(target):
            raise LookupError("找不到目标玩家")
        linked = any(row["user_id"] == target for row in state["friends"])
        incoming = target in state["incoming"]
        outgoing = target in state["outgoing"]
        now = server_clock.unix_seconds()
        if action == "remove" and linked:
            tx.change(user_id, target, "delete_friend", now)
        elif action == "reject" and incoming:
            tx.cancel(target, user_id)
        elif action == "cancel" and outgoing:
            tx.cancel(user_id, target)
        elif not linked and ((action == "request" and not incoming and not outgoing)
                             or (action == "approve" and incoming)):
            if (len(state["friends"]) >= state["capacity"]
                    or len(tx.friends(target)) >= friends.limits(tx, target, rules)[2]):
                raise ValueError("好友数量已达上限")
            operation = "request_friend" if action == "request" else "approval_friend"
            if not tx.change(user_id, target, operation, now):
                raise ValueError("好友申请已失效")
        else:
            raise ValueError("当前关系不允许此操作")
        return _state(tx, user_id, rules)
