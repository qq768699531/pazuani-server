"""MySQL 8 游戏表。声明顺序同时决定种子字段和批量读写顺序。"""

from sqlalchemy import CheckConstraint, Index, UniqueConstraint, text
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from .rows import Definition, Row, STORAGE, SequenceNumber


class PlayerPreferences(Row):
    __tablename__ = "player_preferences"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    awake_picture: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))
    rem_gacha: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))
    rem_gacha_10: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))
    rem_gacha_boss: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))
    rem_battle: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))
    rem_friend: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))
    rem_help: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))
    rem_evo: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))


class PlayerWallets(Row):
    __tablename__ = "player_wallets"
    __table_args__ = (
        CheckConstraint("money BETWEEN 0 AND 2147483647"),
        CheckConstraint("anitama BETWEEN 0 AND 2147483647"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    money: Mapped[int] = mapped_column(mysql.BIGINT)
    anitama: Mapped[int] = mapped_column(mysql.BIGINT)


class PlayerRecovery(Row):
    __tablename__ = "player_recovery"
    __table_args__ = (
        CheckConstraint("stamina >= 0"),
        CheckConstraint("bp >= 0"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    stamina: Mapped[int] = mapped_column(mysql.BIGINT)
    stamina_anchor: Mapped[int] = mapped_column(mysql.BIGINT)
    bp: Mapped[int] = mapped_column(mysql.BIGINT)
    bp_anchor: Mapped[int] = mapped_column(mysql.BIGINT)
    stamina_max: Mapped[int] = mapped_column(mysql.BIGINT)
    stamina_interval: Mapped[int] = mapped_column(mysql.BIGINT)
    bp_max: Mapped[int] = mapped_column(mysql.BIGINT)
    bp_interval: Mapped[int] = mapped_column(mysql.BIGINT)


class GachaDraws(Row):
    __tablename__ = "gacha_draws"
    __table_args__ = (
        UniqueConstraint("user_id", "request_id"),
        STORAGE,
    )

    id: Mapped[int | None] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=True, nullable=False)
    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256))
    request_id: Mapped[str | None] = mapped_column(mysql.VARCHAR(256))
    count: Mapped[int] = mapped_column(mysql.BIGINT)


class GachaResultNodes(Row):
    __tablename__ = "gacha_result_nodes"

    draw_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    node: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    parent: Mapped[int | None] = mapped_column(mysql.BIGINT)
    field: Mapped[str | None] = mapped_column(mysql.TEXT)
    kind: Mapped[str] = mapped_column(mysql.VARCHAR(96))
    value: Mapped[str | None] = mapped_column(mysql.MEDIUMTEXT)


class BossOffer(Row):
    __tablename__ = "boss_offer"
    __table_args__ = (
        CheckConstraint("id=1"),
        CheckConstraint("price BETWEEN 0 AND 2147483647"),
        CheckConstraint("stock BETWEEN 0 AND 2147483647"),
        STORAGE,
    )

    id: Mapped[int] = mapped_column(mysql.INTEGER, primary_key=True, autoincrement=False)
    price: Mapped[int | None] = mapped_column(mysql.INTEGER)
    stock: Mapped[int | None] = mapped_column(mysql.INTEGER)


class DrawPoolConfig(Row):
    __tablename__ = "draw_pool_config"
    __table_args__ = (
        CheckConstraint("enabled IN (0,1)"),
        CheckConstraint("starts_at < ends_at"),
        STORAGE,
    )

    sequence_no: Mapped[int | None] = mapped_column(SequenceNumber, unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(mysql.VARCHAR(96), primary_key=True)
    title: Mapped[str] = mapped_column(mysql.TEXT)
    description: Mapped[str] = mapped_column(mysql.TEXT)
    starts_at: Mapped[int | None] = mapped_column(mysql.BIGINT)
    ends_at: Mapped[int | None] = mapped_column(mysql.BIGINT)
    enabled: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))


class DailyDrawLimits(Row):
    __tablename__ = "daily_draw_limits"
    __table_args__ = (
        CheckConstraint("free_singles BETWEEN 0 AND 2147483647"),
        STORAGE,
    )

    kind: Mapped[str] = mapped_column(mysql.VARCHAR(96), primary_key=True)
    free_singles: Mapped[int] = mapped_column(mysql.BIGINT)


class CharacterSettings(Row):
    __tablename__ = "character_settings"
    __table_args__ = (
        CheckConstraint("char_id BETWEEN 0 AND 2147483647"),
        CheckConstraint("auto_sell IN (0, 1)"),
        CheckConstraint("auto_awake IN (0, 1)"),
        CheckConstraint("is_high_resolution IN (0, 1)"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    char_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    auto_sell: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))
    auto_awake: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))
    is_high_resolution: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))


class DrawSerials(Row):
    __tablename__ = "draw_serials"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    char_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    last_serial: Mapped[int] = mapped_column(mysql.BIGINT)


class CharacterEncounters(Row):
    __tablename__ = "character_encounters"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    char_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)


