"""Home responses from persisted state and provisional editable numeric rules."""

import hashlib
import json

from game import cat_battles, challenge_battles, event_battles, gacha, raids
from game import character_inventory
from game import commander_state
import database
import database.character
import database.core
import database.commander
import database.player
from game import numeric_rules
from game import recovery
from game import server_clock
from game import shop_limits
from game import shop_catalog
import database.activities


MAX_INT = 2 ** 31 - 1


class HomeUnavailable(LookupError):
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


def project(db, user_id, commander_rules, resource_rules, *, now=None):
    with database.commander.commander_transaction(db) as transaction:
        return _project_in_transaction(transaction, user_id, commander_rules, resource_rules, now)


def _project_in_transaction(transaction, user_id, commander_rules, resource_rules, now):
    if transaction.commander_experience(user_id) is None:
        raise HomeUnavailable("commander_progress_requires_migration")
    progress = commander_state.position(transaction, user_id, commander_rules)
    balance = transaction.wallet_balance(user_id)
    if balance is None:
        raise HomeUnavailable("wallet_missing")
    rules = commander_state.recovery_rules(progress.level, resource_rules)
    user = {"lv": progress.level, "exp": progress.experience,
            "ryo": balance[0], "anitama": balance[1], "bp_max": rules.bp_max}
    level = {"pl_beforexp": progress.before_experience,
             "pl_nextexp": progress.next_experience,
             "pl_maxconsumption": rules.stamina_max}
    for field, key in (("pl_maxcost", "max_team_cost"), ("pl_maxfriend", "max_friends")):
        growth = commander_rules[key]
        level[field] = min(growth["cap"], growth["base"] + growth["per_level"] * (progress.level - 1))
    if any(type(value) is not int or not 0 <= value <= MAX_INT
           for value in (*user.values(), *level.values())):
        raise OverflowError("home progress exceeds client integer range")
    result = {"user_status": user, "lv_status": level}
    if transaction.read(user_id) is None:
        raise HomeUnavailable("recovery_state_requires_migration")
    resources = recovery.update_in_transaction(transaction, user_id, rules, now=now)
    if resources is None:
        raise HomeUnavailable("recovery_state_unavailable")
    user.update({
        "stamina": resources["stamina"], "bp": resources["bp"],
        "stm_need_sec": resources["stamina_next"] or rules.stamina_interval,
        "bp_need_sec": resources["bp_next"] or rules.bp_interval,
    })
    result.update({"rec_stm_h": 3600 // rules.stamina_interval,
                   "rec_bp_h": 3600 // rules.bp_interval})
    return result


def save_settings(db, user_id, display_name, settings):
    """Trusted internal settings writer, not a client-controlled state-granting API."""
    numeric_rules.validate_display_name(display_name)
    numeric_rules.validate_home_settings(settings)
    with database.commander.commander_transaction(db) as transaction:
        existing = transaction.home_settings(user_id)
        if existing is None:
            transaction.create_home_settings(user_id, display_name, dict(settings), [], [])
        else:
            transaction.update_home_settings(user_id, display_name, dict(settings), existing[2], existing[3])


def _initialize_display_name(transaction, user_id, name, display_name):
    numeric_rules.validate_display_name(display_name)
    if name is not None:
        return name
    if transaction.initialize_home_display_name(user_id, display_name) != 1:
        raise HomeUnavailable("home_display_name_initialization_failed")
    row = transaction.home_settings(user_id)
    if row is None or row[0] is None:
        raise HomeUnavailable("home_display_name_initialization_failed")
    numeric_rules.validate_display_name(row[0])
    return row[0]


def _menu_settings(row):
    name, settings, descriptions, buttons = row
    if name is not None:
        numeric_rules.validate_display_name(name)
    numeric_rules.validate_home_settings(settings)
    if descriptions != [] or buttons != []:
        raise LookupError("active home event mappings unavailable")
    return name, settings, descriptions, buttons


def _account_display_name(transaction, user_id):
    name = transaction.account_display_name(user_id)
    if name is not None:
        numeric_rules.validate_display_name(name)
    return name


def initialize_display_name(db, user_id, default_display_name):
    """Persist the account name independently and initialize a save's missing name."""
    numeric_rules.validate_display_name(default_display_name)
    with database.commander.commander_transaction(db) as transaction:
        # Lock the save before the account name, as menu() does.
        has_save = transaction.save_exists(user_id)
        name = _account_display_name(transaction, user_id)
        if name is None:
            transaction.initialize_account_display_name(user_id, default_display_name)
            name = _account_display_name(transaction, user_id)
            if name is None:
                raise HomeUnavailable("account_display_name_initialization_failed")
        if not has_save:
            return True
        row = transaction.home_settings(user_id)
        if row is None:
            raise HomeUnavailable("home_settings_missing")
        home_name, _, _, _ = _menu_settings(row)
        _initialize_display_name(transaction, user_id, home_name, name)
        return True


def menu(db, user_id, economy_rules, catalog=None):
    """Initialize an existing home's missing name durably before projecting its menu."""
    with database.commander.commander_transaction(db) as transaction:
        if not transaction.save_exists(user_id):
            return None
        row = transaction.home_settings(user_id)
        if row is None:
            raise HomeUnavailable("home_settings_missing")
        name, settings, descriptions, buttons = _menu_settings(row)
        reader = database.core.snapshot_reader(transaction.definition_connection())
        inventory = database.character.CharacterInventoryTransaction(reader)
        equipment = character_inventory.equip_data_in_transaction(inventory, user_id, catalog)
        party = character_inventory.home_party_from_equipment(equipment)
        if party is None:
            return None
        if cat_battles.deadline(catalog) is not None:
            settings = dict(settings, neko=1)
        if inventory.tutorial_state(user_id)[1]:
            # 6.3.0 home_button_kyoteki and home_button_ky, independent of
            # cockpit priority. The agreed weekly label does not reset either event.
            deadline = challenge_battles.survival_info()["end_date"]
            buttons = []
            if challenge_battles.available(catalog):
                buttons.append(dict(iNo=5, szLable=deadline))
            if event_battles.awake_mode(database.activities.Activities(reader), user_id, catalog):
                buttons.append(dict(iNo=3, szLable=deadline))
        fields = ("gauge_red_white_limit", "gauge_red_limit", "gauge_orange_limit",
                  "gauge_yellow_limit", "gauge_white_limit", "gauge_black_limit")
        thresholds = economy_rules["restaurant"]["gauge_thresholds"]
        if name is None:
            account_name = _account_display_name(transaction, user_id)
            name = _initialize_display_name(
                transaction, user_id, name,
                account_name or numeric_rules.load_home_menu(reader)["initial_display_name"])
        return {"name": name, **settings, **dict(zip(fields, thresholds)),
                "dscr": descriptions, "btn": buttons, "pp": party}


def mypage(db, user_id, commander_rules, resource_rules, *, now=None, catalog=None, assets=None):
    now = server_clock.unix_seconds() if now is None else now
    snapshot = _mypage_snapshot(db, user_id, commander_rules, resource_rules, now, catalog, assets)
    if snapshot is None:
        return None
    data, chara_id, table_count, summary, limits = snapshot
    # Response formatting must not undo committed resource recovery.
    data["user_status"].update({
        **limits, "chara_id": chara_id,
        "tutorial_step": summary.pop("tutorial_step"), "new_tutorial": summary.pop("new_tutorial"),
    })
    data.update({
        **summary, "numEquipTable": table_count,
        "shop_items": shop_catalog.items(), "medal_boost_text": "",
        "now_unix_time": now,
    })
    return data


def _activity_panel(tx, user, catalog, db, now, tutorial, assets):
    # MyPageDirector reads these IDs before requesting individual event screens.
    events = None if tutorial else catalog
    challenges = int(challenge_battles.available(events))
    # MyPageCockpit reads the unclaimed counts separately at 0x5C1300–0x5C1314.
    campaign = dict(cam_anitama=[], bigBoss=0, bigbossStartTime=0, bigbossEndTime=0,
                    sugoroku_present_num=len(tx.inbox(user, "sugoroku")),
                    quest_present_num=len(tx.inbox(user, "quest")))
    if raids.available(events):
        # Opening the list creates one personal encounter. A home read must not
        # create an encounter, start its timer or consume a reward.
        count = raids.active_count(tx, user, now)
        end = server_clock.week_end(now)
        campaign.update(bigBoss=count, bigbossStartTime=end - 604800, bigbossEndTime=end)
    configs = gacha.visible_configs(tx, catalog, now) if catalog else {}
    return dict(friend_p=tx.value(user, "friend"), campaign=campaign,
                gachaPossible=any(c.is_open(now) for c in configs.values()),
                survival_id=challenges, tough_enemy_id=challenges,
                **event_battles.home(tx, user, events, db, assets))


def _mypage_snapshot(db, user_id, commander_rules, resource_rules, now, catalog, assets):
    """Recovery commits only with a valid formation, summary and capacity snapshot."""
    # v63000 MyPageResponse. Lock progress and recovery before opening the read snapshot.
    with database.commander.commander_transaction(db) as tx:
        if not tx.save_exists(user_id):
            return None
        challenge_battles.settle_expired_survival(tx, user_id, now)
        data = _project_in_transaction(tx, user_id, commander_rules, resource_rules, now)
        reader = database.core.snapshot_reader(tx.definition_connection())
        inventory = database.character.CharacterInventoryTransaction(reader)
        equipment = character_inventory.equip_data_in_transaction(inventory, user_id, catalog)
        if equipment is None:
            raise HomeUnavailable("save_missing")
        tables = equipment["equipData"]
        selected = next(table for table in tables["tbl_list"] if table["tbl_id"] == tables["equip_tbl_id"])
        leader = next((unit for unit in selected["charaList"] if unit["char_id"] != -1), None)
        if leader is None:
            raise HomeUnavailable("formation_has_no_character")
        summary = database.player.mypage_summary(reader, user_id)
        if summary is None:
            raise HomeUnavailable("save_missing")
        activities = database.activities.Activities(reader)
        data.update(_activity_panel(activities, user_id, catalog, db, now, summary["new_tutorial"], assets))
        limits = shop_limits.saved_limits(activities, user_id)
        chara_id = leader["char_id"]
        # INetReqMyPage.callback (0x6A0E70) replaces the puzzle's color selector
        # after request_new_tutorial. Only the first run needs it here.
        if summary["new_tutorial"] and activities.snapshot(user_id, "tutorial.battle"):
            chara_id = inventory.starter_selection(user_id)
            if chara_id is None:
                raise HomeUnavailable("tutorial_selection_missing")
        return data, chara_id, character_inventory.FORMATION_TABLES, summary, limits


def consume_tutorial_bp(db, user_id, commander_rules, resource_rules, *, now=None):
    with database.commander.commander_transaction(db) as transaction:
        if not transaction.tutorial_pending(user_id):
            return None
        progress = commander_state.position(transaction, user_id, commander_rules)
        rules = commander_state.recovery_rules(progress.level, resource_rules)
        if transaction.read(user_id) is None:
            raise LookupError("recovery state requires explicit migration")
        previous = transaction.tutorial_resource_use(user_id)
        cost = resource_rules["bp_costs"]["boss_host"] if previous is None else 0
        resources = recovery.update_in_transaction(
            transaction, user_id, rules, resource="bp" if cost else None, amount=cost, now=now)
        if previous is None:
            transaction.record_tutorial_resource_use(user_id, resources["bp"])
        return {"m_bp_rec_all": resources["bp_full"]}


def record_tutorial_boss_result(db, user_id, damage, rate):
    with database.commander.commander_transaction(db) as transaction:
        if not transaction.tutorial_pending(user_id):
            return None
        receipt = transaction.tutorial_resource_use(user_id)
        if receipt is None:
            return None
        if receipt[1] is not None:
            return receipt[0] if receipt[1:] == (damage, rate) else None
        transaction.record_tutorial_resource_result(user_id, damage, rate)
        return receipt[0]


def migrate_legacy(db, user_id, snapshot, commander_rules, resource_rules, *, now=None):
    """Import an operator-verified snapshot; never infer or overwrite player state."""
    required = {"experience", "money", "anitama", "stamina", "bp", "stamina_anchor",
                "bp_anchor", "display_name", "settings"}
    if not isinstance(snapshot, dict) or set(snapshot) != required:
        raise ValueError("complete legacy home snapshot required")
    numeric_rules.validate_display_name(snapshot["display_name"])
    numeric_rules.validate_home_settings(snapshot["settings"])
    if any(type(snapshot[key]) is not int or snapshot[key] < 0 for key in required - {
            "display_name", "settings"}):
        raise ValueError("invalid legacy home snapshot")
    now = server_clock.unix_seconds() if now is None else now
    if (type(now) is not int or not 0 <= now <= MAX_INT
            or any(snapshot[key] > MAX_INT for key in ("money", "anitama", "stamina_anchor", "bp_anchor"))
            or snapshot["stamina_anchor"] > now or snapshot["bp_anchor"] > now):
        raise ValueError("legacy home snapshot outside protocol or clock range")
    progress = commander_state._curve(commander_rules).gain(snapshot["experience"], 0)
    rules = commander_state.recovery_rules(progress.level, resource_rules)
    if snapshot["stamina"] > rules.stamina_max or snapshot["bp"] > rules.bp_max:
        raise ValueError("legacy resources exceed configured cap")
    digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    policy = (rules.stamina_max, rules.stamina_interval, rules.bp_max, rules.bp_interval)
    expected_recovery = (snapshot["stamina"], snapshot["stamina_anchor"],
                         snapshot["bp"], snapshot["bp_anchor"], *policy)
    with database.commander.commander_transaction(db) as transaction:
        if not transaction.save_exists(user_id):
            raise LookupError("save unavailable")
        previous = transaction.home_migration(user_id)
        if previous is not None:
            if previous != digest:
                raise recovery.RecoveryConflict("legacy snapshot conflicts with prior migration")
            return
        experience = transaction.commander_experience(user_id)
        balance = transaction.wallet_balance(user_id)
        existing_recovery = transaction.read(user_id)
        settings = transaction.home_settings(user_id)
        expected_settings = dict(snapshot["settings"])
        if ((experience is not None and experience != snapshot["experience"])
                or (balance is not None and balance != (snapshot["money"], snapshot["anitama"]))
                or (existing_recovery is not None and existing_recovery != expected_recovery)
                or (settings is not None and (
                    settings[0] not in (None, snapshot["display_name"])
                    or settings[1] != snapshot["settings"]
                    or settings[2] != [] or settings[3] != []))):
            raise recovery.RecoveryConflict("legacy snapshot conflicts with existing player state")
        if experience is None:
            transaction.initialize_commander_experience(user_id, snapshot["experience"])
        if balance is None:
            transaction.create_wallet(user_id, snapshot["money"], snapshot["anitama"])
        if existing_recovery is None:
            transaction.save(user_id, *expected_recovery[:4], policy)
        if settings is None:
            transaction.create_home_settings(user_id, snapshot["display_name"], expected_settings, [], [])
        elif settings[0] is None:
            transaction.update_home_settings(user_id, snapshot["display_name"], expected_settings, [], [])
        transaction.record_home_migration(user_id, digest)
