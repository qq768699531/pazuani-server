from contextlib import contextmanager

from . import tables
from .core import StorageConflict, _require_save, _sql, connect
from .inventory import InventoryTransaction

# Android mypage_msg 686. A new delivery displaces the oldest message and its attachments.
MAIL_LIMIT = 300


class MailTransaction(InventoryTransaction):
    def delivered_mail(self, user_id, uid):
        return self._connection.execute(
            _sql("mailtransaction_delivered_mail_01"),
            (user_id, uid)
        ).fetchone()

    def deliver_mail(self, user_id, uid, subject, body, received_at, is_html, money, anitama, *,
                     item_id=None, item_num=0):
        _require_save(self._connection, user_id)
        for _, _, _, old_uid in self.mail_page(user_id, 2**31 - 1, MAIL_LIMIT - 1):
            self._connection.execute(_sql("mail_expire"), (user_id, old_uid))
        self._connection.add(tables.PlayerMail(user_id, uid, subject, body, received_at, is_html, 0))
        self.add_mail_reward(user_id, uid, money, anitama, item_id, item_num)

    def add_mail_reward(self, user_id, uid, money, anitama, item_id, item_num):
        if not self._connection.exists(tables.PlayerMail, user_id=user_id, uid=uid):
            raise StorageConflict("mail not found")
        self._connection.add(tables.MailRewards(user_id, uid, money, anitama, item_id, item_num, 0))

    def unclaimed_rewards(self, user_id, uid):
        if uid is not None:
            return self._connection.execute(_sql("unclaimed_rewards_one"), (user_id, uid)).fetchall()
        return self._connection.execute(_sql("unclaimed_rewards_all"), (user_id,)).fetchall()

    def mark_rewards_claimed(self, user_id, rewards):
        self._connection.executemany(
            _sql("mailtransaction_mark_rewards_claimed_01"),
            ((user_id, reward[0]) for reward in rewards)
        )

    def unread_count(self, user_id):
        return self._connection.execute(
            _sql("mailtransaction_unread_count_01"), (user_id,)
        ).fetchone()

    def mail_counts(self, user_id):
        return self._connection.execute(
            _sql("mailtransaction_mail_counts_01"), (user_id,)
        ).fetchone()

    def mail_page(self, user_id, limit, offset):
        return self._connection.execute(
            _sql("mailtransaction_mail_page_01"),
            (user_id, limit, offset)
        ).fetchall()

    def mail_content(self, user_id, uid):
        return self._connection.fetch(
                   tables.PlayerMail, tables.PlayerMail.subject, tables.PlayerMail.body,
                   tables.PlayerMail.is_html, user_id=user_id, uid=uid).fetchone()

    def mark_mail_opened(self, user_id, uid):
        self._connection.change(tables.PlayerMail, dict(opened=1), user_id=user_id, uid=uid)

    def mark_all_mail_opened(self, user_id):
        self._connection.execute(
            _sql("mailtransaction_mark_all_mail_opened_01"),
            (user_id,)
        )

@contextmanager
def mail_transaction(path, *, write=False):
    with connect(path) as connection:
        connection.execute(_sql("begin_write_transaction") if write else _sql("inventory_transaction_01"))
        with connection:
            yield MailTransaction(connection)
