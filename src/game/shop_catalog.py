"""Android 6.3.0 shop inventory and soul-orb exchange. See docs/SHOP_LIVE.md."""

import re

from database import evolution_materials, gift_store
from database.gacha import GachaTransaction
from game import gacha, gifts, server_clock, wallet
from game.event_boards import number


# A paid SKU needs a verified checkout provider. No such provider is configured.
def items():
    return []


def bags():
    return {"m_bag_list": []}


def contents(bag):
    raise LookupError("unavailable lucky bag")


# Client exchange IDs must be unique across pages. Prices and limits are
# project settings. Only definitions with a working consume path are offered.
_PRICE = 50
# A ticket buys one, three or ten recruits. See gacha._draw for 戦国絵巻.
_TICKET_DRAWS = {3: 1, 4: 10, 14: 1, 15: 1, 22: 1, 24: 3, 29: 10}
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
