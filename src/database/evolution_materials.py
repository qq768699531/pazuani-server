"""Starter recipes and Android icon groups. IDs and prices are project settings, not original drop data."""

# The third icon in each family is the tree, not the mask.
_KINDS = (
    ("丸薬", 1), ("の枝", 2), ("の般若仮面", 4), ("の家紋", 5),
    ("の魂", 6), ("の印籠", 7), ("の神酒", 8),
)
# ID, icon, category, sale money, sale soul orbs, optional description.
BY_NAME = {
    attribute + suffix: (1000 + group * 10 + index, 4 + group * 8 + icon, group + 1, 1, 0, "")
    for group, attribute in enumerate(("炎", "嵐", "氷", "魔", "聖"))
    for index, (suffix, icon) in enumerate(_KINDS, 1)
}


def initial_rows():
    return [(key, category, icon, price, orbs, name, description)
            for name, (key, icon, category, price, orbs, description) in BY_NAME.items()]
