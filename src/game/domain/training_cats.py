"""Reinforcement material profiles for the three reviewed cat forms."""

# Character id -> (model, collection number, star definition, base XP).
# The upper gold rate is inferred. GlobalWork.IsCat tests rarity > 100.
PROFILES = {425: (425, 208, 4, 3000), 426: (426, 209, 5, 9000), 424: (424, 210, 6, 27000)}
RARITY_OFFSET = 100


def base_experience(key, param):
    profile = PROFILES.get(key) if type(key) is int else None
    if (profile and param.get("em_id") == key
            and (param.get("model_id"), param.get("book_no"), param.get("rarity_id")) == profile[:3]):
        return profile[3]
    return None
