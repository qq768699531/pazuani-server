"""Local item listings, using GlobalWork.UserItemType and SaleInfo."""
END = 2147483647
ICONS = {0: 45, 1: 46, 3: 48, 4: 49, 5: 50, 6: 51, 7: 52, 8: 53, 11: 55}

ITEMS = ((0, "士気回復", 50), (1, "復活", 50), (11, "闘志回復（小）", 30), (3, "レア召喚", 300))
BAGS = {1: ("演習応援袋", 100, ((0, 2), (11, 2))), 2: ("召喚福袋", 300, ((3, 1), (1, 1)))}


def items():
    # The client starts the sale timer for any non-null SaleInfo, even if end_date is zero.
    return [dict(sale_item_id=(1, 5, 46, 16)[i], ctgry_id=1, name=name, price=price, use_item_id=kind,
                 set_num=1, description=name + " ×1", icon_id=ICONS[kind], version=1,
                 sale_info=None)
            for i, (kind, name, price) in enumerate(ITEMS)]


def bags():
    return {"m_bag_list": [dict(id=i, name=name, explanation="ローカル限定 " + name,
                                start_date=1, end_date=END, purchase_num=0, purchase_limit=1,
                                price=price, icon_id=ICONS[contents[0][0]])
                           for i, (name, price, contents) in BAGS.items()]}


def contents(bag):
    names = {kind: name for kind, name, _ in ITEMS}
    return {"m_contents_list": [dict(item_type=kind, item_id=kind, item_level=1, item_awake=0,
                                     item_num=count, item_name=names[kind], icon_id=ICONS[kind], attribute=0)
                                for kind, count in BAGS[bag][2]]}
