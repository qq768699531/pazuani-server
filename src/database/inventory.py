from sqlalchemy import select, tuple_, update
from sqlalchemy.dialects.mysql import insert

from . import player_queries as queries
from . import structured_values, tables
from .core import Operations, require_save
from .tables import EvolutionItems as Item, MobageDevices as Device, PlayerHomeSettings as Home


_CHARACTER_COLUMNS = ("char_id", "serial_no", "lv", "exp")


def _read_character(connection, user_id, character_id, serial_no):
    row = connection.get(tables.CharacterInstances, user_id=user_id, char_id=character_id, serial_no=serial_no)
    if row is None:
        return None
    nodes = connection.find(tables.CharacterInstanceNodes, order_by=(tables.CharacterInstanceNodes.node,),
                            user_id=user_id, char_id=character_id, serial_no=serial_no)
    return _decode_character(character_id, serial_no, (row.lv, row.exp),
                             ((n.node, n.parent, n.field, n.kind, n.value) for n in nodes))


def owned_instances(connection, character_id):
    """Lock every owner, including storage. Bound the larger node reads by batch."""
    card, node = tables.CharacterInstances, tables.CharacterInstanceNodes
    owners = connection.fetch(card, order_by=(card.user_id, card.serial_no), char_id=character_id)
    while batch := owners.fetchmany(100):
        cards = list(card.rows(batch))
        nodes = {(row.user_id, row.serial_no): [] for row in cards}
        statement = (select(node).where(node.char_id == character_id,
                                        tuple_(node.user_id, node.serial_no).in_(nodes.keys()))
                     .order_by(node.user_id, node.serial_no, node.node))
        for row in node.rows(connection.execute(statement)):
            nodes[row.user_id, row.serial_no].append((row.node, row.parent, row.field, row.kind, row.value))
        for row in cards:
            instance = _decode_character(character_id, row.serial_no, (row.lv, row.exp),
                                         nodes[row.user_id, row.serial_no])
            yield instance


def _decode_character(character_id, serial_no, row, nodes):
    value = structured_values.unflatten(
        nodes, dict(zip(_CHARACTER_COLUMNS, (character_id, serial_no, *row))))
    if (not isinstance(value, dict)
            or any(type(value.get(key)) is not int or value[key] != expected
                   for key, expected in zip(_CHARACTER_COLUMNS, (character_id, serial_no, *row)))):
        raise ValueError("invalid stored character fields")
    return value


def _character_value(data, character_id, serial_no):
    value = data
    if (not isinstance(value, dict) or value.get("char_id") != character_id
            or value.get("serial_no") != serial_no or type(value.get("lv")) is not int
            or type(value.get("exp")) is not int):
        raise ValueError("invalid character instance identity")
    return value, structured_values.flatten(value, _CHARACTER_COLUMNS)


def _write_character_nodes(connection, user_id, character_id, serial_no, rows):
    connection.add_all(tables.CharacterInstanceNodes(user_id, character_id, serial_no, *row) for row in rows)


def _update_character(connection, user_id, character_id, serial_no, data):
    value, rows = _character_value(data, character_id, serial_no)
    changed = connection.change(
                  tables.CharacterInstances, dict(lv=value['lv'], exp=value['exp']), user_id=user_id,
                  char_id=character_id, serial_no=serial_no).rowcount
    if changed != 1:
        raise LookupError("character instance unavailable")
    connection.remove(tables.CharacterInstanceNodes, user_id=user_id, char_id=character_id, serial_no=serial_no)
    _write_character_nodes(connection, user_id, character_id, serial_no, rows)


def grace_capacity(connection, character_id):
    rule = connection.get(tables.CharacterGraceCapabilities, char_id=character_id)
    return None if rule is None else rule.max_slots


def _experience_text(value):
    # 经验以无符号十进制文本存储，超过 BIGINT 的值也要能原样读回。
    if type(value) is not int or value < 0:
        raise ValueError("invalid commander experience")
    return str(value)


