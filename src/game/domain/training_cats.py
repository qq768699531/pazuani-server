"""Reinforcement cats matched by character, model, collection number and rarity."""

# Character id -> (model, collection number, star definition, base XP).
# The upper gold rate is inferred. GlobalWork.IsCat tests rarity > 100.
PROFILES = {425: (425, 208, 4, 3000), 426: (426, 209, 5, 9000), 424: (424, 210, 6, 27000)}
# 同星级强化猫共用原包的一条 Rarity。小猫按银猫的 1/3 拟定。
# 身份与属性见 tools/character_data/character_reference.csv，图鉴编号独立校验。
PROFILES.update({
    1381: (1381, 1216, 5, 9000),
    **{i: (i, i - 253, 5, 9000) for i in range(1382, 1385)},
    **{i: (i, i - 253, 3, 1000) for i in range(1385, 1390)},
    **{i: (i, i - 618, 6, 27000) for i in range(3091, 3095)},
})
RARITY_OFFSET = 100


def base_experience(key, param):
    profile = PROFILES.get(key) if type(key) is int else None
    if not profile:
        return None
    model, book, star, _ = profile
    # 新库初始编号与复核后的图鉴编号不同。两份独立记录均要求主键、模型及星级一致。
    numbers = {book}
    if 1382 <= key <= 1389:
        numbers.add(key - 165)
    if (param.get("em_id") == key and param.get("model_id") == model
            and param.get("book_no") in numbers and param.get("rarity_id") == star):
        return profile[3]
    return None
