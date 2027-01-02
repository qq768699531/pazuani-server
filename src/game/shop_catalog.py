"""Android 6.3.0 shop inventory and soul-orb exchange."""
# MyPageAnitamaExchange 按 exchange_type 选页，按 em_exchange_type 选面板。
# CPanelBase.setRemain (0x718364) 用负上限隐藏次数，零表示已兑完。
# [资料来源](../../docs/SOURCES.md#赠礼与抽取)

from enum import IntEnum

from database import core, gift_store
from game import (
    character_inventory, counters, evolution_materials, gacha, gifts, server_clock, shop_limits, wallet,
)
from game.request_fields import number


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


def weekly_items(db):
    with core.read(db) as conn:
        return _weekly_items(conn)


def _weekly_items(conn):
    definitions = gift_store.items(conn)
    return [(_definition(definitions, key), amount) for key, amount in WEEKLY_BAG]


def contents(tx, user, bag, now):
    # The APK reads the list *after* applying the order. Finishing the
    # display after rollover must not claim a second bag or fail the client.
    if bag != server_clock.week_end(now) and not tx.value(user, f"bag.{bag}"):
        raise LookupError("unavailable lucky bag")
    rows = []
    for (item, name, _, _, icon), amount in _weekly_items(tx):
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
    definitions = gift_store.items(tx)
    rewards = [dict(kind="item", id=_definition(definitions, key)[0], amount=amount)
               for key, amount in packs]
    if not gifts.fits(tx, user, rewards, definitions, {}):
        raise LookupError("shop destination full")
    if apply:
        for reward in rewards:
            gifts.grant_item(tx, user, reward["id"], reward["amount"], definitions[reward["id"]])
        if sale == ItemType.LUCKY_BAG:
            counters.put(tx, user, f"bag.{sub}", 1)


# Client exchange IDs must be unique across pages. Prices and limits are
# project settings. Only definitions with a working consume path are offered.
_PRICE = 50
# Includes the eleventh recruit for both ten-draw tickets.
_TICKET_DRAWS = {3: 1, 4: 11, 14: 1, 15: 1, 22: 1, 24: 3, 29: 11}
_MATERIAL_BASE = 1_000_000
_ITEM_BASE = 2_000_000
_EXCHANGE_ITEMS = (0, 2, 3, 4, 5, 6, 7, 11, 12, 14, 15, 17, 22, 24, 25, 29, 37)
# docs/GUIDE_030.md：前三张有价签，后三张按用户决定以同系列普通六星推算。
_KING_OFFERS = (
    (8773, "古の七王・ミチナガ", 4, "character_53", 80000),
    (8526, "古の七王・ツクヨミ", 3, "character_51", 80000),
    (7630, "古の七王・アマテラス", 0, "character_46", 80000),
    (7628, "古の七王・キヨモリ", 1, "character_37", 80000),
    (7632, "古の七王・オシクマ", 3, "character_39", 80000),
    (7634, "古の七王・ナガヤオウ", 4, "character_43", 80000),
)
# docs/BILIBILI.md P4 00:47。三只装与单只装共享武将，兑换记录按商品分开。
_TRAINING_OFFERS = (
    (3_000_014, 788, 4, "character_14", 500, 3),
    (788, 788, 4, "character_05", 200, 1),
    (424, 424, 6, "character_09", 100, 1),
)


def _characters(catalog, resources):
    by_model = {}
    for key in sorted(gacha.pool_ids(catalog)):
        if key < _MATERIAL_BASE:
            by_model.setdefault(catalog[key]["model_id"], key)
    for model, name, attribute, picture, price in _KING_OFFERS:
        key = by_model.get(model)
        if key is None:
            continue
        unit = catalog[key]
        param = unit["param"]
        if (unit["star_level"] != 6 or param["model_id"] != model
                or param["em_name"] != name or param["em_attribute"] != attribute):
            continue
        if resources is not None and resources.configured and not resources.exchange_picture_available(picture):
            continue
        yield key, key, picture, price, 1
    for offer, key, stars, picture, price, amount in _TRAINING_OFFERS:
        unit = (catalog or {}).get(key)
        if (not unit or by_model.get(key) != key or unit["star_level"] != stars
                or unit["param"]["model_id"] != key or unit["param"]["em_name"].startswith("Character ")):
            continue
        if resources is not None and resources.configured and not resources.exchange_picture_available(picture):
            continue
        yield offer, key, picture, price, amount


