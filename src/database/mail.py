from .core import StorageConflict
from contextlib import contextmanager
from .core import _require_save, _sql, _write_transaction, connect
from .inventory import InventoryTransaction

def initialize_mail_rewards(path):
    with _write_transaction(path) as connection:
        connection.execute(
            _sql("initialize_mail_rewards_01")
        )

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
        self._connection.execute(
            _sql("mailtransaction_deliver_mail_01"),
            (user_id, uid, subject, body, received_at, is_html)
        )
        self.add_mail_reward(user_id, uid, money, anitama, item_id, item_num)

    def add_mail_reward(self, user_id, uid, money, anitama, item_id, item_num):
        if self._connection.execute(
            _sql("mailtransaction_add_mail_reward_01"), (user_id, uid)
        ).fetchone() is None:
            raise StorageConflict("mail not found")
        self._connection.execute(
            _sql("mailtransaction_add_mail_reward_02"),
            (user_id, uid, money, anitama, item_id, item_num)
        )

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
        return self._connection.execute(
            _sql("mailtransaction_mail_content_01"), (user_id, uid)
        ).fetchone()

    def mark_mail_opened(self, user_id, uid):
        self._connection.execute(
            _sql("mailtransaction_mark_mail_opened_01"),
            (user_id, uid)
        )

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
