"""Persistent shared raid. Only the finder and invited friends can join."""
import math
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import auto, Enum

from database import core
from database.activities import Activities
from game import (
    battles, character_inventory, counters, draw_pools, friends, gacha, gifts, server_clock,
    automatic_rewards,
)
from game.battle_drops import BIG_BOSS_TICKET
from game.domain.formation import FORMATION_SLOTS
from game.player import consume_item, usable_item_count


# One game process serves all players. A request can touch several players
# and a list refresh can retire the current boss. Queue before taking a DB
# connection, never while holding a transaction or waiting for a battle.
_raid_gate = threading.Lock()
POINT_INTERVAL = 50
POINT_MONEY = 100
KILL_MONEY = 500
FINDER_POINTS = 10
MAX_LEVEL = 200
RATES = {1: 1.0, 2: 2.5, 3: 5.5}


@dataclass(frozen=True)
class Discovery:
    starts: int
    ends: int
    enemies: tuple[int, ...]


# Historical footage is not a schedule for this server. See docs/BILIBILI.md.
DISCOVERY: Discovery | None = None


def discovery(now):
    if DISCOVERY and DISCOVERY.starts <= now < DISCOVERY.ends:
        return DISCOVERY
    return None


def standings(reader, user, now):
    period = discovery(now)
    metric = f"raid_points.{period.starts}" if period else reader.last_raid_metric()
    if metric is None:
        return 0, 0
    points = reader.value(user, metric)
    return points, counters.rank(reader, metric, points)


def _next_level(own, now):
    # BV1WU2kBCEKq 00:24: the saved clock is the last ticket use, not the last list refresh.
    if not own or now - own["boss"]["currentTime"] >= 5 * 86400:
        return 1
    boss = own["boss"]
    return min(MAX_LEVEL, boss["lv"] + int(boss["hp"] == 0))


def _scale(level, first, last):
    # docs/BILIBILI.md 妖魔讨伐。仅 Lv200 是录像实值，中间按项目 Lv1 起点线性推算。
    return first + (last - first) * (level - 1) // (MAX_LEVEL - 1)


def _themed(key, unit):
    return (key in (100030, 100032) and unit.get("model_id") == key
            and unit.get("name") == "にゃんたくろーす")


def _enemy(tx, user, catalog, period):
    pool = {k: catalog[k] for k in period.enemies if k in catalog}
    if not pool or len(gacha.pool_ids(pool)) != len(period.enemies):
        raise LookupError("missing raid enemy definition")
    return battles.enemy(tx, user, "raid", tx.value(user, "raid.sequence") + 1, pool)


class RaidFailure(Enum):
    DEFEATED = auto()
    ESCAPED = auto()
    CLOSED = auto()
    MISSING_TICKET = auto()
    UNAVAILABLE = auto()


class RaidError(LookupError):
    def __init__(self, reason):
        super().__init__(reason.name)
        self.reason = reason


def give_medals(tx, user, kind, amount):
    gifts.grant_item(tx, user, draw_pools.UNIT_COSTS[kind].item, amount)


def _new(tx, user, catalog, level, now, period):
    char = _enemy(tx, user, catalog, period)
    # GameDirector 0x78F830 treats the single enemy's race 1 as an ordinary fight.
    param = dict(catalog[char]["param"], em_race=2, em_race_name="妖魔")
    if _themed(char, catalog[char]):
        # BV1WU2kBCEKq 03:43 / 06:46，GlobalWork.CharaRace.SIN。
        param.update(em_race=5, em_race_name="神族")
    number = friends.public_id(tx, user)
    maximum = _scale(level, 500, 13544000)
    serial = counters.add(tx, user, "raid.sequence", 1)
    boss = dict(name=param["em_name"], lv=level, modelID=param["model_id"],
                attributeID=param["em_attribute"], raceName=param["em_race_name"],
                hp=maximum, hpMax=maximum, currentTime=now, escapeTime=now+3600,
                escaped=False, finderID=number, finderName=friends._name(tx, user),
                helpUsable=True, uniqueID=f"{number}-{serial}")
    raid = dict(boss=boss, char=char, battle_param=param, shared=False, hits={}, fighting={}, season=period.starts)
    tx.store(user, "raid", raid)
    return raid


def _boss(raid, now, own):
    boss = raid["boss"]
    expired = now >= boss["escapeTime"] and boss["hp"] > 0
    return dict(boss, currentTime=now, escaped=expired,
                helpUsable=own and not raid["shared"] and not expired and boss["hp"] > 0)


