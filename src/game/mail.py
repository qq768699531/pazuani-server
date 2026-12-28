"""本地邮件领域；原服务端排序、分页、投递和奖励规则未确认。

调用方负责身份验证、初始化存档表、共享钱包表和本模块附件表，以及 HTTP 映射。
分页从 1 开始，每页 20 条，按接收时间文本及 uid 降序；空邮箱仍有第 1 页。
投递支持无附件、货币、库存道具和特殊觉醒赠将。money 和 anitama 为本次领取增量。
不存在的存档返回 None，不存在的邮件抛出 LookupError，错误参数抛出 ValueError。
"""

import database
import database.mail
from database import activities, gift_store
from database.gacha import GachaTransaction
from database.character import CharacterInventoryTransaction
from game import gifts, server_clock, gacha, shop_limits
PAGE_SIZE = 20
MAX_INT = 2 ** 31 - 1


def initialize(db):
    database.mail.initialize_mail_rewards(db)


def deliver(db, user_id, uid, subject, body, received_at, is_html, *, money=0, anitama=0):
    """本地投递；相同 uid 与内容可重试，内容冲突时不覆盖已有邮件。"""
    if (not isinstance(uid, str) or not uid
            or any(not isinstance(value, str) for value in (subject, body, received_at))
            or type(is_html) is not bool
            or any(type(value) is not int or not 0 <= value <= MAX_INT
                   for value in (money, anitama))):
        raise ValueError("invalid mail delivery")
    with database.mail.mail_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        existing = transaction.delivered_mail(user_id, uid)
        if existing is not None:
            if existing != (subject, body, received_at, int(is_html), money, anitama, None, 0):
                raise ValueError("conflicting mail delivery")
            return True
        transaction.deliver_mail(user_id, uid, subject, body, received_at, int(is_html), money, anitama)
        return True


def awakening_gift(tx, user, char, catalog):
    """One Lv1 gift on target change. The save lock covers progress and delivery."""
    reward = dict(kind="character", id=char, amount=1, level=1)
    if gifts.fits(tx, user, [reward], {}, {}):
        gacha.grant_unit(GachaTransaction(tx.definition_connection()), user, catalog, char, level=1)
        return
    from game import event_boards
    uid = f"awake-next-{char}"
    name = catalog[char]["param"]["em_name"]
    event_boards.mail_prize(tx, user, uid, "強兵計画 空き1枠が必要です", f"覚醒報酬\n{name} Lv1 ×1", 0)
    tx.put(user, "mail.character." + uid, char)


def _claim(transaction, user_id, uid=None, *, catalog=None):
    rewards = transaction.unclaimed_rewards(user_id, uid)
    # MyPageMail.Update sends every nonzero id to the network error task.
    # Separate a readable letter from its receipt before totaling ANY attachment.
    deferred = False
    if any(row[5] is not None for row in rewards):
        conn = transaction.definition_connection()
        limit = shop_limits.saved_limits(activities.Activities(conn), user_id)["storage"]
        free = limit - CharacterInventoryTransaction(conn).character_count(user_id)
        selected = []
        for row in rewards:
            if row[5] is not None:
                if free <= 0:
                    deferred = True
                    continue
                free -= 1
            selected.append(row)
        rewards = selected
    money = sum(row[1] for row in rewards)
    anitama = sum(row[2] for row in rewards)
    if money > MAX_INT or anitama > MAX_INT:
        raise OverflowError("mail reward limit exceeded")
    attachments = [dict(kind="item", id=row[3], amount=row[4]) for row in rewards if row[3] is not None]
    # Only server-issued, unopened reward rows can select an attachment.
    pending = [row[5] for row in rewards if row[5] is not None]
    if attachments or pending:
        conn = transaction.definition_connection()
        tx = activities.Activities(conn)
        characters = []
        for char in pending:
            if not char or not gifts.available(char, (catalog or {}).get(char)):
                raise OverflowError("mail character unavailable")
            characters.append(dict(kind="character", id=char, amount=1, level=1))
        items = gift_store.items(conn) if attachments else {}
        if any(r["id"] not in items or items[r["id"]][0] != r["id"] for r in attachments):
            raise OverflowError("mail item unavailable")
        try:
            if attachments and not gifts.fits(tx, user_id, attachments, items, {}):
                raise OverflowError("mail item limit exceeded")
        except ValueError as exc:
            raise OverflowError("mail item definition changed") from exc
        if characters:
            batch = gacha.GrantBatch(GachaTransaction(conn), user_id, catalog)
            for reward in characters:
                batch.grant(reward["id"], level=reward["level"])
        for attachment in attachments:
            gifts.grant(tx, user_id, attachment, None, items, {}, server_clock.unix_seconds(), None, "")
    if money or anitama:
        wallet = transaction.wallet_balance(user_id)
        old_money, old_anitama = wallet if wallet is not None else (0, 0)
        if old_money + money > MAX_INT or old_anitama + anitama > MAX_INT:
            raise OverflowError("wallet limit exceeded")
        if wallet is None:
            transaction.create_wallet(user_id, money, anitama)
        else:
            transaction.update_wallet_balance(user_id, old_money + money, old_anitama + anitama)
    transaction.mark_rewards_claimed(user_id, rewards)
    return money, anitama, bool(attachments), bool(pending), deferred


def count(db, user_id):
    with database.mail.mail_transaction(db) as transaction:
        row = transaction.unread_count(user_id)
        return None if row is None else {"notOpenNum": row[0]}


def list_mail(db, user_id, page):
    if type(page) is not int or not 1 <= page < 2 ** 31:
        raise ValueError("invalid mail page")
    with database.mail.mail_transaction(db) as transaction:
        if not transaction.save_exists(user_id):
            return None
        total, unread = transaction.mail_counts(user_id)
        pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        rows = transaction.mail_page(user_id, PAGE_SIZE, (page - 1) * PAGE_SIZE)
        return {
            "mailList": [
                {"read": bool(opened), "receive": received_at, "subject": subject, "uid": uid}
                for opened, received_at, subject, uid in rows
            ],
            "pageNo": page, "pageNum": pages, "newMailNum": unread,
        }


def open_mail(db, user_id, uid, *, catalog=None):
    if not isinstance(uid, str) or not uid:
        raise ValueError("invalid mail uid")
    with database.mail.mail_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        row = transaction.mail_content(user_id, uid)
        if row is None:
            raise LookupError("mail not found")
        money, anitama, updated_items, updated_characters, deferred = _claim(transaction, user_id, uid, catalog=catalog)
        body = row[1]
        if deferred:
            body = "【未受領】武将所持枠が満杯です。\n1枠空けて再度開いてください。\n\n" + body
        else:
            transaction.mark_mail_opened(user_id, uid)
        return {
            "mail": {"subject": row[0], "body": body, "isHTML": bool(row[2])},
            "money": money, "anitama": anitama, "updateChara": updated_characters,
            "updateItem": updated_items, "updateEvo": False, "gachaPossible": False,
            "getAdvPartStageNameList": [], "getAdvPartCharaNameList": [],
        }


def open_all(db, user_id, *, catalog=None):
    with database.mail.mail_transaction(db, write=True) as transaction:
        if not transaction.save_exists(user_id):
            return None
        money, anitama, _, _, _ = _claim(transaction, user_id, catalog=catalog)
        transaction.mark_all_mail_opened(user_id)
        return {
            "money": money, "anitama": anitama, "gachaPossible": False,
            "getAdvPartStageNameList": [], "getAdvPartCharaNameList": [],
        }
