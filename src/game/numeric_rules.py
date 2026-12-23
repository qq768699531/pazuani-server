"""Load editable rules and expose the existing calculator API."""

from database import definitions as definition_database
from game.domain import numeric_rules as rules
from game.domain.numeric_rules import (
    MAX_CLIENT_INT,
    commander_experience_required,
    commander_cumulative_experience_for_level,
    commander_level_for_total_experience,
    add_total_experience,
    character_max_level,
    validate_character_level,
    character_experience_required,
    character_cumulative_experience_for_level,
    character_level_for_total_experience,
    character_reinforcement_cost,
    character_breakthrough_cost,
    character_attributes,
    stamina_cap_for_commander_level,
    validate_display_name,
    validate_home_settings,
)


def _load(domain, path, validator):
    data = definition_database.read_rules(path or definition_database.DEFAULT_PATH, domain)
    validator(data)
    return rules._freeze(data)


def load_commander_progression(path=None):
    return _load("commander_progression_rules", path,
                 rules._validate_commander_progression)


def load_character_progression(path=None):
    return _load("character_progression_rules", path,
                 rules._validate_character_progression)


def load_recovery_rules(path=None):
    return _load("recovery_rules", path, rules._validate_recovery)


def load_economy_rewards(path=None):
    return _load("economy_rules", path, rules._validate_economy_rewards)


def load_boss_combat(path=None):
    return _load("boss_combat_rules", path, rules._validate_boss_combat)


def load_home_menu(path=None):
    return _load("home_menu_rules", path, rules._validate_home_menu)
