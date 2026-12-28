"""Fields persisted for the client character and skill definition structures.

`rarity_id` is the original client protocol field name for a character's star
definition ID. The definition database stores the same value in the
`characters.star_id` column and maps it back to this protocol key when
building client-facing parameter objects.
"""

CHARACTER_VALUES = (
    "named", "em_attribute", "em_race", "em_crest", "cost", "em_cnt", "em_maxlv",
    "em_hpmini", "em_hpmax", "em_hpnow", "em_hprate", "em_atmini", "em_atmax",
    "em_atrate", "em_remini", "em_remax", "em_rerate", "em_darumadroprateid",
    "em_itemdroprateid", "em_money", "em_exp", "em_def", "em_defrate", "em_shadow",
    "atk_effect", "atk_num", "anitama", "anitama_awake", "em_grace_max",
    "awake_skill_change", "costume_change_id",
    "grace_slot_get_list_id", "em_race_name", "has_description",
)
AWAKE_VALUES = ("hp_up", "atk_up", "rec_up", "sp_up", "lv", "lv_max", "cost", "sell")
# The v63000 response includes identity and model fields joined from the other tables.
CHARACTER = CHARACTER_VALUES + ("em_id", "em_name", "model_id", "rarity_id", "book_no")
AWAKE = AWAKE_VALUES + ("awake_model_id",)
SKILL = (
    "em_cnattypeid", "em_cnat_pink", "em_cnat_countup", "em_cnat_ci", "em_cnat_red",
    "em_cnat_blue", "em_cnat_green", "em_cnat_yellow", "em_cnat_purple", "em_cnat_leaderat",
    "em_cnat_friendat", "em_cnat_leaderdf", "em_cnat_dropdaruma", "em_cnat_dropitem",
    "em_cnat_dropbox", "em_cnat_bossget", "em_cnat_cf",
)
SPECIAL = ("em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid")


def values(fields, data):
    if not isinstance(data, dict) or set(data) != set(fields):
        raise ValueError("invalid definition fields")
    return tuple(data[field] for field in fields)
