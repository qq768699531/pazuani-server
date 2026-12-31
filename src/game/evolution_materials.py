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