def exchange_character(catalog, key, resources=None):
    for offer, character, *_ in _characters(catalog, resources):
        if key == offer:
            return character
    raise LookupError("unavailable exchange character")


def _offers(catalog, resources, items, materials):
    for offer, key, picture, price, amount in _characters(catalog, resources):
        param = catalog[key]["param"]
        name = param["em_name"] + (f"×{amount}" if amount > 1 else "")
        yield (offer, 0, key, name, catalog[key]["model_id"], param["em_attribute"],
               param["rarity_id"], picture, price, amount)
    ordinary = {row[0] for row in evolution_materials.BY_NAME.values()}

    def material_order(key):
        _, icon, _, _, name, _ = materials[key]
        return evolution_materials.EXCHANGE_ORDER.get((name, icon), 0)

    for key in sorted(materials, key=material_order):
        _, icon, _, _, name, _ = materials[key]
        price = evolution_materials.EXCHANGE_PRICES.get((name, icon))
        if price is None and key in ordinary:
            price = _PRICE
        if price is not None and 0 < key < _ITEM_BASE - _MATERIAL_BASE:
            # CPanelBase.setAttributeMark (0x717D68) 为 0–5 绘制属性，P4 素材行不带标记。
            yield _MATERIAL_BASE + key, 1, key, name, icon, -1, 0, "", price, 1
    # Keep a positive net cost even if the entire draw is sold automatically.
    resale = max((catalog[k]["param"]["anitama"] for k in gacha.pool_ids(catalog)), default=0)
    for key in _EXCHANGE_ITEMS:
        if key in items and items[key][0] == key and items[key][1].strip():
            price = _PRICE + _TICKET_DRAWS.get(key, 0) * resale
            yield _ITEM_BASE + key, 2, key, items[key][1], items[key][4], 0, 0, "", price, 1


class ExchangeDestinationFull(LookupError):
    """The reward no longer fits in the player's inventory."""


def exchange(tx, user, action, data, catalog, resources):
    items = gift_store.items(tx)
    materials = gifts.material_map(gift_store.materials(tx))
    offers = _offers(catalog, resources, items, materials)
    if action == "exchange_anitama_execute":
        key = number(data, "em_id")
        offer = next((row for row in offers if row[0] == key), None)
        if offer is None:
            raise LookupError("unknown exchange offer")
        _, page, item, *_, price, amount = offer
        reward = dict(kind=("character", "material", "item")[page], id=item, amount=amount, level=1 if page == 0 else 0)
        if not gifts.fits(tx, user, [reward], items, materials):
            raise ExchangeDestinationFull("exchange destination full")
        after = wallet.change(tx, user, anitama=-price)
        characters = character_inventory.GrantBatch(tx, user, catalog)
        gifts.grant(tx, user, reward, characters, items, materials, server_clock.unix_seconds())
        counters.add(tx, user, f"exchange.{key}", 1)
        return dict(anitama=price, new_anitama=after["anitama"])

    page = number(data, "exchange_type", 0)
    if page not in (0, 1, 2):
        raise ValueError("invalid exchange page")
    rows = []
    for key, tab, item, name, icon, attribute, rare, picture, price, amount in offers:
        if tab != page:
            continue
        count = tx.value(user, f"exchange.{key}")
        # CPanelBase.setRemain hides the counter only for negative limits.
        rows.append(dict(em_id=key, em_price=price, em_exchange_type=page, em_item_type=page + 1,
                         em_item_id=item, em_item_level=1, em_item_awake=0, em_item_num=amount,
                         em_item_limit=-1, em_item_rank=1, item_exchange_num=count, start_date=1,
                         end_date=2147483647, attribute=attribute, rare=rare,
                         icon_id=icon, sort_id=len(rows) + 1, new_flag=not count,
                         name=name, em_picture_name=picture))
    return dict(m_exchange_list=rows, m_user_anitama=(tx.wallet_balance(user) or (0, 0))[1])
