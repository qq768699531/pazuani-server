"""Android 6.3.0 shop inventory and soul-orb exchange."""
# MyPageAnitamaExchange 按 exchange_type 选页，按 em_exchange_type 选面板。
# CPanelBase.setRemain (0x718364) 用负上限隐藏次数，零表示已兑完。
# [资料来源](../../docs/SOURCES.md#赠礼与抽取)

from enum import IntEnum
import re

from database import evolution_materials, gift_store
from database.gacha import GachaTransaction
from game import gacha, gifts, server_clock, shop_limits, wallet
from game.event_boards import number


class ItemType(IntEnum):
    """INetReqBillItem.ItemType, separate from GlobalWork.UserItemType."""
    MORALE_RECOVEY = 1
    MORALE_RECOVEY_3 = 2
    MORALE_RECOVEY_5 = 3
    MORALE_RECOVEY_10 = 4
    REVIVAL = 5
    REVIVAL_3 = 6
    REVIVAL_5 = 7
    REVIVAL_10 = 8
    ROOM_EXTEND = 20
    BP_RECOVEY = 46
    BP_RECOVEY_3 = 47
    BP_RECOVEY_5 = 48
    BP_RECOVEY_10 = 49
    LUCKY_BAG = 60
    ADD_EVO_ITEM_MAX = 61
    ROOM_EXTEND_10 = 63


# GameGameOver.initWindow directly reads shop_items[0].price for one revival.
_PACKS = {ItemType(first + pos): (item, amount)
          for first, item in ((ItemType.REVIVAL, 1), (ItemType.MORALE_RECOVEY, 0), (ItemType.BP_RECOVEY, 12))
          for pos, amount in enumerate((1, 3, 5, 10))}
_EXPANSIONS = {ItemType.ROOM_EXTEND: (2, 1), ItemType.ROOM_EXTEND_10: (2, 10),
               ItemType.ADD_EVO_ITEM_MAX: (37, 1)}
# Current server's free weekly bag. The inclusive start and exclusive end
# identify the offer, so a stale purchase can never claim the following week.
WEEKLY_BAG = ((0, 1), (12, 1), (26, 1))


def _definition(definitions, key):
    row = definitions.get(key)
    if not row or row[0] != key or not row[1].strip():
        raise LookupError("shop item is not configured")
    return row


def items(conn):
    definitions = gift_store.items(conn)
    rows = []
    for sale, (key, amount) in _PACKS.items():
        item, name, description, category, icon = _definition(definitions, key)
        rows.append(dict(sale_item_id=int(sale), ctgry_id=category, price=0,
                         use_item_id=item, set_num=amount, icon_id=icon,
                         name=name if amount == 1 else f"{name}×{amount}", description=description))
    return rows


def weekly_items(conn):
    definitions = gift_store.items(conn)
    return [(_definition(definitions, key), amount) for key, amount in WEEKLY_BAG]


def contents(tx, user, bag, now):
    # The APK reads the list *after* applying the order. Finishing the
    # display after rollover must not claim a second bag or fail the client.
    if bag != server_clock.week_end(now) and not tx.value(user, f"bag.{bag}"):
        raise LookupError("unavailable lucky bag")
    rows = []
    for (item, name, _, _, icon), amount in weekly_items(tx.definition_connection()):
        # MyPageShopLuckyBag.Update 0x5FAD70 checks item_type 3 for usable items.
        rows.append(dict(item_type=3, item_id=item, item_name=name, icon_id=icon, item_num=amount,
                         item_level=0, item_awake=0, attribute=0))
    return {"m_contents_list": rows}


def bags(tx, user, now):
    end = server_clock.week_end(now)
    rows = contents(tx, user, end, now)["m_contents_list"]
    return {"m_bag_list": [dict(id=end, name="本サーバー無料週福袋",
                               explanation="士気薬・闘志薬大・銀鍵 各1",
                               start_date=end - 604800, end_date=end, price=0,
                               purchase_limit=1, purchase_num=tx.value(user, f"bag.{end}"),
                               icon_id=rows[-1]["icon_id"])]}


def purchase(tx, user, sale, quantity, sub, now, *, apply):
    """Only the recorded SKU determines the gift. Recheck before committing."""
    if quantity != 1 or (sale != ItemType.LUCKY_BAG and sub != -1):
        raise LookupError("invalid shop selection")
    if sale in _EXPANSIONS:
        # WaitingRoomEx and AddEvoItemMax leave the screen on bill approval.
        # INetReqUseItem is the separate, owned-voucher path.
        operation = shop_limits.expand if apply else shop_limits.check_expansion
        operation(tx, user, *_EXPANSIONS[sale])
        return
    if sale == ItemType.LUCKY_BAG:
        if sub != server_clock.week_end(now) or tx.value(user, f"bag.{sub}"):
            raise LookupError("weekly bag unavailable")
        packs = WEEKLY_BAG
    elif sale in _PACKS:
        packs = (_PACKS[sale],)
    else:
        raise LookupError("unknown shop selection")
    definitions = gift_store.items(tx.definition_connection())
    rewards = [dict(kind="item", id=_definition(definitions, key)[0], amount=amount)
               for key, amount in packs]
    if not gifts.fits(tx, user, rewards, definitions, {}):
        raise LookupError("shop destination full")
    if apply:
        for reward in rewards:
            gifts.grant(tx, user, reward, None, definitions, {}, now, None, "")
        if sale == ItemType.LUCKY_BAG:
            tx.put(user, f"bag.{sub}", 1)