class EvolutionItems(Row):
    __tablename__ = "evolution_items"
    __table_args__ = (
        CheckConstraint("evo_item_id BETWEEN 0 AND 2147483647"),
        CheckConstraint("evo_item_num BETWEEN 0 AND 2147483647"),
        CheckConstraint("entry_date BETWEEN -2147483648 AND 2147483647"),
        CheckConstraint("ctgry_id BETWEEN -2147483648 AND 2147483647"),
        CheckConstraint("icon_id BETWEEN -2147483648 AND 2147483647"),
        CheckConstraint("price BETWEEN 0 AND 2147483647"),
        CheckConstraint("anitama BETWEEN 0 AND 2147483647"),
        CheckConstraint("got_flag IN (0, 1)"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    evo_item_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    evo_item_num: Mapped[int] = mapped_column(mysql.BIGINT)
    entry_date: Mapped[int] = mapped_column(mysql.BIGINT)
    ctgry_id: Mapped[int] = mapped_column(mysql.BIGINT)
    icon_id: Mapped[int] = mapped_column(mysql.BIGINT)
    price: Mapped[int] = mapped_column(mysql.BIGINT)
    anitama: Mapped[int] = mapped_column(mysql.BIGINT)
    evolveitem_name: Mapped[str] = mapped_column(mysql.TEXT)
    evolveitem_message: Mapped[str] = mapped_column(mysql.TEXT)
    got_flag: Mapped[int] = mapped_column(mysql.BIGINT)


class StoryGiftClaims(Row):
    __tablename__ = "story_gift_claims"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    adv_part_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    event_type: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    gift_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    gift_hash: Mapped[str] = mapped_column(mysql.TEXT)


class MailRewards(Row):
    __tablename__ = "mail_rewards"
    __table_args__ = (
        CheckConstraint("money BETWEEN 0 AND 2147483647"),
        CheckConstraint("anitama BETWEEN 0 AND 2147483647"),
        CheckConstraint("(item_id IS NULL AND item_num=0) OR (item_id IS NOT NULL AND item_id BETWEEN 0 AND 2147483647 AND item_num BETWEEN 1 AND 2147483647)"),
        CheckConstraint("claimed IN (0, 1)"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    uid: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    money: Mapped[int] = mapped_column(mysql.BIGINT)
    anitama: Mapped[int] = mapped_column(mysql.BIGINT)
    item_id: Mapped[int | None] = mapped_column(mysql.BIGINT)
    item_num: Mapped[int] = mapped_column(mysql.BIGINT, server_default=text("0"))
    claimed: Mapped[int] = mapped_column(mysql.BIGINT)


class RestaurantState(Row):
    __tablename__ = "restaurant_state"
    __table_args__ = (
        CheckConstraint("manpuku_rate BETWEEN 0 AND 1"),
        CheckConstraint("realtime_countdown_end IN (0, 1)"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    manpuku_rate: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False), server_default=text("0"))
    last_home_at: Mapped[str | None] = mapped_column(mysql.TEXT)
    last_exit_at: Mapped[str | None] = mapped_column(mysql.TEXT)
    realtime_countdown_end: Mapped[int] = mapped_column(mysql.BIGINT, server_default=text("0"))


class StoredCharacters(Row):
    __tablename__ = "stored_characters"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    char_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    serial_no: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)


class CharacterInstances(Row):
    __tablename__ = "character_instances"
    __table_args__ = (
        CheckConstraint("char_id BETWEEN 0 AND 2147483647"),
        CheckConstraint("serial_no BETWEEN 0 AND 2147483647"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    char_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    serial_no: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    lv: Mapped[int] = mapped_column(mysql.BIGINT)
    exp: Mapped[int] = mapped_column(mysql.BIGINT)


class CharacterInstanceNodes(Row):
    __tablename__ = "character_instance_nodes"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    char_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    serial_no: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    node: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    parent: Mapped[int | None] = mapped_column(mysql.BIGINT)
    field: Mapped[str | None] = mapped_column(mysql.TEXT)
    kind: Mapped[str] = mapped_column(mysql.VARCHAR(96))
    value: Mapped[str | None] = mapped_column(mysql.MEDIUMTEXT)


class CharacterInventoryInitializations(Row):
    __tablename__ = "character_inventory_initializations"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)


class CharacterFormation(Row):
    __tablename__ = "character_formation"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    equip_tbl_id: Mapped[int] = mapped_column(mysql.BIGINT)


class CharacterFormationTables(Row):
    __tablename__ = "character_formation_tables"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    tbl_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)


class CharacterFormationSlots(Row):
    __tablename__ = "character_formation_slots"
    __table_args__ = (
        CheckConstraint("(char_id IS NULL AND serial_no IS NULL) OR (char_id IS NOT NULL AND serial_no IS NOT NULL)"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    tbl_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    position: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    char_id: Mapped[int | None] = mapped_column(mysql.BIGINT)
    serial_no: Mapped[int | None] = mapped_column(mysql.BIGINT)


class PlayerSaves(Row):
    __tablename__ = "player_saves"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    character_id: Mapped[int] = mapped_column(mysql.BIGINT)


class PendingFriendRequests(Row):
    __tablename__ = "pending_friend_requests"
    __table_args__ = (
        CheckConstraint("sender_id <> recipient_id"),
        STORAGE,
    )

    recipient_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    sender_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)


class Friendships(Row):
    __tablename__ = "friendships"
    __table_args__ = (
        CheckConstraint("first_id < second_id"),
        STORAGE,
    )

    first_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    second_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    since: Mapped[int] = mapped_column(mysql.BIGINT)


class BattleNodes(Row):
    __tablename__ = "battle_nodes"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    slot: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    node: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    parent: Mapped[int | None] = mapped_column(mysql.BIGINT)
    field: Mapped[str | None] = mapped_column(mysql.TEXT)
    kind: Mapped[str] = mapped_column(mysql.VARCHAR(96))
    value: Mapped[str | None] = mapped_column(mysql.MEDIUMTEXT)


class ActivityProgress(Row):
    __tablename__ = "activity_progress"
    __table_args__ = (
        CheckConstraint("value BETWEEN 0 AND 2147483647"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    metric: Mapped[str] = mapped_column(mysql.VARCHAR(480), primary_key=True)
    value: Mapped[int] = mapped_column(mysql.BIGINT)


class ActivityGifts(Row):
    __tablename__ = "activity_gifts"
    __table_args__ = (
        UniqueConstraint("sender", "recipient", "mode", "day"),
        STORAGE,
    )

    uid: Mapped[int | None] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=True, nullable=False)
    sender: Mapped[str] = mapped_column(mysql.VARCHAR(256))
    recipient: Mapped[str] = mapped_column(mysql.VARCHAR(256))
    mode: Mapped[str] = mapped_column(mysql.VARCHAR(96))
    day: Mapped[int] = mapped_column(mysql.BIGINT)
    sender_name: Mapped[str] = mapped_column(mysql.TEXT)
    claimed: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))


class LocalOrders(Row):
    __tablename__ = "local_orders"
    __table_args__ = (
        UniqueConstraint("user_id", "request_key"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256))
    receipt: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    request_key: Mapped[str | None] = mapped_column(mysql.VARCHAR(256))
    mode: Mapped[str] = mapped_column(mysql.VARCHAR(96))
    sale: Mapped[int] = mapped_column(mysql.BIGINT)
    quantity: Mapped[int] = mapped_column(mysql.BIGINT)
    sub: Mapped[int] = mapped_column(mysql.BIGINT)
    created: Mapped[int] = mapped_column(mysql.BIGINT)


class TrainingRuns(Row):
    __tablename__ = "training_runs"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    active_key: Mapped[str | None] = mapped_column(mysql.VARCHAR(256))
    clears: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))


class BuiltinHelpers(Row):
    __tablename__ = "builtin_helpers"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)


