"""Starter recipes and Android icon groups. IDs and prices are project settings, not original drop data."""

# The third icon in each family is the tree, not the mask.
_KINDS = (
    ("丸薬", 1), ("の枝", 2), ("の般若仮面", 4), ("の家紋", 5),
    ("の魂", 6), ("の印籠", 7), ("の神酒", 8),
    ("の木", 3),  # Keep the eight existing IDs stable, including 神酒＋.
)
# ID, icon, category, sale money, sale soul orbs, optional description.
BY_NAME = {
    attribute + suffix: (1000 + group * 10 + (9 if icon == 3 else index), 4 + group * 8 + icon, group + 1, 1, 0, "")
    for group, attribute in enumerate(("炎", "嵐", "氷", "魔", "聖"))
    for index, (suffix, icon) in enumerate(_KINDS, 1)
}
# FC2 收录嵐の神酒＋。同系名称、图标与 ID 按项目拟定，不改变既有进化配方。
PLUS_MATERIALS = {
    attribute + "の神酒＋": (1008 + group * 10, 66 + group, group + 1, 1, 0, "")
    for group, attribute in enumerate(("炎", "嵐", "氷", "魔", "聖"))
}

# docs/BILIBILI.md P4 07:10–07:26 与原包 UI_icon_item。只收录画面出现的档位。
_CRESTS = {
    "武田": 102, "上杉": 103, "伊達": 104, "織田": 108, "徳川": 109, "豊臣": 110,
    "明智": 119, "今川": 121, "毛利": 123, "最上": 125, "斎藤": 127, "朝倉": 129, "浅井": 131,
    "北条": 133, "大友": 135, "島津": 137, "長宗我部": 141, "三好": 142, "龍造寺": 143,
}
_PLUS_CRESTS = {
    "明智": 120, "毛利": 124, "斎藤": 128, "朝倉": 130, "浅井": 132,
    "北条": 134, "大友": 136, "島津": 138, "長宗我部": 144, "三好": 145, "龍造寺": 146,
}

# docs/BILIBILI.md P1 04:37 炎玉价签；用户确认同品级同价。只含普通属性纹章，不含＋、阴阳或虹。
ATTRIBUTE_ORBS = {
    "炎の龍玉": (66, 1), "青の龍玉": (67, 3), "嵐の龍玉": (68, 2),
    "聖の龍玉": (69, 5), "魔の龍玉": (70, 4),
}

# (图标, 分类, 兑换价)。分类和出售额沿用项目规则。
_SPECIAL = {
    "日輪の炎魂": (184, 1, 10000), "日輪の氷魂": (185, 3, 10000),
    "日輪の嵐魂": (186, 2, 10000), "日輪の魔魂": (188, 4, 10000), "日輪の聖魂": (187, 5, 10000),
    "誠の心得": (190, 6, 3000),
    **{clan + "氏家紋": (icon, 6, 10000) for clan, icon in _CRESTS.items()},
    **{clan + "氏家紋＋": (icon, 6, 20000) for clan, icon in _PLUS_CRESTS.items()},
    "虹の龍玉": (73, 6, 4000), "白の龍玉": (71, 5, 3000), "黒の龍玉": (72, 4, 3000),
    **{name: (icon, category, 2500) for name, (icon, category) in ATTRIBUTE_ORBS.items()},
}
SPECIAL_MATERIALS = {
    name: (2000 + icon, icon, category, 1, 0, "")
    for name, (icon, category, _) in _SPECIAL.items()
}
EXCHANGE_PRICES = {
    (name, icon): price for name, (icon, _, price) in _SPECIAL.items()
}
# docs/BILIBILI.md P4 07:10–07:26：素材页按货架顺序展示，物品编号不是排序号。
EXCHANGE_ORDER = {item: index for index, item in enumerate(EXCHANGE_PRICES, 1)}
