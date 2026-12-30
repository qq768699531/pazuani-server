"""Ordinary first-clear items."""
# FC2 只记载章节奖励名称。末关编号、数量和旧设计图对应的扩容道具均由项目推定。
# [资料来源](../../docs/SOURCES.md#战斗与结算)

from database import gift_store
from game import gifts, server_clock
from game.domain.numeric_rules import is_client_int


def validate(item_id):
    if type(item_id) is not int or item_id not in (2, 3):
        raise ValueError("unknown first-clear item")


def grant(tx, user, item_id):
    """Use the battle transaction so an invalid award cannot consume the first clear."""
    validate(item_id)
    items = gift_store.items(tx.definition_connection())
    props = items.get(item_id)
    if (not props or props[0] != item_id or not gifts.text(props[1]) or not props[1].strip()
            or not is_client_int(props[4], 1)):
        raise LookupError("invalid first-clear item definition")
    reward = dict(kind="item", id=item_id, amount=1)
    if not gifts.fits(tx, user, [reward], items, {}):
        raise LookupError("insufficient room for first-clear item")
    item = gifts.grant(tx, user, reward, None, items, {}, server_clock.unix_seconds(), None, "")
    # MyPageResult.Update 0x5EC498 and 0x5F033C: 0/1 use currency amounts,
    # 2 shows a character. The remaining branch reads an item name and icon.
    return dict(type=3, icon_id=item["use_item_icon"], attribute=0,
                name=item["use_item_name"], num=item["use_item_num"])
