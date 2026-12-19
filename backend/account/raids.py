"""Persistent shared raid. Only the finder and invited local friends can join."""
from copy import deepcopy
import math
from datetime import datetime, timezone

import battles
import puzzle_rules
import database.activities
import friends
import server_clock
from simulated_catalog import VIEWS


class RaidError(LookupError):
    def __init__(self, code):
        self.code = code


def _new(tx, user, char, catalog, level, now, monster=None):
    # 测试兼容：只在新讨伐生成时读取配置，协战与重试沿用同一份数据。
    if monster:
        param = deepcopy(catalog[monster["template_id"]]["param"])
        param.update(em_id=char, em_name=monster["name"], model_id=monster["model_id"],
                     em_attribute=monster["attribute"], em_race_name="妖魔",
                     em_atmini=monster["attack"], em_atmax=monster["attack"], em_def=monster["defense"])
        param["em_spat"] = puzzle_rules.display_special(param["em_spat"], param["em_attribute"])
    else:
        param = catalog[char]["param"]
    number = tx.public_id(user)
    maximum = monster["hp"] if monster else 500 * min(level, 100)
    boss = dict(name=param["em_name"], lv=level, modelID=param["model_id"],
                attributeID=param["em_attribute"], raceName=param.get("em_race_name") or "妖魔",
                hp=maximum, hpMax=maximum, currentTime=now, escapeTime=now+3600,
                escaped=False, finderID=number, finderName=friends._name(tx, user),
                helpUsable=True, uniqueID=f"{number}-{level}")
    raid = dict(boss=boss, char=char, shared=False, hits={})
    if monster:
        raid["battle_param"] = dict(param, model_id=monster["battle_model_id"])
        raid["money"] = monster["money"]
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
        attacker = tx.account(int(key))
        if not attacker:
            continue
        party = friends._party(db, attacker, catalog)
        if not party:
            continue
        param = party[0]["param"]
        rows.append(dict(user_id=int(key), attackerName=friends._name(tx, attacker),
                         leaderModelID=param["model_id"], leaderAttributeID=param["em_attribute"],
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
        return active["response"]
    if active:
        previous = tx.snapshot(active["owner"], "raid")
        if (previous and previous["boss"]["uniqueID"] == active["uid"] and previous["boss"]["hp"]
                and previous["boss"]["escapeTime"] > boss["currentTime"]):
            raise RaidError(400)
    if helper > 0 and tx.account(helper) not in tx.friends(user):
        raise RaidError(400)
    battles.spend(tx, user, "bp", cost)
    seq, area = battles.build(catalog, raid["char"], "妖魔討伐", boss["lv"], boss["hp"], cost,
                              battles.RATES[cost], enemy_param=raid.get("battle_param"))
    response = dict(param=dict(stage_name="妖魔討伐", area_array=[area]), seq=seq)
    tx.store(user, "raid_run", dict(uid=uid, owner=owner, cost=cost, helper=helper,
                                   skill_rates=puzzle_rules.reward_rates(tx, user, catalog),
                                   key=seq["return_key"], response=response))
    tx.store(user, "raid_result", None)
    return response


def result(tx, user, data, now):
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
    raid = tx.snapshot(owner, "raid")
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
    money, xp = (raid.get("money", 100), 20) if victory else (25, 5) if actual else (0, 0)
    money, xp = puzzle_rules.rewards(run, money, xp)
    if actual:
        hit = raid["hits"].setdefault(str(tx.public_id(user)), dict(count=0, damage=0, points=0))
        hit["count"] += 1
        hit["damage"] += actual
        hit["points"] += points + find
        after = tx.add(user, metric, points+find)
        money += 100 * (after // 50 - before // 50)
        tx.store(owner, "raid", raid)
    status = battles.award(tx, user, money, xp)
    result = dict(status, resultType=3 if boss["escaped"] else 1 if not boss["hp"] else 2,
                  ryo=money, exp=xp, findPoint=find, damagePoint=points, beforeTotalPoint=before,
                  bossParam=_boss(raid, now, owner == user), activeBoss=int(boss["hp"] > 0 and not boss["escaped"]))
    tx.store(user, "raid_result", dict(damage=damage, rate=rate, result=result))
    tx.store(user, "raid_run", None)
    return result


def handle(db, user, action, data, catalog, monsters=()):
    now = server_clock.unix_seconds()
    with database.activities.transaction(db) as tx:
        if action == "bigboss_result":
            return result(tx, user, data, now)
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
            if not own or not own["boss"]["hp"] or now >= own["boss"]["escapeTime"]:
                if own:
                    tx.store(user, "raid_previous", own)
                level = own["boss"]["lv"]+1 if own else 1
                monster = monsters[(level - 1) % len(monsters)] if monsters else None
                char = monster["id"] if monster else battles.enemy(tx, user, "raid", level, catalog)
                own = _new(tx, user, char, catalog, level, now, monster)
            bosses = [_boss(own, now, True)]
            for friend in tx.friends(user):
                other = tx.snapshot(friend, "raid")
                if other and other["shared"] and other["boss"]["hp"] and other["boss"]["escapeTime"] > now:
                    bosses.append(_boss(other, now, False))
            if action == "bigboss_list":
                start = max(0, page-1)*10
                return dict(bossList=bosses[start:start+10], pageNo=page, pageNum=(len(bosses)+9)//10,
                            bossNum=len(bosses), itemNum=tx.item_count(user, 10))
            season = now // 604800
            end = datetime.fromtimestamp(server_clock.week_end(now), timezone.utc)
            metric = f"raid_points.{season}"
            points = tx.value(user, metric)
            view = deepcopy(VIEWS[action])
            view.update(num=len(bosses), rank=tx.rank(user, metric), point=points, noEntry=False, onSeason=True,
                        e_month=end.strftime("%m"), e_day=end.strftime("%d"),
                        e_hour=end.strftime("%H"), e_minute=end.strftime("%M"), next_txt="妖魔討伐",
                        reward_name="100両", next_point=(points//50+1)*50, model_id=bosses[0]["modelID"],
                        remaining_num=len(bosses))
            return view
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
        owner = tx.account(number)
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
        return _start(tx, user, owner, boss, raid, data, catalog)
