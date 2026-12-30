"""仅在资料导入和测试中生成技能参数。"""

from database import definition_fields
from game.puzzle_rules import COLOR_FIELDS, SKILL_NAMES


# GameDirector.getAbilityParam subtracts one from the wire type (0x78BB74).
# AttackDamageToEnemy/Player and FallInit consume deltas for some types only.
# Keep manual edits in wire units. Convert generated ratios once at creation.
_DELTA_FIELDS = {
    4: "em_cnat_leaderat", 5: "em_cnat_leaderdf", 6: "em_cnat_friendat",
}


def encode_generated_rates(values):
    index = values["em_cnattypeid"] - 1
    encoded = dict(values)
    if index in (0, 1, 3):
        fields = COLOR_FIELDS
    elif index in _DELTA_FIELDS:
        fields = (_DELTA_FIELDS[index],)
    else:
        return encoded
    for field in fields:
        delta = 1 - values[field] if index in (1, 5) else values[field] - 1
        if delta < 0:
            raise ValueError("multiplier direction does not match skill type")
        encoded[field] = round(delta, 12)
    return encoded


def skill_preset(index):
    return encode_generated_rates(preset_ratios(index))


# Provisional settings, never used to calculate a second award or damage on the server.
def preset_ratios(index):
    if type(index) is not int or index not in range(len(SKILL_NAMES)):
        raise ValueError("unknown skill type")
    values = dict.fromkeys(definition_fields.SKILL[4:], 1.0)
    values.update(em_cnattypeid=index + 1, em_cnat_pink=0, em_cnat_countup=0, em_cnat_ci=0)
    if index in (0, 1, 2, 3, 14, 15, 16, 18, 32, 33, 38, 126):
        factor = 0.9 if index in (1, 14, 16, 18) else 0.1 if index == 2 else 1.1
        for color in ("red", "blue", "green", "yellow", "purple"):
            values["em_cnat_" + color] = factor
    if index == 14:
        values["em_cnat_pink"] = 100  # Five attack colors only. FallInit skips pink at 100.
    if index in (4, 62):
        values["em_cnat_leaderat"] = 1.1
    if index in (6, 62):
        values["em_cnat_friendat"] = 1.1
    if index == 5:
        values["em_cnat_leaderdf"] = 0.9
    if index in (7, 8, 9, 12):
        field = {7: "dropdaruma", 8: "dropitem", 9: "dropbox", 12: "bossget"}[index]
        values["em_cnat_" + field] = 1.1
    if index in (20, 42):
        values["em_cnat_cf"] = 1.1
    if index in (11, 26, 68, 91):
        values["em_cnat_countup"] = 1
    if index in (108, 112, 113):
        values["em_cnat_ci"] = 1 if index == 108 else 10
    # Test values. Distinct interpolation endpoints prevent a zero denominator.
    if index in (73, 74, 106, 107):
        start, end = {73: (2, 8), 74: (2, 5), 106: (3, 12), 107: (1, 100)}[index]
        upper = "em_cnat_countup" if index in (73, 74) else "em_cnat_dropbox"
        values.update(em_cnat_ci=start, em_cnat_cf=1.1, em_cnat_bossget=1.5)
        values[upper] = end
    if index in (95, 103):
        values.update(em_cnat_ci=1, em_cnat_cf=1.1)
        if index == 95:
            values["em_cnat_bossget"] = 0.0
    return values
