"""Awakening event progress follows owned target units and synthesis, not battle count."""

from database.character import CharacterInventoryTransaction
from game import gifts, mail, wallet


# The two limited courses use distinct obtainable units. See docs/BOARD_EVENTS.md.
AWAKE = {"awake": (21,), "special": (25, 29)}
BONUS = 100


def target(tx, user, mode, catalog):
    index = tx.value(user, mode+".target")
    char = AWAKE[mode][index]
    if not gifts.available(char, catalog.get(char)):
        raise LookupError("missing awakening event unit")
    return char


def _summary(char, catalog):
    row = catalog[char]
    p = row["param"]
    # MyPageArmyGiftTask inserts rarity directly into mypage_msg 753 after ★.
    return dict(rarity=row["star_level"], name=p["em_name"], modelId=row["model_id"],
                attribute=p["em_attribute"], em_id=char)


def handle(tx, user, mode, area, reward, catalog):
    char = target(tx, user, mode, catalog)
    unit = _summary(char, catalog)
    stock = CharacterInventoryTransaction(tx.definition_connection())
    level = sum(data["awake_param"]["lv"] for stored in (False, True)
                for data, key, _ in stock.character_stock(user, stored=stored) if key == char)
    metric = f"awake.claimed.{char}"
    paid = tx.value(user, metric)
    if reward:
        # Both Army and CharaAwake request this check, including before any milestone.
        if level > paid:
            wallet.change(tx, user, money=BONUS * (level - paid))
            tx.put(user, metric, level)
        if mode == "awake":
            return {}
        next_index = tx.value(user, mode + ".target") + 1
        change = level > paid and next_index < len(AWAKE[mode])
        if change:
            # MyPageArmyGiftTask (mypage_msg 753) announces the next character.
            # The later adv_part_chara_get only checks story unlocks.
            following_id = AWAKE[mode][next_index]
            if not gifts.available(following_id, catalog.get(following_id)):
                raise LookupError("missing next awakening unit")
            mail.awakening_gift(tx, user, following_id, catalog)
            tx.put(user, mode + ".target", next_index)
        following = _summary(target(tx, user, mode, catalog), catalog)
        return dict(next=change, awakeLv=level, nowChara=dict(rarity=unit["rarity"], name=unit["name"]),
                    nextChara=following)
    # mypage_msg 749 shows the remaining count. Each additional level pays.
    view = dict(modelId=unit["modelId"], charaName=unit["name"], attribute=unit["attribute"],
                totalAwakeLv=level, incidence=100.0, cost=1, areaId=area, areaName="覚醒合戦",
                eventId=1 if mode == "awake" else 2, rewardName=f"{BONUS}両", nextPoint=max(0, paid + 1 - level),
                bonusTime=0, forcedWebview=False, advPartId=0, advPartPlayFlag=0)
    if mode == "special":
        view.update(text00=unit["name"], text01=f"覚醒+1で{BONUS}両")
    return view
