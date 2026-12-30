"""Persistent shared raid. Only the finder and invited friends can join."""
import math
import threading
from datetime import datetime, timezone

from game.network_response import NETWORK_RESPONSE_ID
from game import battles
from game import character_inventory
from game import puzzle_rules
import database.activities
from database.player import BIG_BOSS_TICKET
from database.core import snapshot_reader
import database.gacha
import database.gift_store
from game import friends
from game import gacha, gifts
from game import server_clock, wallet


# One game process serves all players. A request can touch several players
# and a list refresh can retire the current boss. Queue before taking a DB
# connection, never while holding a transaction or waiting for a battle.
_raid_gate = threading.Lock()
POINT_INTERVAL = 50
POINT_MONEY = 100
FINDER_POINTS = 10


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
    raid = dict(boss=boss, char=char, battle_param=param, shared=False, hits={}, fighting={})
    tx.store(user, "raid", raid)
    return raid


def _boss(raid, now, own):
    boss = raid["boss"]
    expired = now >= boss["escapeTime"] and boss["hp"] > 0
    return dict(boss, currentTime=now, escaped=expired,
                helpUsable=own and not raid["shared"] and not expired and boss["hp"] > 0)


def _check(boss, data):
    if data.get("uid") != boss["uniqueID"] or not boss["hp"]:
        raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)
    if boss["escaped"]:
        raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_ESCAPE)
    for key, field in (("finder_id", "finderID"), ("lv", "lv")):
        if type(data.get(key)) is not int or data[key] != boss[field]:
            raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)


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
            raise RaidError(NETWORK_RESPONSE_ID.DATABASE_NO_RESOURCE)
        return battles.snapshot_response(active, "seq")
    if active:
        previous = tx.snapshot(active["owner"], "raid")
        if (previous and previous["boss"]["uniqueID"] == active["uid"] and previous["boss"]["hp"]
                and previous["boss"]["escapeTime"] > boss["currentTime"]):
            raise RaidError(NETWORK_RESPONSE_ID.DATABASE_NO_RESOURCE)
    account = tx.registered_account(helper) if helper > 0 else None
    if helper > 0 and not friends.is_helper(tx, user, account):
        raise RaidError(NETWORK_RESPONSE_ID.DATABASE_NO_RESOURCE)
    # MyPageRaidHelper selects the big_boss list. Its point is zero even
    # when the same helper would have points on the ordinary list.
    support = (dict(account=account, tgtId=helper, isFriend=account in tx.friends(user), point=0)
               if account is not None else friends.support_offer(tx, user, helper))
    ally_skills = friends.helper_skills(tx, account, catalog)
    tx.encounter(user, raid["char"])
    battles.spend(tx, user, "bp", cost)
    seq, area = battles.build(catalog, raid["char"], "妖魔討伐", boss["lv"], boss["hpMax"], cost,
                              battles.RATES[cost], enemy_param=raid["battle_param"], hp_now=boss["hp"])
    response = dict(param=dict(stage_name="妖魔討伐", area_array=[area]), seq=seq)
    raid["fighting"][user] = seq["return_key"]
    tx.store(owner, "raid", raid)
    tx.store(user, "raid_run", dict(uid=uid, owner=owner, cost=cost, helper=helper, support=support,
                                   skill_rates=puzzle_rules.reward_rates(tx, user, catalog, ally_skills=ally_skills),
                                   key=seq["return_key"], response=response))
    tx.store(user, "raid_result", None)
    tx.store(user, "battle.mission", None)
    return response


def _lock_attack(tx, reader, user, damage, now):
    # Determine the lock set without first locking battle_nodes ranges. Recheck
    # the current attack and boss under the save locks before crediting anyone.
    pending = reader.snapshot(user, "raid_run")
    if not pending:
        return None
    owner = pending["owner"]
    accounts = {user, owner}
    raid = reader.snapshot(owner, "raid")
    if raid:
        boss = raid["boss"]
        if (boss["uniqueID"] == pending["uid"] and now < boss["escapeTime"]
                and 0 < boss["hp"] <= damage):
            accounts.update(hit["account"] for hit in raid["hits"].values())
            accounts.update(raid["fighting"])
    # A former participant can disappear while the boss is still alive.
    # Lock all remaining saves in order. Only the reporter and owner are
    # required for this attack (6.3.0 bigboss_result has no roster field).
    for account in sorted(accounts):
        if not tx.save_exists(account) and account in (user, owner):
            raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)
    return pending


