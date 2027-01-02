"""卡池展示与实际抽取共用开放条件、候选名单和保底筛选。"""

from dataclasses import dataclass

from database import core, gacha as store, gift_store
from database.activities import Activities
from game import character_evolution, draw_costs, draw_pools, gacha, server_clock


@dataclass
class Panels:
    now: int
    configs: dict
    materials: dict
    tickets: dict
    steps: list
    shared: str | None
    box_size: int = 0
    can_draw: bool = False


def _step_preview(catalog, routes, featured):
    # CStepUpPanel.setData 0x57E610–0x57E724 从主图下一星开始逐项加星。
    forms = []
    current = catalog[featured]
    while current["star_level"] > 5:
        sources = [src for src, dst in routes.items() if dst == featured]
        if len(sources) != 1:
            break
        source = catalog[sources[0]]
        if (source["star_level"] + 1 != current["star_level"]
                or source["param"]["rarity_id"] + 1 != current["param"]["rarity_id"]
                or source["model_id"] == current["model_id"]):
            break
        forms.append(current["model_id"])
        current, featured = source, sources[0]
    # Ticket.reflectionData 即使没有进化资料也会读取第 0 项。
    return current["param"], forms[::-1] or [current["model_id"]]


def for_player(db, user, catalog):
    with core.transaction(db, Activities) as tx:
        now = server_clock.unix_seconds()
        rosters = {}
        configs = gacha.visible_configs(tx, catalog, now, rosters=rosters)
        shared = gacha.active_panel_kind(configs, now)
        result = Panels(now, configs, {}, {}, [], shared)
        for kind in (gacha.friend_kind(rosters), "wonder", "black", "gold", "silver", shared):
            if kind in rosters and kind != "box":
                result.materials[kind] = draw_costs.material_panel(tx, user, kind, now)
        for kind, _, item in gacha.BILL_TABS.values():
            if kind in rosters:
                result.tickets[kind] = draw_costs.ticket_draws(tx, user, kind, now) if item else 0
        if shared == "box":
            box, _ = gacha.box_pool(tx, catalog, user, rosters[shared][0])
            result.box_size = len(box)
            result.can_draw = bool(box) and not draw_costs.stock_blocked(tx, user)
        items = None
        for group, kind in gacha.steps(rosters).items():
            if items is None:
                items = gift_store.items(tx)
                routes = character_evolution.routes(tx, catalog)
            step = tx.value(user, kind) % len(gacha.STEP_KEYS)
            preview = _step_preview(catalog, routes, rosters[kind][0][0])
            result.steps.append((configs[kind], group, step, *preview, items[gacha.STEP_KEYS[step]][1],
                                 draw_costs.ticket_draws(tx, user, kind, now)))
        return result


@dataclass(frozen=True)
class Offer:
    kind: str
    title: str
    pool: list
    weights: dict
    guaranteed: list
    bonuses: tuple
    cost: draw_pools.DrawCost | None
    material: str | None


def public_offers(db, catalog, name):
    # 公示按新箱计算，不读取个人库存和已抽走的名单。
    with core.read(db) as reader:
        tx = Activities(reader)
        now = server_clock.unix_seconds()
        rosters = {}
        if name == "boss":
            if None in store.boss_offer(reader):
                return []
            configs = {"boss": draw_pools.config(reader, "boss")}
            if draw_pools.is_open(configs["boss"], now):
                pool, weights = gacha.configured_pool(tx, catalog, "boss")
                if pool:
                    rosters["boss"] = pool, weights
        else:
            configs = gacha.visible_configs(tx, catalog, now, rosters=rosters)
        shared = gacha.active_panel_kind(configs, now)
        selected = {
            "friend": (gacha.friend_kind(rosters),),
            "campaign": ("wonder", "black", "gold", "silver", "limited_friend", shared),
            "steps": gacha.steps(rosters).values(),
            "shared": (shared,),
        }.get(name, (name,))
        result = []
        items = None
        for kind in selected:
            if kind not in rosters:
                continue
            pool, weights = rosters[kind]
            step = draw_pools.is_step(kind)
            cost = draw_pools.draw_cost(reader, kind) if kind in draw_pools.UNIT_COSTS else None
            if items is None and (step or cost and cost.item is not None):
                items = gift_store.items(reader)
            material = None
            if cost and cost.item is not None:
                row = items.get(cost.item)
                if not row or not row[1]:
                    raise LookupError("missing draw material")
                material = row[1]
            guaranteed = gacha.guaranteed_pool(catalog, kind, pool) if kind == "rare_10" or step else []
            bonuses = tuple(items[item][1] for item in gacha.STEP_KEYS) if step else ()
            result.append(Offer(kind, configs[kind].title, pool,
                                dict.fromkeys(pool, 1) if kind == "box" else weights,
                                guaranteed, bonuses, cost, material))
        return result
