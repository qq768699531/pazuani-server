"""Persistent shared raid. Only the finder and invited friends can join."""
import math
from datetime import datetime, timezone

from game import battles
from game import character_inventory
from game import puzzle_rules
import database.activities
from database.core import snapshot_reader
import database.gacha
import database.gift_store
from game import friends
from game import gacha, gifts
from game import server_clock


class RaidError(LookupError):
    def __init__(self, code):
        self.code = code


def available(catalog):
    return bool(gacha.pool_ids(catalog))


def give_item(tx, user, item, amount):
    items = database.gift_store.items(tx.definition_connection())
    reward = dict(kind="item", id=item, amount=amount)
    if item not in items or items[item][0] != item or not gifts.fits(tx, user, [reward], items, {}):
        raise LookupError("battle item unavailable")
    gifts.grant(tx, user, reward, None, items, {}, server_clock.unix_seconds(), None, "")


def give_medals(tx, user, kind, amount):
    give_item(tx, user, database.gacha.UNIT_COSTS[kind].item, amount)


def _new(tx, user, catalog, level, now):
    # 讨伐从公开武将中选敌，协战和重试沿用生成时的武将参数。
    char = battles.enemy(tx, user, "raid", level, catalog)
    # GameDirector 0x78F830 treats the single enemy's race 1 as an ordinary fight.
    param = dict(catalog[char]["param"], em_race=2, em_race_name="妖魔")
    number = tx.public_id(user)
    maximum = 500 * min(level, 100)
    boss = dict(name=param["em_name"], lv=level, modelID=param["model_id"],
                attributeID=param["em_attribute"], raceName=param["em_race_name"],
                hp=maximum, hpMax=maximum, currentTime=now, escapeTime=now+3600,
                escaped=False, finderID=number, finderName=friends._name(tx, user),
                helpUsable=True, uniqueID=f"{number}-{level}")
    raid = dict(boss=boss, char=char, battle_param=param, shared=False, hits={})
    tx.store(user, "raid", raid)
    return raid


def _boss(raid, now, own):
    boss = raid["boss"]
    expired = now >= boss["escapeTime"] and boss["hp"] > 0
    return dict(boss, currentTime=now, escaped=expired,
                helpUsable=own and not raid["shared"] and not expired and boss["hp"] > 0)


def _check(boss, data):
    if data.get("uid") != boss["uniqueID"] or not boss["hp"]:
        raise RaidError(2008)
    if boss["escaped"]:
        raise RaidError(2009)
    for key, field in (("finder_id", "finderID"), ("lv", "lv")):
        if type(data.get(key)) is not int or data[key] != boss[field]:
            raise RaidError(2008)