# Client exchange IDs must be unique across pages. Prices and limits are
# project settings. Only definitions with a working consume path are offered.
_PRICE = 50
# Includes the eleventh recruit for both ten-draw tickets.
_TICKET_DRAWS = {3: 1, 4: 11, 14: 1, 15: 1, 22: 1, 24: 3, 29: 11}
_MATERIAL_BASE = 1_000_000
_ITEM_BASE = 2_000_000
_EXCHANGE_ITEMS = (0, 2, 3, 4, 5, 6, 7, 11, 12, 14, 15, 17, 18, 19, 22, 24, 25, 29, 37)
_EXCHANGE_PICTURES = {
    7628: "character_37", 7632: "character_39", 7634: "character_43",
    8155: "character_44", 8412: "character_49", 8642: "character_50",
}


def _characters(catalog, resources):
    from game.resource_catalog import ROOT_PATH

    by_model = {}
    for key in sorted(gacha.pool_ids(catalog)):
        if key < _MATERIAL_BASE:
            by_model.setdefault(catalog[key]["model_id"], key)
    for model, picture in _EXCHANGE_PICTURES.items():
        key = by_model.get(model)
        if key is None or re.fullmatch(r"Character [0-9]+", catalog[key]["param"]["em_name"]):
            continue
        path = f"{ROOT_PATH}/Android/UI/img_kakeracharacter/{picture}.assetbundle"
        if resources is not None and resources.configured and path not in resources.files:
            continue
        yield key, picture


def exchange_character(catalog, key, resources=None):
    if key not in dict(_characters(catalog, resources)):
        raise LookupError("unavailable exchange character")


def _offers(catalog, resources, items, materials):
    for key, picture in _characters(catalog, resources):
        param = catalog[key]["param"]
        price = _PRICE + param["anitama"]
        yield (key, 0, key, param["em_name"], catalog[key]["model_id"], param["em_attribute"],
               param["rarity_id"], picture, price)
    for definition in evolution_materials.BY_NAME.values():
        key = definition[0]
        if key in materials:
            yield _MATERIAL_BASE + key, 1, key, materials[key][4], materials[key][1], 0, 0, "", _PRICE
    # Keep a positive net cost even if the entire draw is sold automatically.
    resale = max((catalog[k]["param"]["anitama"] for k in gacha.pool_ids(catalog)), default=0)
    for key in _EXCHANGE_ITEMS:
        if key in items and items[key][0] == key and items[key][1].strip():
            price = _PRICE + _TICKET_DRAWS.get(key, 0) * resale
            yield _ITEM_BASE + key, 2, key, items[key][1], items[key][4], 0, 0, "", price


class ExchangeDestinationFull(LookupError):
    """The reward no longer fits in the player's inventory."""


def exchange(tx, user, action, data, catalog, resources):
    conn = tx.definition_connection()
    items = gift_store.items(conn)
    materials = gifts.material_map(gift_store.materials(conn))
    offers = _offers(catalog, resources, items, materials)
    if action == "exchange_anitama_execute":
        key = number(data, "em_id")
        offer = next((row for row in offers if row[0] == key), None)
        if offer is None:
            raise LookupError("unknown exchange offer")
        _, page, item, *_, price = offer
        reward = dict(kind=("character", "material", "item")[page], id=item, amount=1, level=1 if page == 0 else 0)
        if not gifts.fits(tx, user, [reward], items, materials):
            raise ExchangeDestinationFull("exchange destination full")
        after = wallet.change(tx, user, anitama=-price)
        characters = gacha.GrantBatch(GachaTransaction(conn), user, catalog)
        gifts.grant(tx, user, reward, characters, items, materials, server_clock.unix_seconds(), None, None)
        tx.add(user, f"exchange.{key}", 1)
        return dict(anitama=price, new_anitama=after["anitama"])

    page = number(data, "exchange_type", 0)
    if page not in (0, 1, 2):
        raise ValueError("invalid exchange page")
    rows = []
    for key, tab, item, name, icon, attribute, rare, picture, price in offers:
        if tab != page:
            continue
        count = tx.value(user, f"exchange.{key}")
        # CPanelBase.setRemain hides the counter only for negative limits.
        rows.append(dict(em_id=key, em_price=price, em_exchange_type=page, em_item_type=page + 1,
                         em_item_id=item, em_item_level=1, em_item_awake=0, em_item_num=1,
                         em_item_limit=-1, em_item_rank=1, item_exchange_num=count, start_date=1,
                         end_date=2147483647, attribute=attribute, rare=rare,
                         icon_id=icon, sort_id=len(rows) + 1, new_flag=not count,
                         name=name, em_picture_name=picture))
    return dict(m_exchange_list=rows, m_user_anitama=(tx.wallet_balance(user) or (0, 0))[1])
