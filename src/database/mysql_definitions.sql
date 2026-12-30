-- name: publish_catalog
RENAME TABLE
    pending_awakening_rules TO awakening_rules,
    pending_battle_profiles TO battle_profiles,
    pending_boss_combat_rules TO boss_combat_rules,
    pending_character_appearances TO character_appearances,
    pending_character_grace_capabilities TO character_grace_capabilities,
    pending_character_initial_values TO character_initial_values,
    pending_character_models TO character_models,
    pending_character_parameters TO character_parameters,
    pending_character_progression_rules TO character_progression_rules,
    pending_character_skills TO character_skills,
    pending_character_special_overrides TO character_special_overrides,
    pending_character_synthesis_rules TO character_synthesis_rules,
    pending_characters TO characters,
    pending_client_symbols TO client_symbols,
    pending_commander_progression_rules TO commander_progression_rules,
    pending_economy_rules TO economy_rules,
    pending_evolution_recipes TO evolution_recipes,
    pending_evolution_routes TO evolution_routes,
    pending_gacha_config TO gacha_config,
    pending_home_menu_rules TO home_menu_rules,
    pending_monster_definitions TO monster_definitions,
    pending_normal_campaign TO normal_campaign,
    pending_quest_map_override TO quest_map_override,
    pending_recovery_rules TO recovery_rules,
    pending_resource_only_characters TO resource_only_characters,
    pending_skill_effects TO skill_effects,
    pending_skill_type_labels TO skill_type_labels,
    pending_skill_types TO skill_types,
    pending_skills TO skills,
    pending_special_effects TO special_effects,
    pending_special_types TO special_types,
    pending_specials TO specials,
    pending_stars TO stars,
    pending_story_actors TO story_actors,
    pending_story_characters TO story_characters,
    pending_story_edits TO story_edits,
    pending_story_gift_definitions TO story_gift_definitions,
    pending_story_schedule TO story_schedule,
    pending_tutorial_selections TO tutorial_selections,
    pending_tutorial_stories TO tutorial_stories;

-- name: publish_rules
RENAME TABLE
    pending_awakening_rules TO awakening_rules,
    pending_battle_profiles TO battle_profiles,
    pending_character_appearances TO character_appearances,
    pending_evolution_recipes TO evolution_recipes,
    pending_evolution_routes TO evolution_routes,
    pending_normal_campaign TO normal_campaign,
    pending_quest_map_override TO quest_map_override;

-- name: publish_game_rules
RENAME TABLE
    pending_awakening_rules TO awakening_rules,
    pending_normal_campaign TO normal_campaign,
    pending_quest_map_override TO quest_map_override;