def _history(tx, db, user, raid, now, page, catalog):
    rows = []
    for key, hit in sorted(raid["hits"].items(), key=lambda pair: -pair[1]["damage"]):
        attacker = tx.registered_account(int(key))
        if not attacker:
            continue
        party = friends._party(db, attacker, catalog)
        if not party:
            continue
        leader = party[0]
        rows.append(dict(user_id=int(key), attackerName=friends._name(tx, attacker),
                         leaderModelID=character_inventory.display_model(leader),
                         leaderAttributeID=leader["param"]["em_attribute"],
                         attackTotalValue=hit["damage"], attackNum=hit["count"], rank=len(rows)+1,
                         point=hit["points"], equip_array=party))
    start = max(0, page-1)*10
    return dict(bossParam=_boss(raid, now, tx.public_id(user) == raid["boss"]["finderID"]),
                historys=rows[start:start+10], pageNo=page, pageNum=(len(rows)+9)//10, bigbossNum=len(rows))


def _start(tx, user, owner, boss, raid, data, catalog):
    cost, helper = data.get("use_bp"), data.get("helper_id", 0)
    if (type(cost) is not int or cost not in battles.RATES or type(helper) is not int
            or not -1 <= helper < 2**31):
        raise ValueError("invalid raid choice")
    active = tx.snapshot(user, "raid_run")
    uid = boss["uniqueID"]
    if active and active["uid"] == uid:
        if (cost, helper) != (active["cost"], active["helper"]):
            raise RaidError(400)
        return battles.snapshot_response(active, "seq")
    if active:
        previous = tx.snapshot(active["owner"], "raid")
        if (previous and previous["boss"]["uniqueID"] == active["uid"] and previous["boss"]["hp"]
                and previous["boss"]["escapeTime"] > boss["currentTime"]):
            raise RaidError(400)
    account = tx.registered_account(helper) if helper > 0 else None
    if helper > 0 and not friends.is_helper(tx, user, account):
        raise RaidError(400)
    ally_skills = friends.helper_skills(tx, account, catalog)
    tx.encounter(user, raid["char"])
    battles.spend(tx, user, "bp", cost)
    seq, area = battles.build(catalog, raid["char"], "妖魔討伐", boss["lv"], boss["hp"], cost,
                              battles.RATES[cost], enemy_param=raid["battle_param"])
    response = dict(param=dict(stage_name="妖魔討伐", area_array=[area]), seq=seq)
    tx.store(user, "raid_run", dict(uid=uid, owner=owner, cost=cost, helper=helper,
                                   skill_rates=puzzle_rules.reward_rates(tx, user, catalog, ally_skills=ally_skills),
                                   key=seq["return_key"], response=response))
    tx.store(user, "raid_result", None)
    return response


def result(tx, user, data, now, pending):
    damage, rate = data.get("damage"), data.get("medal_boost_rate", 1)
    if (type(damage) is not int or not 0 <= damage < 2**63 or type(rate) not in (int, float)
            or not 0 <= rate <= 3.4028235e38 or not math.isfinite(rate)):
        raise ValueError("invalid result")
    run = tx.snapshot(user, "raid_run")
    if not run:
        last = tx.snapshot(user, "raid_result")
        if last and last["damage"] == damage and last["rate"] == rate:
            return last["result"]
        raise RaidError(2008)
    owner = run["owner"]
    if not pending or (owner, run["key"]) != (pending["owner"], pending["key"]):
        raise RaidError(2008)
    raid = tx.snapshot(owner, "raid")
    # The finder can refresh the list while an ally is fighting. The retired
    # target is dead or escaped. Report its final state without crediting a hit.
    if raid and raid["boss"]["uniqueID"] != run["uid"]:
        raid = tx.snapshot(owner, "raid_previous")
    if not raid or raid["boss"]["uniqueID"] != run["uid"]:
        raise RaidError(2008)
    boss = _boss(raid, now, owner == user)
    actual = min(damage, boss["hp"]) if not boss["escaped"] else 0
    boss["hp"] -= actual
    raid["boss"]["hp"] = boss["hp"]
    victory = actual > 0 and not boss["hp"]
    find = 10 if victory and owner == user else 0
    points = (actual+9)//10
    metric = f"raid_points.{now // 604800}"
    before = tx.value(user, metric)
    money, xp = (100, 20) if victory else (25, 5) if actual else (0, 0)
    money, xp = puzzle_rules.rewards(run, money, xp)
    if actual:
        hit = raid["hits"].setdefault(str(tx.public_id(user)), dict(count=0, damage=0, points=0))
        hit["count"] += 1
        hit["damage"] += actual
        hit["points"] += points + find
        after = tx.add(user, metric, points+find)
        give_medals(tx, user, "medal", points+find)
        money += 100 * (after // 50 - before // 50)
        tx.store(owner, "raid", raid)
    status = battles.award(tx, user, money, xp)
    result = dict(status, resultType=3 if boss["escaped"] else 1 if not boss["hp"] else 2,
                  ryo=money, exp=xp, findPoint=find, damagePoint=points, beforeTotalPoint=before,
                  bossParam=_boss(raid, now, owner == user), activeBoss=active_count(tx, user, now))
    tx.store(user, "raid_result", dict(damage=damage, rate=rate, result=result))
    tx.store(user, "raid_run", None)
    return result


def shared_bosses(tx, user, now):
    for friend in tx.friends(user):
        other = tx.snapshot(friend, "raid")
        if other and other["shared"] and other["boss"]["hp"] and other["boss"]["escapeTime"] > now:
            yield _boss(other, now, False)


def active_count(tx, user, now):
    # MyPageRaidResult replaces campaign.bigBoss with this count. Opening the
    # list supplies one personal encounter, but only that action starts its clock.
    return 1 + sum(1 for _ in shared_bosses(tx, user, now))


def _listed_bosses(tx, user, own, catalog, now):
    if not own or not own["boss"]["hp"] or now >= own["boss"]["escapeTime"]:
        if own:
            tx.store(user, "raid_previous", own)
        level = own["boss"]["lv"]+1 if own else 1
        own = _new(tx, user, catalog, level, now)
    return own, [_boss(own, now, True), *shared_bosses(tx, user, now)]


def handle(db, user, action, data, catalog):
    now = server_clock.unix_seconds()
    with database.activities.transaction(db) as tx:
        if action == "bigboss_result":
            # Lock stable save rows before locking any battle_nodes ranges.
            # Replacing a raid removes and reinserts its nodes, which otherwise
            # conflicts with a simultaneous attacker's lock on the adjacent run.
            reader = database.activities.Activities(snapshot_reader(tx.definition_connection()))
            pending = reader.snapshot(user, "raid_run")
            if pending and not all(tx.save_exists(key) for key in sorted({user, pending["owner"]})):
                raise RaidError(2008)
        state = tx.tutorial_state(user)
        if not state or not state[1] or not tx.party_members(user):
            raise RaidError(2010)
        if action == "bigboss_result":
            return result(tx, user, data, now, pending)
        if action == "useBp":
            run = tx.snapshot(user, "raid_run")
            if not run:
                raise RaidError(2008)
            return {"m_bp_rec_all": battles.spend(tx, user)["bp_full"]}
        page = data.get("page_no", 1)
        if type(page) is not int or not 0 <= page < 2**31:
            raise ValueError("invalid page")
        own = tx.snapshot(user, "raid")
        if action in ("bigboss_top", "bigboss_list"):
            own, bosses = _listed_bosses(tx, user, own, catalog, now)
            if action == "bigboss_list":
                start = max(0, page-1)*10
                return dict(bossList=bosses[start:start+10], pageNo=page, pageNum=(len(bosses)+9)//10,
                            bossNum=len(bosses), itemNum=tx.item_count(user, 10))
            season = now // 604800
            end = datetime.fromtimestamp(server_clock.week_end(now), timezone.utc)
            metric = f"raid_points.{season}"
            points = tx.value(user, metric)
            return dict(num=len(bosses), rank=tx.rank(user, metric), point=points, noEntry=False, onSeason=True,
                        failure=False, adv_part_id=0, advPartPlayFlag=0, isStartEvent=False, isEndEvent=False,
                        e_month=end.strftime("%m"), e_day=end.strftime("%d"),
                        e_hour=end.strftime("%H"), e_minute=end.strftime("%M"), next_txt="妖魔討伐",
                        reward_name="100両", next_point=(points//50+1)*50, model_id=bosses[0]["modelID"],
                        remaining_num=len(bosses))
        if action == "bigboss_help":
            if not own or own["boss"]["uniqueID"] != data.get("uid") or not own["boss"]["hp"]:
                raise RaidError(2008)
            if now >= own["boss"]["escapeTime"]:
                raise RaidError(2009)
            own["shared"] = True
            tx.store(user, "raid", own)
            return {}
        number = data.get("finder_id", tx.public_id(user))
        if type(number) is not int or not 0 < number < 2**31:
            raise ValueError("invalid finder")
        owner = tx.registered_account(number)
        if owner != user and owner not in tx.friends(user):
            raise RaidError(2008)
        raid = own if owner == user else tx.snapshot(owner, "raid")
        if action == "bigboss_history" and raid and data.get("uid", raid["boss"]["uniqueID"]) != raid["boss"]["uniqueID"]:
            raid = tx.snapshot(owner, "raid_previous")
        if not raid or (owner != user and not raid["shared"]):
            raise RaidError(2008)
        boss = _boss(raid, now, owner == user)
        if action == "bigboss_history":
            if data.get("uid", boss["uniqueID"]) != boss["uniqueID"] or data.get("lv", boss["lv"]) != boss["lv"]:
                raise RaidError(2008)
            return _history(tx, db, user, raid, now, page, catalog)
        _check(boss, data)
        if action == "bigboss_ready":
            return dict(bossParam=boss, bpRates=[dict(point=p, atkRate=r) for p,r in battles.RATES.items()],
                        userID=str(tx.public_id(user)))
        if action == "bigboss_battleSeq":
            return _start(tx, user, owner, boss, raid, data, catalog)
        raise LookupError("unknown raid request")
