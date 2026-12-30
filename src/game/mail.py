"""本地邮件领域；原服务端排序、分页、投递和奖励规则未确认。

调用方负责身份验证、初始化存档表、共享钱包表和本模块附件表，以及 HTTP 映射。
分页从 1 开始，每页 20 条，按接收时间文本及 uid 降序；空邮箱仍有第 1 页。
投递支持无附件、货币、库存道具和特殊觉醒赠将。money 和 anitama 为本次领取增量。
不存在的存档返回 None，已失效或不属于本人的邮件统一显示失效通知，错误参数抛出 ValueError。
"""

import logging

import database
import database.mail
from database import activities, gift_store
from database.gacha import GachaTransaction
from database.character import CharacterInventoryTransaction
from game import gifts, server_clock, gacha, shop_limits
PAGE_SIZE = 20
MAX_INT = 2 ** 31 - 1
UNAVAILABLE_ATTACHMENT = "現在この添付品を受け取れません。\n時間をおいて再度開いてください。"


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
    wallet = transaction.wallet_balance(user_id)
    old_money, old_anitama = wallet if wallet is not None else (0, 0)
    free = 0
    if any(row[5] is not None for row in rewards):
        conn = transaction.definition_connection()
        limit = shop_limits.saved_limits(activities.Activities(conn), user_id)["storage"]
        free = limit - CharacterInventoryTransaction(conn).character_count(user_id)

    # Preserve the grant lock order. Two first-time recipients may share
    # the same InnoDB gap if their absent item rows are locked first.
    items = (gift_store.items(transaction.definition_connection())
             if any(row[3] is not None for row in rewards) else {})
    selected = []
    item_counts = {}
    money = anitama = 0
    deferred = None
    for row in rewards:
        _, coins, orbs, item, amount, character = row
        # Validate the entire letter before reserving any space or currency.
        # Returning HTTP 409 here strands MyPageMail's global input guard.
        if character is not None and (not character or not gifts.available(character, (catalog or {}).get(character))):
            logging.warning("Mail attachment deferred: unavailable character id=%s", character)
            deferred = UNAVAILABLE_ATTACHMENT
            continue
        if character is not None and free <= 0:
            deferred = "武将所持枠が満杯です。\n1枠空けて再度開いてください。"
            continue
        if old_money + money + coins > MAX_INT or old_anitama + anitama + orbs > MAX_INT:
            deferred = "両またはあに玉の所持上限を超えます。\n所持数を減らして再度開いてください。"
            continue
        if item is not None:
            if item not in item_counts:
                held = gift_store.item_balance(transaction.definition_connection(), user_id, item)
                if item not in items or items[item][0] != item or (held and held[1] != item):
                    logging.warning("Mail attachment deferred: missing or conflicting item id=%s", item)
                    deferred = UNAVAILABLE_ATTACHMENT
                    continue
                item_counts[item] = held[0] if held else 0
            if item_counts[item] + amount > MAX_INT:
                deferred = "アイテムの所持上限を超えます。\n所持数を減らして再度開いてください。"
                continue
            item_counts[item] += amount
        if character is not None:
            free -= 1
        money += coins
        anitama += orbs
        selected.append(row)
    rewards = selected
    attachments = [dict(kind="item", id=row[3], amount=row[4]) for row in rewards if row[3] is not None]
    # Only server-issued, unopened reward rows can select an attachment.
    pending = [row[5] for row in rewards if row[5] is not None]
    if attachments or pending:
        conn = transaction.definition_connection()
        tx = activities.Activities(conn)
        if pending:
            batch = gacha.GrantBatch(GachaTransaction(conn), user_id, catalog)
            for char in pending:
                batch.grant(char, level=1)
        for attachment in attachments:
            gifts.grant(tx, user_id, attachment, None, items, {}, server_clock.unix_seconds(), None, "")
    if money or anitama:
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
            # Same notice for eviction and unknown ownership. Do not query other mailboxes.
            return _letter("お知らせ", "このメールはもう閲覧できません。\nメール一覧を開き直してください。", False)
        money, anitama, updated_items, updated_characters, deferred = _claim(transaction, user_id, uid, catalog=catalog)
        body = row[1]
        if deferred:
            # MyPageMail.Mail copies the body to UILabel.text, including line breaks.
            body = "【未受領】" + deferred + "\n\n" + body
        else:
            transaction.mark_mail_opened(user_id, uid)
        return _letter(row[0], body, bool(row[2]), money, anitama, updated_items, updated_characters)


def _letter(subject, body, html, money=0, anitama=0, updated_items=False, updated_characters=False):
    return {
        "mail": {"subject": subject, "body": body, "isHTML": html},
        "money": money, "anitama": anitama, "updateChara": updated_characters,
        "updateItem": updated_items, "updateEvo": False, "gachaPossible": False,
        "getAdvPartStageNameList": [], "getAdvPartCharaNameList": [],
    }


# 6.3.0 对非零业务码进入通用错误窗。按项目规则跳过装不下的整封信，保留附件和未读状态。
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