def _settle(tx, raid, owner, metric):
    """Called only on the live-to-defeated transition, inside the attack transaction."""
    for hit in sorted(raid["hits"].values(), key=lambda row: row["account"]):
        account = hit["account"]
        if not tx.save_exists(account):
            # Keep damage already taken; there is no ledger to credit.
            continue
        finder = FINDER_POINTS if account == owner else 0
        points = hit["damage_points"] + finder
        before = tx.value(account, metric)
        after = tx.add(account, metric, points)
        if after - before != points:
            raise OverflowError("raid points exceed the season limit")
        give_medals(tx, account, "medal", points)
        bonus = POINT_MONEY * (after // POINT_INTERVAL - before // POINT_INTERVAL)
        hit["points"] = points
        hit["bonus"] = bonus
        if bonus:
            wallet.change(tx, account, money=bonus)

    _finish_attacks(tx, raid)


def _finish_attacks(tx, raid):
    # The result request carries no boss ID. Keep the final boss on each
    # outstanding attack until it is reported or replaced by a new attack.
    for account, key in sorted(raid["fighting"].items()):
        run = tx.snapshot(account, "raid_run")
        if run and run["key"] == key:
            outcome = dict(boss=raid["boss"], shared=raid["shared"])
            tx.store(account, "raid_run", dict(run, outcome=outcome))
    raid["fighting"].clear()


# INetReqBigBossResult 仅提交伤害和倍率。MyPageRaidResult (0x6319AC) 把发现点与伤害点加到个人旧分。
# 需按出战者区分同次重报、击杀后迟报和新场次，不能将全队累计作为个人增量。
def result(tx, reader, user, data, now):
    damage, rate = data.get("damage"), data.get("medal_boost_rate", 1)
    if (type(damage) is not int or not 0 <= damage < 2**63 or type(rate) not in (int, float)
            or not 0 <= rate <= 3.4028235e38 or not math.isfinite(rate)):
        raise ValueError("invalid result")
    pending = _lock_attack(tx, reader, user, damage, now)
    run = tx.snapshot(user, "raid_run")
    if not run:
        last = tx.snapshot(user, "raid_result")
        if last and last["damage"] == damage and last["rate"] == rate:
            return last["result"]
        raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)
    owner = run["owner"]
    if not pending or (owner, run["key"]) != (pending["owner"], pending["key"]):
        raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)
    raid = run["outcome"] if "outcome" in run else tx.snapshot(owner, "raid")
    if not raid or raid["boss"]["uniqueID"] != run["uid"]:
        raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)
    boss = _boss(raid, now, owner == user)
    actual = min(damage, boss["hp"]) if not boss["escaped"] else 0
    boss["hp"] -= actual
    raid["boss"]["hp"] = boss["hp"]
    victory = actual > 0 and not boss["hp"]
    find = points = bonus = 0
    metric = f"raid_points.{now // 604800}"
    before = tx.value(user, metric)
    money, xp = (100, 20) if victory else (25, 5) if actual else (0, 0)
    money, xp = puzzle_rules.rewards(run, money, xp)
    if "outcome" not in run and not boss["escaped"]:
        del raid["fighting"][user]
        if actual:
            hit = raid["hits"].setdefault(str(tx.public_id(user)), dict(
                account=user, count=0, damage=0, damage_points=0, points=0))
            hit["count"] += 1
            hit["damage"] += actual
            hit["damage_points"] += (actual+9)//10
        if victory:
            _settle(tx, raid, owner, metric)
            points = hit["damage_points"]
            find = hit["points"] - points
            bonus = hit["bonus"]
        tx.store(owner, "raid", raid)
    status = battles.award(tx, user, money, xp)
    result = dict(status, resultType=3 if boss["escaped"] else 1 if not boss["hp"] else 2,
                  ryo=money+bonus, exp=xp, findPoint=find, damagePoint=points, beforeTotalPoint=before,
                  bossParam=_boss(raid, now, owner == user), activeBoss=active_count(reader, user, now))
    tx.store(user, "raid_result", dict(damage=damage, rate=rate, result=result))
    # MyPageRaidResult 0x6311A0 opens the support screen for this attack.
    # Returning a cached result above must not reissue the confirmation.
    if run["support"] is not None:
        friends.record_support(tx, user, run["support"])
    # MyPageRaidResult 0x6308EC and 0x63094C both reach the mission request
    # at 0x630970. Its counters belong to this attack, not an ordinary stage.
    area = run["response"]["param"]["area_array"][0]["area_id"]
    tx.store(user, "battle.mission", dict(key=run["key"], area=area))
    tx.store(user, "raid_run", None)
    return result