def _check(boss, data):
    if data.get("uid") != boss["uniqueID"] or not boss["hp"]:
        raise RaidError(RaidFailure.DEFEATED)
    if boss["escaped"]:
        raise RaidError(RaidFailure.ESCAPED)
    for key, field in (("finder_id", "finderID"), ("lv", "lv")):
        if type(data.get(key)) is not int or data[key] != boss[field]:
            raise RaidError(RaidFailure.DEFEATED)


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
    return dict(bossParam=_boss(raid, now, friends.public_id(tx, user) == raid["boss"]["finderID"]),
                historys=rows[start:start+10], pageNo=page, pageNum=(len(rows)+9)//10, bigbossNum=len(rows))


def _start(tx, user, owner, boss, raid, data, catalog):
    cost, helper = data.get("use_bp"), data.get("helper_id", 0)
    if (type(cost) is not int or cost not in RATES or type(helper) is not int
            or not -1 <= helper < 2**31):
        raise ValueError("invalid raid choice")
    active = tx.snapshot(user, "raid_run")
    uid = boss["uniqueID"]
    if active and active["uid"] == uid:
        if (cost, helper) != (active["cost"], active["helper"]):
            raise RaidError(RaidFailure.UNAVAILABLE)
        return battles.snapshot_response(active, "seq")
    if active:
        previous = tx.snapshot(active["owner"], "raid")
        if (previous and previous["boss"]["uniqueID"] == active["uid"] and previous["boss"]["hp"]
                and previous["boss"]["escapeTime"] > boss["currentTime"]):
            raise RaidError(RaidFailure.UNAVAILABLE)
    account = tx.registered_account(helper) if helper > 0 else None
    if helper > 0 and not friends.is_helper(tx, user, account):
        raise RaidError(RaidFailure.UNAVAILABLE)
    # MyPageRaidHelper selects the big_boss list. Its point is zero even
    # when the same helper would have points on the ordinary list.
    support = (dict(account=account, tgtId=helper, isFriend=account in tx.friends(user), point=0)
               if account is not None else friends.support_offer(tx, user, helper))
    tx.encounter(user, raid["char"])
    battles.spend(tx, user, "bp", cost)
    seq, area = battles.build(catalog, raid["char"], "妖魔討伐", boss["lv"], boss["hpMax"], cost,
                              RATES[cost], enemy_param=raid["battle_param"], hp_now=boss["hp"])
    response = dict(param=dict(stage_name="妖魔討伐", area_array=[area]), seq=seq)
    raid["fighting"][user] = seq["return_key"]
    tx.store(owner, "raid", raid)
    tx.store(user, "raid_run", dict(uid=uid, owner=owner, cost=cost, helper=helper, support=support,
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
            raise RaidError(RaidFailure.DEFEATED)
    return pending


def _settle(tx, raid, owner, metric, killer, now):
    """Called only on the live-to-defeated transition, inside the attack transaction."""
    stamp = datetime.fromtimestamp(now, timezone.utc)
    received = stamp.strftime("%Y-%m-%dT%H:%M:%SZ")
    uid = "raid-" + raid["boss"]["uniqueID"]
    for hit in sorted(raid["hits"].values(), key=lambda row: row["account"]):
        account = hit["account"]
        if not tx.save_exists(account):
            # Keep damage already taken; there is no ledger to credit.
            continue
        finder = _scale(raid["boss"]["lv"], FINDER_POINTS, 1100) if account == owner else 0
        points = hit["damage_points"] + finder
        before = tx.value(account, metric)
        after = counters.add(tx, account, metric, points)
        if after - before != points:
            raise OverflowError("raid points exceed the season limit")
        give_medals(tx, account, "medal", points)
        bonus = POINT_MONEY * (after // POINT_INTERVAL - before // POINT_INTERVAL)
        hit["points"] = points
        reward = automatic_rewards.credit(tx, account, "friend", 50, uid=uid, title="妖魔討伐参加報酬",
                                          timestamp=stamp)
        credited = reward.amount if reward else 0
        automatic_rewards.deliver_mail(tx, account, uid, "妖魔討伐参加報酬",
                                       f"討伐点 {points}pt・友情ポイント {credited}pt 加算済み", received, 0, 0, 0)
        if bonus:
            automatic_rewards.deliver_mail(tx, account, uid + "-point", "妖魔討伐ポイント報酬",
                                           f"{after}pt 達成\n{bonus}両", received, 0, bonus, 0)
        if account == killer:
            # 录像还见到氷の魂，概率未知，按确认方案固定采用両样本。
            automatic_rewards.deliver_mail(tx, account, uid + "-kill", "妖魔討伐撃破報酬",
                                           f'{raid["boss"]["name"]}\n{KILL_MONEY}両', received, 0, KILL_MONEY, 0)

    _finish_attacks(tx, raid)


def _finish_attacks(tx, raid):
    # The result request carries no boss ID. Keep the final boss on each
    # outstanding attack until it is reported or replaced by a new attack.
    for account, key in sorted(raid["fighting"].items()):
        run = tx.snapshot(account, "raid_run")
        if run and run["key"] == key:
            outcome = dict(boss=raid["boss"], shared=raid["shared"])
            if "season" in raid:
                outcome["season"] = raid["season"]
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
        raise RaidError(RaidFailure.DEFEATED)
    owner = run["owner"]
    if not pending or (owner, run["key"]) != (pending["owner"], pending["key"]):
        raise RaidError(RaidFailure.DEFEATED)
    raid = run["outcome"] if "outcome" in run else tx.snapshot(owner, "raid")
    if not raid or raid["boss"]["uniqueID"] != run["uid"]:
        raise RaidError(RaidFailure.DEFEATED)
    boss = _boss(raid, now, owner == user)
    actual = min(damage, boss["hp"]) if not boss["escaped"] else 0
    boss["hp"] -= actual
    raid["boss"]["hp"] = boss["hp"]
    victory = actual > 0 and not boss["hp"]
    find = points = 0
    # Pre-schedule encounters already use weekly ledgers; keep them on their original one.
    season = raid.get("season", raid["boss"]["currentTime"] // 604800)
    metric = f"raid_points.{season}"
    before = tx.value(user, metric)
    level = boss["lv"]
    money, xp = (25, 5) if actual else (0, 0)
    if victory:
        money, xp = _scale(level, 100, 1000), _scale(level, 20, 600)
    # BV1WU2kBCEKq 00:24: abilities, awakening and grace do not boost raid money or EXP.
    if "outcome" not in run and not boss["escaped"]:
        del raid["fighting"][user]
        if actual:
            hit = raid["hits"].setdefault(str(friends.public_id(tx, user)), dict(
                account=user, count=0, damage=0, damage_points=0, points=0))
            hit["count"] += 1
            hit["damage"] += actual
            # 推算：沿用 Lv1 满血 50 分基准，按等级、实扣血占比和开战斗志倍率向上取整。
            num, den = RATES[run["cost"]].as_integer_ratio()
            divisor = boss["hpMax"] * den
            hit["damage_points"] += (actual * 50 * level * num + divisor - 1) // divisor
        if victory:
            _settle(tx, raid, owner, metric, user, now)
            points = hit["damage_points"]
            find = hit["points"] - points
        tx.store(owner, "raid", raid)
    status = battles.award(tx, user, money, xp)
    result = dict(status, resultType=3 if boss["escaped"] else 1 if not boss["hp"] else 2,
                  ryo=money, exp=xp, findPoint=find, damagePoint=points, beforeTotalPoint=before,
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


def _summon(tx, user, own, catalog, now, period):
    # A retry of INetReqUseItem has no request key. The active encounter is
    # the receipt. MyPageRaidList fetches its details with bigboss_list.
    if _active(own, now):
        return {}
    if usable_item_count(tx, user, BIG_BOSS_TICKET) < 1:
        raise RaidError(RaidFailure.MISSING_TICKET)
    if consume_item(tx, user, BIG_BOSS_TICKET, 1) != BIG_BOSS_TICKET:
        raise RaidError(RaidFailure.UNAVAILABLE)
    if own:
        if own["boss"]["hp"]:
            _finish_attacks(tx, own)
        tx.store(user, "raid_previous", own)
    _new(tx, user, catalog, _next_level(own, now), now, period)
    return {}


def handle(db, user, action, data, catalog):
    with _raid_gate, core.transaction(db, Activities) as tx:
        now = server_clock.unix_seconds()
        # Listings and rankings do not need update locks on other players.
        reader = tx.read_only()
        if action == "bigboss_battleSeq":
            # Match support_bonus lock order before reading either formation.
            friends.lock_participants(tx, user, data.get("helper_id"))
        if action == "use_item":
            if type(data.get("num")) is not int or data["num"] != 1:
                raise ValueError("invalid summon quantity")
            period = discovery(now)
            if not period:
                raise RaidError(RaidFailure.CLOSED)
            # Summoning retires an escaped boss. Take save locks in the
            # same order as lethal attacks, before any lock on the finder.
            current = reader.snapshot(user, "raid")
            if current and current["fighting"] and now >= current["boss"]["escapeTime"]:
                for account in sorted({user, *current["fighting"]}):
                    # A deleted fighter has no raid_run to finish. The
                    # finder's use_item must still retire the escaped boss.
                    if not tx.save_exists(account) and account == user:
                        raise RaidError(RaidFailure.DEFEATED)
        access = reader if action == "bigboss_result" else tx
        state = access.tutorial_state(user)
        if not state or not state[1] or not access.party_members(user, FORMATION_SLOTS):
            raise RaidError(RaidFailure.CLOSED)
        if action == "bigboss_result":
            return result(tx, reader, user, data, now)
        if action == "useBp":
            run = tx.snapshot(user, "raid_run")
            if not run:
                raise RaidError(RaidFailure.DEFEATED)
            return {"m_bp_rec_all": battles.spend(tx, user)["bp_full"]}
        page = data.get("page_no", 1)
        if type(page) is not int or not 0 <= page < 2**31:
            raise ValueError("invalid page")
        own = tx.snapshot(user, "raid")
        if action == "use_item":
            return _summon(tx, user, own, catalog, now, period)
        if action in ("bigboss_top", "bigboss_list"):
            # PanelManager.start renders a null first entry as 未発見.
            personal = _boss(own, now, True) if _active(own, now) else None
            bosses = [personal, *shared_bosses(reader, user, now)]
            count = len(bosses) - int(personal is None)
            if action == "bigboss_list":
                start = max(0, page-1)*10
                return dict(bossList=bosses[start:start+10], pageNo=page, pageNum=(len(bosses)+9)//10,
                            bossNum=count, itemNum=usable_item_count(tx, user, BIG_BOSS_TICKET))
            period = discovery(now)
            points, rank = standings(reader, user, now)
            # MyPageRaidTop.start formats 582 as points remaining and hides 903 only at -1.
            top = dict(num=count, rank=rank, point=points, noEntry=not rank, onSeason=bool(period),
                       failure=False, adv_part_id=0, advPartPlayFlag=0, isStartEvent=False, isEndEvent=False,
                       e_month="", e_day="", e_hour="", e_minute="", next_txt="", reward_name="",
                       next_point=0, model_id=0, remaining_num=-1)
            if period:
                end = datetime.fromtimestamp(period.ends, timezone.utc)
                model = personal["modelID"] if personal else catalog[_enemy(tx, user, catalog, period)]["param"]["model_id"]
                top.update(e_month=end.strftime("%m"), e_day=end.strftime("%d"), e_hour=end.strftime("%H"),
                           e_minute=end.strftime("%M"), model_id=model, reward_name=f"{POINT_MONEY}両",
                           next_point=POINT_INTERVAL - points % POINT_INTERVAL)
            return top
        if action == "bigboss_help":
            if own and own["boss"]["uniqueID"] != data.get("uid"):
                # MyPageRaidConfirmation can still show the previous encounter.
                # Use its terminal state for the message, never for sharing.
                previous = tx.snapshot(user, "raid_previous")
                if (previous and previous["boss"]["uniqueID"] == data.get("uid")
                        and _boss(previous, now, True)["escaped"]):
                    raise RaidError(RaidFailure.ESCAPED)
                raise RaidError(RaidFailure.DEFEATED)
            if not own or not own["boss"]["hp"]:
                raise RaidError(RaidFailure.DEFEATED)
            if now >= own["boss"]["escapeTime"]:
                raise RaidError(RaidFailure.ESCAPED)
            own["shared"] = True
            tx.store(user, "raid", own)
            return {}
        number = data.get("finder_id", friends.public_id(tx, user))
        if type(number) is not int or not 0 < number < 2**31:
            raise ValueError("invalid finder")
        owner = tx.registered_account(number)
        if owner != user and owner not in tx.friends(user):
            raise RaidError(RaidFailure.DEFEATED)
        raid = own if owner == user else tx.snapshot(owner, "raid")
        # A friend can still be viewing the previous encounter after a
        # refresh. Preserve its escape/defeat distinction for _check.
        if raid and data.get("uid", raid["boss"]["uniqueID"]) != raid["boss"]["uniqueID"]:
            raid = tx.snapshot(owner, "raid_previous")
        if not raid or (owner != user and not raid["shared"]):
            raise RaidError(RaidFailure.DEFEATED)
        boss = _boss(raid, now, owner == user)
        if action == "bigboss_history":
            if data.get("uid", boss["uniqueID"]) != boss["uniqueID"] or data.get("lv", boss["lv"]) != boss["lv"]:
                raise RaidError(RaidFailure.DEFEATED)
            return _history(tx, db, user, raid, now, page, catalog)
        _check(boss, data)
        if action == "bigboss_ready":
            return dict(bossParam=boss, bpRates=[dict(point=p, atkRate=r) for p,r in RATES.items()],
                        userID=str(friends.public_id(tx, user)))
        if action == "bigboss_battleSeq":
            return _start(tx, user, owner, boss, raid, data, catalog)
        raise LookupError("unknown raid request")
