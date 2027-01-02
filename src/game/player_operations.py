"""Single-recipient operations confirmed against a saved player and item snapshot."""

from uuid import uuid4

from database import core, gift_store, player_queries
from database.mail import MailTransaction
from game import automatic_rewards, counters, gifts, mobage_account, player_edits, server_clock
from game.domain.numeric_rules import is_client_int
from game.player import validate_user_id


class Conflict(ValueError):
    pass


_SEQUENCE = "admin.player_operation"
_FIELDS = {"mail": {"subject", "body"}, "gift": {"item_id", "amount"}, "rename": {"name"}}


def search(db, term):
    if not isinstance(term, str) or not term.strip():
        raise ValueError("请输入昵称或玩家 ID")
    validate_user_id(term)
    with core.read(db) as conn:
        rows = player_queries.operator_players(conn, term, 21)
    return {"players": [dict(user_id=user, name=name, character_id=starter)
                        for user, name, starter in rows[:20]], "more": len(rows) > 20}


def _snapshot(tx, user):
    save = player_queries.player_save(tx.connection, user)
    if save is None or save.user_id != user:
        raise LookupError("找不到该玩家")
    home = tx.home_settings(user)
    account = tx.account_display_name(user)
    sequence = tx.value(user, _SEQUENCE)
    definitions = gift_store.items(tx.connection.reader(shared=True))
    quantities = player_queries.item_quantities(tx, user)
    info = dict(user_id=user, name=home[0] if home else None, character_id=save.character_id,
                account_name=account, can_rename=home is not None and account is not None,
                items=[dict(id=key, name=props[1], quantity=quantities.get(key, 0))
                       for key, props in definitions.items()])
    # A consumed gift or a deleted letter must not make an old confirmation valid again.
    info["revision"] = core.revision((info, definitions, sequence))
    return info, definitions, sequence


def target(db, user):
    validate_user_id(user)
    with core.transaction(db, MailTransaction, write=False) as tx:
        return _snapshot(tx, user)[0]


def apply(db, command):
    action = command.get("action")
    if (not isinstance(action, str) or action not in _FIELDS
            or set(command) != {"action", "user_id", "expected"} | _FIELDS[action]
            or not isinstance(command["expected"], str)):
        raise ValueError("操作参数不正确")
    user = validate_user_id(command["user_id"])
    with core.transaction(db, MailTransaction) as tx:
        info, definitions, sequence = _snapshot(tx, user)
        if info["revision"] != command["expected"]:
            raise Conflict()
        if action == "mail":
            subject, body = command["subject"], command["body"]
            player_edits.validate_mail_text(subject, body)
            if not body.strip() or "\0" in subject + body:
                raise ValueError("请填写有效的邮件正文和主题")
            if tx.mail_counts(user)[0] >= automatic_rewards.MAIL_LIMIT:
                raise ValueError("邮箱已满，未发送，以免覆盖旧邮件或附件")
            uid = "official." + uuid4().hex
            automatic_rewards.deliver_mail(tx, user, uid, subject, body, server_clock.utc_iso_timestamp(), False, 0, 0)
            result = {"uid": uid}
        elif action == "gift":
            key, amount = command["item_id"], command["amount"]
            if not is_client_int(key) or key not in definitions or not is_client_int(amount, 1):
                raise ValueError("道具或赠送数量无效")
            grant = gifts.grant_item(tx, user, key, amount, definitions[key])
            result = {"item_id": key, "quantity": grant["use_item_numNow"]}
        else:
            if not info["can_rename"]:
                raise ValueError("账号或首页昵称尚未初始化")
            result = {"name": mobage_account.rename_player(tx, user, command["name"])}
        counters.put(tx, user, _SEQUENCE, sequence + 1)
        return dict(user_id=user, action=action, **result)