class InventoryTransaction(Operations):
    def save_exists(self, user_id):
        return queries.save_exists(self.connection, user_id)

    def commander_experience(self, user_id):
        row = self.connection.get(tables.CommanderExperience, user_id=user_id)
        if row is None:
            return None
        value = row.experience
        if (not isinstance(value, str) or not value.isascii() or not value.isdecimal()
                or (len(value) > 1 and value[0] == "0")):
            raise ValueError("invalid stored commander experience")
        return int(value)

    def home_settings(self, user_id):
        row = self.connection.get(tables.PlayerHomeSettings, user_id=user_id)
        if row is None:
            return None
        return row.display_name, dict(msn=row.msn, neko=row.neko, bgno=row.bgno,
                                      fpno=row.fpno, reduced_flag=row.reduced_flag)

    def create_home_settings(self, user_id, display_name, settings):
        require_save(self.connection, user_id)
        self.connection.add(tables.PlayerHomeSettings(user_id, display_name, **settings))

    def update_home_settings(self, user_id, display_name, settings):
        changed = self.connection.change(tables.PlayerHomeSettings, dict(display_name=display_name, **settings),
                                          user_id=user_id)
        if changed.rowcount != 1:
            raise LookupError("home settings unavailable")

    def initialize_home_display_name(self, user_id, display_name):
        return self.connection.execute(update(Home).where(
            Home.user_id == user_id, Home.display_name.is_(None)).values(display_name=display_name)).rowcount

    def create_mobage_account(self):
        cursor = self.connection.allocate_account()
        if not cursor.rowcount:
            raise LookupError("Mobage user ID range exhausted")
        return str(cursor.lastrowid)

    def mobage_device(self, device_id):
        conn = self.connection
        if conn.write:
            # Lock first login before allocating the account ID, including a new device.
            conn.execute(insert(Device.__table__).values(device_id=device_id, user_id="")
                         .on_duplicate_key_update(device_id=Device.device_id))
            return conn.execute(select(Device.user_id, Device.session_id).where(
                Device.device_id == device_id, Device.user_id != "")).fetchone()
        return conn.fetch(
                   tables.MobageDevices, tables.MobageDevices.user_id, tables.MobageDevices.session_id,
                   device_id=device_id).fetchone()

    def mobage_login(self, device_id, user_id, session_id):
        self.connection.sync(tables.MobageDevices(device_id, user_id, session_id))

    def mobage_logout(self, device_id, session_id):
        return self.connection.change(Device, dict(session_id=None), device_id=device_id, session_id=session_id).rowcount

    def account_display_name(self, user_id):
        row = self.connection.fetch(
                  tables.AccountDisplayNames, tables.AccountDisplayNames.display_name, user_id=user_id).fetchone()
        return None if row is None else row[0]

    def initialize_account_display_name(self, user_id, display_name):
        return self.connection.add(tables.AccountDisplayNames(user_id, display_name), ignore=True).rowcount

    def set_account_name(self, user_id, name):
        return self.connection.change(tables.AccountDisplayNames, dict(display_name=name),
                                      user_id=user_id).rowcount

    def set_home_name(self, user_id, name):
        return self.connection.change(Home, dict(display_name=name), user_id=user_id).rowcount

    def tutorial_resource_use(self, user_id):
        return self.connection.fetch(
                   tables.TutorialResourceUses, tables.TutorialResourceUses.bp_after,
                   tables.TutorialResourceUses.damage, tables.TutorialResourceUses.medal_boost_rate,
                   user_id=user_id).fetchone()

    def tutorial_pending(self, user_id):
        return self.connection.exists(tables.TutorialPending, user_id=user_id)

    def tutorial_state(self, user_id):
        return queries.tutorial_state(self.connection, user_id)

    def complete_tutorial(self, user_id):
        self.connection.add(tables.TutorialCompleted(user_id))
        self.connection.remove(tables.TutorialPending, user_id=user_id)

    def update_tutorial_progress(self, user_id, progress):
        self.connection.change(tables.TutorialPending, dict(progress=progress), user_id=user_id)

    def record_tutorial_resource_use(self, user_id, bp_after):
        require_save(self.connection, user_id)
        self.connection.add(tables.TutorialResourceUses(user_id, bp_after, None, None))

    def record_tutorial_resource_result(self, user_id, damage, rate):
        self.connection.change(
            tables.TutorialResourceUses, dict(damage=damage, medal_boost_rate=rate), user_id=user_id)

    def initialize_commander_experience(self, user_id, value):
        require_save(self.connection, user_id)
        self.connection.add(tables.CommanderExperience(user_id, _experience_text(value)))

    def save_commander_experience(self, user_id, value):
        changed = self.connection.change(
            tables.CommanderExperience, dict(experience=_experience_text(value)), user_id=user_id).rowcount
        if not changed:
            raise LookupError("commander experience unavailable")

    def evolution_items(self, user_id):
        return self.connection.fetch(
                   tables.EvolutionItems, tables.EvolutionItems.evo_item_id, tables.EvolutionItems.evo_item_num,
                   tables.EvolutionItems.entry_date, tables.EvolutionItems.ctgry_id,
                   tables.EvolutionItems.icon_id, tables.EvolutionItems.price, tables.EvolutionItems.anitama,
                   tables.EvolutionItems.evolveitem_name, tables.EvolutionItems.evolveitem_message,
                   tables.EvolutionItems.got_flag, order_by=(tables.EvolutionItems.evo_item_id,), user_id=user_id).fetchall()

    def evolution_item_sale_data(self, user_id, item_id):
        return self.connection.fetch(
                   tables.EvolutionItems, tables.EvolutionItems.evo_item_num, tables.EvolutionItems.price,
                   tables.EvolutionItems.anitama, user_id=user_id, evo_item_id=item_id).fetchone()

    def ensure_wallet(self, user_id, money, anitama):
        require_save(self.connection, user_id)
        self.connection.add(tables.PlayerWallets(user_id, money, anitama), ignore=True)

    def wallet_balance(self, user_id):
        return self.connection.fetch(
                   tables.PlayerWallets, tables.PlayerWallets.money, tables.PlayerWallets.anitama,
                   user_id=user_id).fetchone()

    def create_wallet(self, user_id, money, anitama):
        require_save(self.connection, user_id)
        self.connection.add(tables.PlayerWallets(user_id, money, anitama))

    def deduct_evolution_items(self, user_id, item_id, num):
        self.connection.execute(update(Item).where(
            Item.user_id == user_id, Item.evo_item_id == item_id).values(evo_item_num=Item.evo_item_num - num))

    def update_wallet_balance(self, user_id, money, anitama):
        self.connection.change(tables.PlayerWallets, dict(money=money, anitama=anitama), user_id=user_id)

    def story_gift_claims(self, user_id, adv_part_id, event_type):
        return self.connection.fetch(
                   tables.StoryGiftClaims, tables.StoryGiftClaims.gift_id, tables.StoryGiftClaims.gift_hash,
                   user_id=user_id, adv_part_id=adv_part_id, event_type=event_type).fetchall()

    def story_gift_claim(self, key):
        user, part, event, gift = key
        return self.connection.fetch(tables.StoryGiftClaims, tables.StoryGiftClaims.gift_hash,
                                      user_id=user, adv_part_id=part, event_type=event, gift_id=gift).fetchone()

    def evolution_item_details(self, user_id, item_id):
        return self.connection.fetch(
                   tables.EvolutionItems, tables.EvolutionItems.evo_item_num, tables.EvolutionItems.ctgry_id,
                   tables.EvolutionItems.icon_id, tables.EvolutionItems.price, tables.EvolutionItems.anitama,
                   tables.EvolutionItems.evolveitem_name, tables.EvolutionItems.evolveitem_message,
                   user_id=user_id, evo_item_id=item_id).fetchone()

    def save_material(self, user_id, item_id, count, timestamp, properties, *, acquired):
        require_save(self.connection, user_id)
        row = Item(user_id, item_id, count, timestamp, *properties, got_flag=int(acquired))
        self.connection.sync(row, only=(Item.evo_item_num, Item.got_flag))

    def record_story_gift_claim(self, key, gift_hash):
        require_save(self.connection, key[0])
        self.connection.add(tables.StoryGiftClaims(*key, gift_hash))