def shared_bosses(tx, user, now):
    for friend in tx.friends(user):
        other = tx.snapshot(friend, "raid")
        if other and other["shared"] and other["boss"]["hp"] and other["boss"]["escapeTime"] > now:
            yield _boss(other, now, False)


def _active(raid, now):
    return bool(raid and raid["boss"]["hp"] and now < raid["boss"]["escapeTime"])


def active_count(tx, user, now):
    return int(_active(tx.snapshot(user, "raid"), now)) + sum(1 for _ in shared_bosses(tx, user, now))


def _summon(tx, user, own, catalog, now):
    # A retry of INetReqUseItem has no request key. The active encounter is
    # the receipt. MyPageRaidList fetches its details with bigboss_list.
    if _active(own, now):
        return {}
    if tx.item_count(user, BIG_BOSS_TICKET) < 1:
        raise RaidError(NETWORK_RESPONSE_ID.RETCODE_USEITEM_DONT_HAVE)
    if tx.consume(user, BIG_BOSS_TICKET, 1) != BIG_BOSS_TICKET:
        raise RaidError(NETWORK_RESPONSE_ID.DATABASE_NO_RESOURCE)
    if own:
        if own["boss"]["hp"]:
            _finish_attacks(tx, own)
        tx.store(user, "raid_previous", own)
    _new(tx, user, catalog, own["boss"]["lv"] + 1 if own else 1, now)
    return {}


