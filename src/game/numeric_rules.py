"""Load and validate editable game rules."""

from database import definitions as definition_database
from game.domain import numeric_rules as rules


def _load(domain, path, validator):
    data = definition_database.read_rules(path, domain)
    validator(data)
    return rules._freeze(data)


def load_commander_progression(path):
    return _load("commander_progression_rules", path,
                 rules._validate_commander_progression)


def load_character_progression(path):
    return _load("character_progression_rules", path,
                 rules._validate_character_progression)


def load_recovery_rules(path):
    return _load("recovery_rules", path, rules._validate_recovery)


def load_economy_rewards(path):
    return _load("economy_rules", path, rules._validate_economy_rewards)


def load_home_menu(path):
    return _load("home_menu_rules", path, rules._validate_home_menu)