class FriendIds(Row):
    __tablename__ = "friend_ids"
    __table_args__ = (
        CheckConstraint("public_id BETWEEN 1 AND 2147483647"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    public_id: Mapped[int] = mapped_column(mysql.BIGINT, unique=True)


class TutorialPending(Row):
    __tablename__ = "tutorial_pending"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    progress: Mapped[int] = mapped_column(mysql.BIGINT, default=0, server_default=text("0"))


class TutorialCompleted(Row):
    __tablename__ = "tutorial_completed"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)


class TutorialTopics(Row):
    __tablename__ = "tutorial_topics"
    __table_args__ = (
        CheckConstraint("seen BETWEEN 0 AND 4294967295"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    seen: Mapped[int] = mapped_column(mysql.BIGINT)


class StoryPlayed(Row):
    __tablename__ = "story_played"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    adv_part_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    event_type: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)


class PlayerItems(Row):
    __tablename__ = "player_items"
    __table_args__ = (
        CheckConstraint("item_id BETWEEN -2147483648 AND 2147483647"),
        CheckConstraint("num BETWEEN 0 AND 2147483647"),
        CheckConstraint("use_item_id BETWEEN -2147483648 AND 2147483647"),
        CheckConstraint("ctgry_id BETWEEN -2147483648 AND 2147483647"),
        CheckConstraint("icon_id BETWEEN -2147483648 AND 2147483647"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    item_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    num: Mapped[int] = mapped_column(mysql.BIGINT)
    use_item_id: Mapped[int] = mapped_column(mysql.BIGINT)
    name: Mapped[str] = mapped_column(mysql.TEXT)
    txt: Mapped[str] = mapped_column(mysql.TEXT)
    ctgry_id: Mapped[int] = mapped_column(mysql.BIGINT)
    icon_id: Mapped[int] = mapped_column(mysql.BIGINT)


class TutorialBp(Row):
    __tablename__ = "tutorial_bp"
    __table_args__ = (
        CheckConstraint("remaining BETWEEN 0 AND 1"),
        CheckConstraint("consumed IN (0, 1)"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    remaining: Mapped[int] = mapped_column(mysql.BIGINT)
    consumed: Mapped[int] = mapped_column(mysql.BIGINT)


class TutorialBossResults(Row):
    __tablename__ = "tutorial_boss_results"
    __table_args__ = (
        CheckConstraint("damage >= 0"),
        CheckConstraint("remaining_bp BETWEEN 0 AND 1"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    damage: Mapped[int] = mapped_column(mysql.BIGINT)
    medal_boost_rate: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    remaining_bp: Mapped[int] = mapped_column(mysql.BIGINT)


class PlayerMail(Row):
    __tablename__ = "player_mail"
    __table_args__ = (
        CheckConstraint("is_html IN (0, 1)"),
        CheckConstraint("opened IN (0, 1)"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    uid: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    subject: Mapped[str] = mapped_column(mysql.TEXT)
    body: Mapped[str] = mapped_column(mysql.TEXT)
    received_at: Mapped[str] = mapped_column(mysql.TEXT)
    is_html: Mapped[int] = mapped_column(mysql.BIGINT)
    opened: Mapped[int] = mapped_column(mysql.BIGINT)


class TutorialMissionBattles(Row):
    __tablename__ = "tutorial_mission_battles"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    max_chain_num: Mapped[int] = mapped_column(mysql.BIGINT)
    sp_attack_num: Mapped[int] = mapped_column(mysql.BIGINT)
    enemy_dead_num: Mapped[int] = mapped_column(mysql.BIGINT)
    delete_block_fire_num: Mapped[int] = mapped_column(mysql.BIGINT)
    delete_block_ice_num: Mapped[int] = mapped_column(mysql.BIGINT)
    delete_block_storm_num: Mapped[int] = mapped_column(mysql.BIGINT)
    delete_block_holy_num: Mapped[int] = mapped_column(mysql.BIGINT)
    delete_block_magic_num: Mapped[int] = mapped_column(mysql.BIGINT)
    delete_block_life_num: Mapped[int] = mapped_column(mysql.BIGINT)


class TutorialMissionEnemies(Row):
    __tablename__ = "tutorial_mission_enemies"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    position: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    enemy: Mapped[int] = mapped_column(mysql.BIGINT)


class ItemMaster(Row):
    __tablename__ = "item_master"

    item_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    use_item_id: Mapped[int] = mapped_column(mysql.BIGINT)
    name: Mapped[str] = mapped_column(mysql.TEXT)
    txt: Mapped[str] = mapped_column(mysql.TEXT)
    ctgry_id: Mapped[int] = mapped_column(mysql.BIGINT)
    icon_id: Mapped[int] = mapped_column(mysql.BIGINT)


class StarterSelections(Row):
    __tablename__ = "starter_selections"
    __table_args__ = (
        CheckConstraint("selection BETWEEN 0 AND 2"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    selection: Mapped[int] = mapped_column(mysql.BIGINT)


class CommanderExperience(Row):
    __tablename__ = "commander_experience"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    experience: Mapped[str] = mapped_column(mysql.TEXT)


class PlayerHomeSettings(Row):
    __tablename__ = "player_home_settings"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    display_name: Mapped[str | None] = mapped_column(mysql.TEXT)
    msn: Mapped[int] = mapped_column(mysql.BIGINT)
    neko: Mapped[int] = mapped_column(mysql.BIGINT)
    bgno: Mapped[int] = mapped_column(mysql.BIGINT)
    fpno: Mapped[int] = mapped_column(mysql.BIGINT)
    reduced_flag: Mapped[int] = mapped_column(mysql.BIGINT)


class CharaBoostRevision(Row):
    __tablename__ = "chara_boost_revision"
    __table_args__ = (
        CheckConstraint("id = 1"),
        CheckConstraint("revision >= 0"),
        STORAGE,
    )

    id: Mapped[int] = mapped_column(mysql.INTEGER, primary_key=True, autoincrement=False)
    revision: Mapped[int] = mapped_column(mysql.BIGINT)


class CharaBoost(Row):
    __tablename__ = "chara_boost"
    __table_args__ = (
        CheckConstraint("chara_id > 0"),
        CheckConstraint("atk_rate > 1"),
        CheckConstraint("normal_stage IN (0, 1)"),
        CheckConstraint("bigboss_stage IN (0, 1)"),
        CheckConstraint("survival_stage IN (0, 1)"),
        CheckConstraint("tough_enemy_stage IN (0, 1)"),
        CheckConstraint("start_date < end_date"),
        UniqueConstraint("chara_id", "start_date", name="uq_chara_boost"),
        STORAGE,
    )

    id: Mapped[int | None] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True, nullable=False)
    chara_id: Mapped[int] = mapped_column(mysql.INTEGER)
    start_date: Mapped[int] = mapped_column(mysql.INTEGER)
    end_date: Mapped[int] = mapped_column(mysql.INTEGER)
    atk_rate: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    normal_stage: Mapped[int] = mapped_column(mysql.INTEGER)
    bigboss_stage: Mapped[int] = mapped_column(mysql.INTEGER)
    survival_stage: Mapped[int] = mapped_column(mysql.INTEGER)
    tough_enemy_stage: Mapped[int] = mapped_column(mysql.INTEGER)


class AccountDeletions(Row):
    __tablename__ = "account_deletions"
    __table_args__ = (
        Index("deadline", "deadline"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    deadline: Mapped[int] = mapped_column(mysql.BIGINT)


class MobageDevices(Row):
    __tablename__ = "mobage_devices"

    device_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256))
    session_id: Mapped[str | None] = mapped_column(mysql.VARCHAR(256), unique=True)


class MobageAccounts(Row):
    __tablename__ = "mobage_accounts"
    __table_args__ = dict(STORAGE, mysql_auto_increment="100000000")

    user_id: Mapped[int | None] = mapped_column(mysql.INTEGER, primary_key=True, autoincrement=True, nullable=False)


class AccountDisplayNames(Row):
    __tablename__ = "account_display_names"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    display_name: Mapped[str] = mapped_column(mysql.TEXT)


class TutorialResourceUses(Row):
    __tablename__ = "tutorial_resource_uses"
    __table_args__ = (
        CheckConstraint("bp_after >= 0"),
        STORAGE,
    )

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    bp_after: Mapped[int] = mapped_column(mysql.BIGINT)
    damage: Mapped[int | None] = mapped_column(mysql.BIGINT)
    medal_boost_rate: Mapped[float | None] = mapped_column(mysql.DOUBLE(asdecimal=False))


class HomeStateMigrations(Row):
    __tablename__ = "home_state_migrations"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    snapshot_hash: Mapped[str] = mapped_column(mysql.TEXT)


class AdminMailDrafts(Row):
    __tablename__ = "admin_mail_drafts"

    user_id: Mapped[str] = mapped_column(mysql.VARCHAR(256), primary_key=True)
    subject: Mapped[str] = mapped_column(mysql.TEXT)
    body: Mapped[str] = mapped_column(mysql.TEXT)
    money: Mapped[int] = mapped_column(mysql.BIGINT)
    anitama: Mapped[int] = mapped_column(mysql.BIGINT)
    revision: Mapped[int] = mapped_column(mysql.BIGINT)


class DrawRosters(Row):
    __tablename__ = "draw_rosters"

    kind: Mapped[str] = mapped_column(mysql.VARCHAR(96), primary_key=True)
    revision: Mapped[int] = mapped_column(mysql.BIGINT)


class DrawMembers(Row):
    __tablename__ = "draw_members"
    __table_args__ = (
        CheckConstraint("weight BETWEEN 1 AND 1000000"),
        STORAGE,
    )

    sequence_no: Mapped[int | None] = mapped_column(SequenceNumber, unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(mysql.VARCHAR(96), primary_key=True)
    char_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    weight: Mapped[int] = mapped_column(mysql.BIGINT)


class LoginRewards(Row):
    __tablename__ = "login_rewards"
    __table_args__ = (
        CheckConstraint("ordinal BETWEEN 1 AND 31"),
        CheckConstraint("amount > 0"),
        UniqueConstraint("period", "ordinal", name="uq_login_rewards"),
        STORAGE,
    )

    id: Mapped[int | None] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True, nullable=False)
    period: Mapped[str] = mapped_column(mysql.CHAR(7))
    ordinal: Mapped[int] = mapped_column(mysql.INTEGER)
    kind: Mapped[str] = mapped_column(mysql.VARCHAR(16))
    amount: Mapped[int] = mapped_column(mysql.INTEGER)
    revision: Mapped[str] = mapped_column(mysql.CHAR(32))


class GiftRevision(Row):
    __tablename__ = "gift_revision"

    id: Mapped[int] = mapped_column(mysql.INTEGER, primary_key=True, autoincrement=False)
    revision: Mapped[int] = mapped_column(mysql.BIGINT)


class GiftMaterials(Row):
    __tablename__ = "gift_materials"

    id: Mapped[int] = mapped_column(mysql.INTEGER, primary_key=True, autoincrement=False)
    category: Mapped[int] = mapped_column(mysql.INTEGER)
    icon: Mapped[int] = mapped_column(mysql.INTEGER)
    price: Mapped[int] = mapped_column(mysql.INTEGER)
    anitama: Mapped[int] = mapped_column(mysql.INTEGER)
    name: Mapped[str] = mapped_column(mysql.TEXT)
    description: Mapped[str] = mapped_column(mysql.TEXT)


class GiftCampaigns(Row):
    __tablename__ = "gift_campaigns"

    id: Mapped[str] = mapped_column(mysql.CHAR(32), primary_key=True)
    position_no: Mapped[int] = mapped_column(mysql.INTEGER)
    kind: Mapped[str] = mapped_column(mysql.VARCHAR(16))
    title: Mapped[str] = mapped_column(mysql.TEXT)
    msg: Mapped[str] = mapped_column(mysql.TEXT)
    starts: Mapped[int] = mapped_column(mysql.INTEGER)
    ends: Mapped[int] = mapped_column(mysql.INTEGER)
    offline_days: Mapped[int] = mapped_column(mysql.INTEGER)


class GiftRewards(Row):
    __tablename__ = "gift_rewards"

    campaign: Mapped[str] = mapped_column(mysql.CHAR(32), primary_key=True)
    ordinal: Mapped[int] = mapped_column(mysql.INTEGER, primary_key=True)
    kind: Mapped[str] = mapped_column(mysql.VARCHAR(16))
    resource_id: Mapped[int] = mapped_column(mysql.INTEGER)
    amount: Mapped[int] = mapped_column(mysql.INTEGER)
    unit_level: Mapped[int] = mapped_column(mysql.INTEGER)


class BossCombatRules(Definition):
    __tablename__ = "boss_combat_rules"

    path: Mapped[str] = mapped_column(mysql.VARCHAR(512), primary_key=True)
    kind: Mapped[str] = mapped_column(mysql.TEXT)
    value: Mapped[str | None] = mapped_column(mysql.LONGTEXT)


class CharacterGraceCapabilities(Definition):
    __tablename__ = "character_grace_capabilities"
    __table_args__ = (
        CheckConstraint("max_slots BETWEEN 0 AND 2147483647"),
        STORAGE,
    )

    char_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    max_slots: Mapped[int] = mapped_column(mysql.BIGINT)


class CharacterInitialValues(Definition):
    __tablename__ = "character_initial_values"

    path: Mapped[str] = mapped_column(mysql.VARCHAR(512), primary_key=True)
    kind: Mapped[str] = mapped_column(mysql.TEXT)
    value: Mapped[str | None] = mapped_column(mysql.LONGTEXT)


class CharacterModels(Definition):
    __tablename__ = "character_models"
    __table_args__ = (
        CheckConstraint("costume_model_id BETWEEN 1 AND 2147483647"),
        STORAGE,
    )

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    model_id: Mapped[int] = mapped_column(mysql.BIGINT)
    awake_model_id: Mapped[int] = mapped_column(mysql.BIGINT)
    costume_model_id: Mapped[int | None] = mapped_column(mysql.BIGINT)


class CharacterParameters(Definition):
    __tablename__ = "character_parameters"

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    named: Mapped[int] = mapped_column(mysql.BIGINT)
    em_attribute: Mapped[int] = mapped_column(mysql.BIGINT)
    em_race: Mapped[int] = mapped_column(mysql.BIGINT)
    em_crest: Mapped[int] = mapped_column(mysql.BIGINT)
    cost: Mapped[int] = mapped_column(mysql.BIGINT)
    em_cnt: Mapped[int] = mapped_column(mysql.BIGINT)
    em_maxlv: Mapped[int] = mapped_column(mysql.BIGINT)
    em_hpmini: Mapped[int] = mapped_column(mysql.BIGINT)
    em_hpmax: Mapped[int] = mapped_column(mysql.BIGINT)
    em_hpnow: Mapped[int] = mapped_column(mysql.BIGINT)
    em_hprate: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_atmini: Mapped[int] = mapped_column(mysql.BIGINT)
    em_atmax: Mapped[int] = mapped_column(mysql.BIGINT)
    em_atrate: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_remini: Mapped[int] = mapped_column(mysql.BIGINT)
    em_remax: Mapped[int] = mapped_column(mysql.BIGINT)
    em_rerate: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_darumadroprateid: Mapped[int] = mapped_column(mysql.BIGINT)
    em_itemdroprateid: Mapped[int] = mapped_column(mysql.BIGINT)
    em_money: Mapped[int] = mapped_column(mysql.BIGINT)
    em_exp: Mapped[int] = mapped_column(mysql.BIGINT)
    em_def: Mapped[int] = mapped_column(mysql.BIGINT)
    em_defrate: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_shadow: Mapped[int] = mapped_column(mysql.BIGINT)
    atk_effect: Mapped[int] = mapped_column(mysql.BIGINT)
    atk_num: Mapped[int] = mapped_column(mysql.BIGINT)
    anitama: Mapped[int] = mapped_column(mysql.BIGINT)
    anitama_awake: Mapped[int] = mapped_column(mysql.BIGINT)
    em_grace_max: Mapped[int] = mapped_column(mysql.BIGINT)
    awake_skill_change: Mapped[int] = mapped_column(mysql.BIGINT)
    grace_slot_get_list_id: Mapped[int] = mapped_column(mysql.BIGINT)
    em_race_name: Mapped[str] = mapped_column(mysql.TEXT)
    has_description: Mapped[int] = mapped_column(mysql.BIGINT)
    awake_hp_up: Mapped[int] = mapped_column(mysql.BIGINT)
    awake_atk_up: Mapped[int] = mapped_column(mysql.BIGINT)
    awake_rec_up: Mapped[int] = mapped_column(mysql.BIGINT)
    awake_sp_up: Mapped[int] = mapped_column(mysql.BIGINT)
    awake_lv: Mapped[int] = mapped_column(mysql.BIGINT)
    awake_lv_max: Mapped[int] = mapped_column(mysql.BIGINT)
    awake_cost: Mapped[int] = mapped_column(mysql.BIGINT)
    awake_sell: Mapped[int] = mapped_column(mysql.BIGINT)


class CharacterSkills(Definition):
    __tablename__ = "character_skills"

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    special_id: Mapped[int] = mapped_column(mysql.BIGINT)
    skill_1: Mapped[int] = mapped_column(mysql.BIGINT)
    skill_2: Mapped[int] = mapped_column(mysql.BIGINT)
    skill_3: Mapped[int] = mapped_column(mysql.BIGINT)
    skill_4: Mapped[int] = mapped_column(mysql.BIGINT)


class CharacterProgressionRules(Definition):
    __tablename__ = "character_progression_rules"

    path: Mapped[str] = mapped_column(mysql.VARCHAR(512), primary_key=True)
    kind: Mapped[str] = mapped_column(mysql.TEXT)
    value: Mapped[str | None] = mapped_column(mysql.LONGTEXT)


class CharacterSpecialOverrides(Definition):
    __tablename__ = "character_special_overrides"

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    geo: Mapped[int | None] = mapped_column(mysql.BIGINT)
    attribute: Mapped[int | None] = mapped_column(mysql.BIGINT)
    icon_id: Mapped[int | None] = mapped_column(mysql.BIGINT)
    effect_id: Mapped[int | None] = mapped_column(mysql.BIGINT)


class CharacterSynthesisRules(Definition):
    __tablename__ = "character_synthesis_rules"

    path: Mapped[str] = mapped_column(mysql.VARCHAR(512), primary_key=True)
    kind: Mapped[str] = mapped_column(mysql.TEXT)
    value: Mapped[str | None] = mapped_column(mysql.LONGTEXT)


class Characters(Definition):
    __tablename__ = "characters"

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(mysql.TEXT)
    star_id: Mapped[int] = mapped_column(mysql.BIGINT)
    collection_no: Mapped[int] = mapped_column(mysql.BIGINT, unique=True)


class ClientSymbols(Definition):
    __tablename__ = "client_symbols"

    enum_name: Mapped[str] = mapped_column(mysql.VARCHAR(160), primary_key=True)
    value: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    symbol: Mapped[str] = mapped_column(mysql.TEXT)


class CommanderProgressionRules(Definition):
    __tablename__ = "commander_progression_rules"

    path: Mapped[str] = mapped_column(mysql.VARCHAR(512), primary_key=True)
    kind: Mapped[str] = mapped_column(mysql.TEXT)
    value: Mapped[str | None] = mapped_column(mysql.LONGTEXT)


class EconomyRules(Definition):
    __tablename__ = "economy_rules"

    path: Mapped[str] = mapped_column(mysql.VARCHAR(512), primary_key=True)
    kind: Mapped[str] = mapped_column(mysql.TEXT)
    value: Mapped[str | None] = mapped_column(mysql.LONGTEXT)


class GachaConfig(Definition):
    __tablename__ = "gacha_config"
    __table_args__ = (
        CheckConstraint("id = 1"),
        CheckConstraint("enabled IN (0, 1)"),
        CheckConstraint("max_inventory BETWEEN 1 AND 2147483647"),
        STORAGE,
    )

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    enabled: Mapped[int] = mapped_column(mysql.BIGINT)
    title: Mapped[str] = mapped_column(mysql.TEXT)
    description: Mapped[str] = mapped_column(mysql.TEXT)
    max_inventory: Mapped[int] = mapped_column(mysql.BIGINT)


class HomeMenuRules(Definition):
    __tablename__ = "home_menu_rules"

    path: Mapped[str] = mapped_column(mysql.VARCHAR(512), primary_key=True)
    kind: Mapped[str] = mapped_column(mysql.TEXT)
    value: Mapped[str | None] = mapped_column(mysql.LONGTEXT)


class MonsterDefinitions(Definition):
    __tablename__ = "monster_definitions"
    __table_args__ = (
        CheckConstraint("enabled IN (0,1)"),
        STORAGE,
    )

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(mysql.TEXT)
    template_id: Mapped[int] = mapped_column(mysql.BIGINT)
    model_id: Mapped[int] = mapped_column(mysql.BIGINT)
    battle_model_id: Mapped[int] = mapped_column(mysql.BIGINT)
    attribute: Mapped[int] = mapped_column(mysql.BIGINT)
    hp: Mapped[int] = mapped_column(mysql.BIGINT)
    attack: Mapped[int] = mapped_column(mysql.BIGINT)
    defense: Mapped[int] = mapped_column(mysql.BIGINT)
    money: Mapped[int] = mapped_column(mysql.BIGINT)
    enabled: Mapped[int] = mapped_column(mysql.BIGINT)


class RecoveryRules(Definition):
    __tablename__ = "recovery_rules"

    path: Mapped[str] = mapped_column(mysql.VARCHAR(512), primary_key=True)
    kind: Mapped[str] = mapped_column(mysql.TEXT)
    value: Mapped[str | None] = mapped_column(mysql.LONGTEXT)


class ResourceOnlyCharacters(Definition):
    __tablename__ = "resource_only_characters"

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)


class SkillEffects(Definition):
    __tablename__ = "skill_effects"

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    em_cnattypeid: Mapped[int] = mapped_column(mysql.BIGINT)
    em_cnat_pink: Mapped[int] = mapped_column(mysql.BIGINT)
    em_cnat_countup: Mapped[int] = mapped_column(mysql.BIGINT)
    em_cnat_ci: Mapped[int] = mapped_column(mysql.BIGINT)
    em_cnat_red: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_cnat_blue: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_cnat_green: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_cnat_yellow: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_cnat_purple: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_cnat_leaderat: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_cnat_friendat: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_cnat_leaderdf: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_cnat_dropdaruma: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_cnat_dropitem: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_cnat_dropbox: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_cnat_bossget: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))
    em_cnat_cf: Mapped[float] = mapped_column(mysql.DOUBLE(asdecimal=False))


class SkillTypes(Definition):
    __tablename__ = "skill_types"

    type_index: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)


class Skills(Definition):
    __tablename__ = "skills"

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(mysql.TEXT)
    description: Mapped[str] = mapped_column(mysql.TEXT)
    effect_id: Mapped[int] = mapped_column(mysql.BIGINT)


class SpecialEffects(Definition):
    __tablename__ = "special_effects"

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    em_geo: Mapped[int] = mapped_column(mysql.BIGINT)
    em_spattribute: Mapped[int] = mapped_column(mysql.BIGINT)
    em_spaticonid: Mapped[int] = mapped_column(mysql.BIGINT)
    em_spateffectid: Mapped[int] = mapped_column(mysql.BIGINT)


class SpecialTypes(Definition):
    __tablename__ = "special_types"

    type_index: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)


class Specials(Definition):
    __tablename__ = "specials"

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(mysql.TEXT)
    description: Mapped[str] = mapped_column(mysql.TEXT)
    effect_id: Mapped[int] = mapped_column(mysql.BIGINT)


class Stars(Definition):
    __tablename__ = "stars"

    star_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    star_level: Mapped[int] = mapped_column(mysql.BIGINT)


class StoryCharacters(Definition):
    __tablename__ = "story_characters"

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(mysql.TEXT)
    model_id: Mapped[int] = mapped_column(mysql.BIGINT)
    star_id: Mapped[int] = mapped_column(mysql.BIGINT)


class StoryGiftDefinitions(Definition):
    __tablename__ = "story_gift_definitions"

    adv_part_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    event_type: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    evolveitem_id: Mapped[int] = mapped_column(mysql.BIGINT)
    evolveitem_num: Mapped[int] = mapped_column(mysql.BIGINT)
    evolveitem_icon: Mapped[int] = mapped_column(mysql.BIGINT)
    ctgry_id: Mapped[int] = mapped_column(mysql.BIGINT)
    price: Mapped[int] = mapped_column(mysql.BIGINT)
    anitama: Mapped[int] = mapped_column(mysql.BIGINT)
    title: Mapped[str] = mapped_column(mysql.TEXT)
    msg: Mapped[str] = mapped_column(mysql.TEXT)
    evolveitem_name: Mapped[str] = mapped_column(mysql.TEXT)
    evolveitem_message: Mapped[str] = mapped_column(mysql.TEXT)


class TutorialSelections(Definition):
    __tablename__ = "tutorial_selections"

    selection: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    character_id: Mapped[int] = mapped_column(mysql.BIGINT)


class TutorialStories(Definition):
    __tablename__ = "tutorial_stories"

    selection: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    adv_part_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    area_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    top_event_id: Mapped[int] = mapped_column(mysql.BIGINT)
    start_event_id: Mapped[int] = mapped_column(mysql.BIGINT)
    end_event_id: Mapped[int] = mapped_column(mysql.BIGINT)
    home_event_id: Mapped[int] = mapped_column(mysql.BIGINT)


class SkillTypeLabels(Definition):
    __tablename__ = "skill_type_labels"

    type_index: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(mysql.TEXT)
    description: Mapped[str] = mapped_column(mysql.TEXT)


class StorySchedule(Definition):
    __tablename__ = "story_schedule"

    part_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    position: Mapped[int] = mapped_column(mysql.BIGINT, unique=True)
    payload: Mapped[str] = mapped_column(mysql.LONGTEXT)


class StoryActors(Definition):
    __tablename__ = "story_actors"

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    payload: Mapped[str] = mapped_column(mysql.LONGTEXT)


class StoryEdits(Definition):
    __tablename__ = "story_edits"

    id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    revision: Mapped[int] = mapped_column(mysql.BIGINT)
    payload: Mapped[str] = mapped_column(mysql.LONGTEXT)


class CharacterAppearances(Definition):
    __tablename__ = "character_appearances"
    __table_args__ = (
        CheckConstraint("unlock_level > 0"),
        STORAGE,
    )

    model_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    unlock_level: Mapped[int] = mapped_column(mysql.INTEGER)


class BattleProfiles(Definition):
    __tablename__ = "battle_profiles"
    __table_args__ = (
        CheckConstraint("attribute BETWEEN 0 AND 4"),
        CheckConstraint("hp > 0"),
        CheckConstraint("attack > 0"),
        STORAGE,
    )

    model_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    book_no: Mapped[int] = mapped_column(mysql.BIGINT)
    name: Mapped[str] = mapped_column(mysql.VARCHAR(255))
    attribute: Mapped[int] = mapped_column(mysql.INTEGER)
    hp: Mapped[int | None] = mapped_column(mysql.BIGINT)
    attack: Mapped[int | None] = mapped_column(mysql.BIGINT)


class EvolutionRoutes(Definition):
    __tablename__ = "evolution_routes"
    __table_args__ = (
        CheckConstraint("dst_stars = src_stars + 1"),
        STORAGE,
    )

    src_book: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    src_model: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    src_name: Mapped[str] = mapped_column(mysql.VARCHAR(255), primary_key=True)
    src_stars: Mapped[int] = mapped_column(mysql.INTEGER, primary_key=True)
    dst_book: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    dst_model: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    dst_name: Mapped[str] = mapped_column(mysql.VARCHAR(255), primary_key=True)
    dst_stars: Mapped[int] = mapped_column(mysql.INTEGER, primary_key=True)


class EvolutionRecipes(Definition):
    __tablename__ = "evolution_recipes"
    __table_args__ = (
        CheckConstraint("slot_no > 0"),
        STORAGE,
    )

    book_no: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    model_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    slot_no: Mapped[int] = mapped_column(mysql.INTEGER, primary_key=True)
    material_id: Mapped[int] = mapped_column(mysql.BIGINT)
    name: Mapped[str] = mapped_column(mysql.VARCHAR(255))


class AwakeningRules(Definition):
    __tablename__ = "awakening_rules"
    __table_args__ = (
        CheckConstraint("identity_type IN ('model','book')"),
        CheckConstraint("slot_no BETWEEN 1 AND 3"),
        CheckConstraint("unlock_level >= 0"),
        STORAGE,
    )

    identity_type: Mapped[str] = mapped_column(mysql.VARCHAR(8), primary_key=True)
    identity_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True)
    slot_no: Mapped[int] = mapped_column(mysql.INTEGER, primary_key=True)
    skill_name: Mapped[str] = mapped_column(mysql.VARCHAR(255))
    unlock_level: Mapped[int] = mapped_column(mysql.INTEGER)


class NormalCampaign(Definition):
    __tablename__ = "normal_campaign"

    area_id: Mapped[int] = mapped_column(mysql.BIGINT, primary_key=True, autoincrement=False)
    position: Mapped[int] = mapped_column(mysql.INTEGER, unique=True)
    stage_id: Mapped[int] = mapped_column(mysql.BIGINT)
    stage_name: Mapped[str] = mapped_column(mysql.VARCHAR(255))
    area_name: Mapped[str] = mapped_column(mysql.VARCHAR(255))
    adv_part_id: Mapped[int] = mapped_column(mysql.BIGINT)
    area_consumption: Mapped[int] = mapped_column(mysql.INTEGER)
    money: Mapped[int] = mapped_column(mysql.BIGINT)
    exp: Mapped[int] = mapped_column(mysql.BIGINT)
    bg_id: Mapped[int] = mapped_column(mysql.INTEGER)
    bgm_id: Mapped[int] = mapped_column(mysql.INTEGER)
    boss_bgm_id: Mapped[int] = mapped_column(mysql.INTEGER)
    game_time: Mapped[int] = mapped_column(mysql.INTEGER)
    prerequisites: Mapped[str] = mapped_column(mysql.LONGTEXT)
    enemies: Mapped[str] = mapped_column(mysql.LONGTEXT)
    drops: Mapped[str | None] = mapped_column(mysql.LONGTEXT)
    options: Mapped[str] = mapped_column(mysql.LONGTEXT)


class QuestMapOverride(Definition):
    __tablename__ = "quest_map_override"
    __table_args__ = (
        CheckConstraint("id=1"),
        STORAGE,
    )

    id: Mapped[int] = mapped_column(mysql.INTEGER, primary_key=True, autoincrement=False)
    map_data: Mapped[str] = mapped_column(mysql.LONGTEXT)
    boards: Mapped[str] = mapped_column(mysql.LONGTEXT)


MODELS = {mapper.local_table.name: mapper.class_ for mapper in Row.registry.mappers}