def handle(db, user, action, data, catalog):
    with _raid_gate, database.activities.transaction(db) as tx:
        now = server_clock.unix_seconds()
        # Listings and rankings do not need update locks on other players.
        reader = database.activities.Activities(snapshot_reader(tx.definition_connection()))
        if action == "bigboss_battleSeq":
            # Match support_bonus lock order before reading either formation.
            friends.lock_participants(tx, user, data.get("helper_id"))
        if action == "use_item":
            if type(data.get("num")) is not int or data["num"] != 1:
                raise ValueError("invalid summon quantity")
            if not available(catalog):
                raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_SEASON_END)
            # Summoning retires an escaped boss. Take save locks in the
            # same order as lethal attacks, before any lock on the finder.
            current = reader.snapshot(user, "raid")
            if current and current["fighting"] and now >= current["boss"]["escapeTime"]:
                for account in sorted({user, *current["fighting"]}):
                    # A deleted fighter has no raid_run to finish. The
                    # finder's use_item must still retire the escaped boss.
                    if not tx.save_exists(account) and account == user:
                        raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)
        access = reader if action == "bigboss_result" else tx
        state = access.tutorial_state(user)
        if not state or not state[1] or not access.party_members(user):
            raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_SEASON_END)
        if action == "bigboss_result":
            return result(tx, reader, user, data, now)
        if action == "useBp":
            run = tx.snapshot(user, "raid_run")
            if not run:
                raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)
            return {"m_bp_rec_all": battles.spend(tx, user)["bp_full"]}
        page = data.get("page_no", 1)
        if type(page) is not int or not 0 <= page < 2**31:
            raise ValueError("invalid page")
        own = tx.snapshot(user, "raid")
        if action == "use_item":
            return _summon(tx, user, own, catalog, now)
        if action in ("bigboss_top", "bigboss_list"):
            # PanelManager.start renders a null first entry as 未発見.
            personal = _boss(own, now, True) if _active(own, now) else None
            bosses = [personal, *shared_bosses(reader, user, now)]
            count = len(bosses) - int(personal is None)
            if action == "bigboss_list":
                start = max(0, page-1)*10
                return dict(bossList=bosses[start:start+10], pageNo=page, pageNum=(len(bosses)+9)//10,
                            bossNum=count, itemNum=tx.item_count(user, BIG_BOSS_TICKET))
            season = now // 604800
            end = datetime.fromtimestamp(server_clock.week_end(now), timezone.utc)
            metric = f"raid_points.{season}"
            points = reader.value(user, metric)
            if personal:
                model = personal["modelID"]
            else:
                level = own["boss"]["lv"] + 1 if own else 1
                model = catalog[battles.enemy(tx, user, "raid", level, catalog)]["param"]["model_id"]
            return dict(num=count, rank=reader.rank(user, metric), point=points, noEntry=False, onSeason=True,
                        failure=False, adv_part_id=0, advPartPlayFlag=0, isStartEvent=False, isEndEvent=False,
                        e_month=end.strftime("%m"), e_day=end.strftime("%d"),
                        e_hour=end.strftime("%H"), e_minute=end.strftime("%M"), next_txt="妖魔討伐",
                        reward_name=f"{POINT_MONEY}両", next_point=(points//POINT_INTERVAL+1)*POINT_INTERVAL,
                        model_id=model, remaining_num=count)
        if action == "bigboss_help":
            if own and own["boss"]["uniqueID"] != data.get("uid"):
                # MyPageRaidConfirmation can still show the previous encounter.
                # Use its terminal state for the message, never for sharing.
                previous = tx.snapshot(user, "raid_previous")
                if (previous and previous["boss"]["uniqueID"] == data.get("uid")
                        and _boss(previous, now, True)["escaped"]):
                    raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_ESCAPE)
                raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)
            if not own or not own["boss"]["hp"]:
                raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)
            if now >= own["boss"]["escapeTime"]:
                raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_ESCAPE)
            own["shared"] = True
            tx.store(user, "raid", own)
            return {}
        number = data.get("finder_id", tx.public_id(user))
        if type(number) is not int or not 0 < number < 2**31:
            raise ValueError("invalid finder")
        owner = tx.registered_account(number)
        if owner != user and owner not in tx.friends(user):
            raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)
        raid = own if owner == user else tx.snapshot(owner, "raid")
        # A friend can still be viewing the previous encounter after a
        # refresh. Preserve its escape/defeat distinction for _check.
        if raid and data.get("uid", raid["boss"]["uniqueID"]) != raid["boss"]["uniqueID"]:
            raid = tx.snapshot(owner, "raid_previous")
        if not raid or (owner != user and not raid["shared"]):
            raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)
        boss = _boss(raid, now, owner == user)
        if action == "bigboss_history":
            if data.get("uid", boss["uniqueID"]) != boss["uniqueID"] or data.get("lv", boss["lv"]) != boss["lv"]:
                raise RaidError(NETWORK_RESPONSE_ID.RETCODE_BIGBOSS_DEAD)
            return _history(tx, db, user, raid, now, page, catalog)
        _check(boss, data)
        if action == "bigboss_ready":
            return dict(bossParam=boss, bpRates=[dict(point=p, atkRate=r) for p,r in battles.RATES.items()],
                        userID=str(tx.public_id(user)))
        if action == "bigboss_battleSeq":
            return _start(tx, user, owner, boss, raid, data, catalog)
        raise LookupError("unknown raid request")
