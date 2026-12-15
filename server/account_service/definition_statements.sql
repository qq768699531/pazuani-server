-- name: begin_read
BEGIN
-- name: set_application_id
PRAGMA application_id = 1348092994
-- name: set_schema_version
PRAGMA user_version = 3
-- name: application_id
PRAGMA application_id
-- name: schema_version
PRAGMA user_version
-- name: integrity_check
PRAGMA quick_check
-- name: create_characters
CREATE TABLE characters (id INTEGER PRIMARY KEY, name TEXT NOT NULL, model_id INTEGER NOT NULL, rarity INTEGER NOT NULL, awake_model_id INTEGER NOT NULL, collection_no INTEGER NOT NULL UNIQUE, collection_visible INTEGER NOT NULL CHECK(collection_visible IN (0, 1)))
-- name: create_character_parameters
CREATE TABLE character_parameters (id INTEGER PRIMARY KEY, param TEXT NOT NULL, awake_param TEXT NOT NULL, special_id INTEGER NOT NULL, skill_1 INTEGER NOT NULL, skill_2 INTEGER NOT NULL, skill_3 INTEGER NOT NULL, skill_4 INTEGER NOT NULL)
-- name: create_skills
CREATE TABLE skills (id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL, effect_id INTEGER NOT NULL)
-- name: create_skill_effects
CREATE TABLE skill_effects (id INTEGER PRIMARY KEY, param TEXT NOT NULL)
-- name: create_specials
CREATE TABLE specials (id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL, effect_id INTEGER NOT NULL)
-- name: create_special_effects
CREATE TABLE special_effects (id INTEGER PRIMARY KEY, param TEXT NOT NULL)
-- name: create_stars
CREATE TABLE stars (rarity_id INTEGER PRIMARY KEY, star_level INTEGER NOT NULL)
-- name: create_skill_types
CREATE TABLE skill_types (type_index INTEGER PRIMARY KEY)
-- name: create_special_types
CREATE TABLE special_types (type_index INTEGER PRIMARY KEY)
-- name: create_character_special_overrides
CREATE TABLE character_special_overrides (id INTEGER PRIMARY KEY, geo INTEGER, attribute INTEGER, icon_id INTEGER, effect_id INTEGER)
-- name: create_admin_mail_drafts
CREATE TABLE admin_mail_drafts (user_id TEXT PRIMARY KEY, subject TEXT NOT NULL, body TEXT NOT NULL, money INTEGER NOT NULL, anitama INTEGER NOT NULL, revision INTEGER NOT NULL)
-- name: select_characters
SELECT id, name, model_id, rarity, awake_model_id, collection_no, collection_visible FROM characters ORDER BY id
-- name: select_parameters
SELECT id, param, awake_param, special_id, skill_1, skill_2, skill_3, skill_4 FROM character_parameters ORDER BY id
-- name: select_skills
SELECT id, name, description, effect_id FROM skills ORDER BY id
-- name: select_skill_effects
SELECT id, param FROM skill_effects ORDER BY id
-- name: select_specials
SELECT id, name, description, effect_id FROM specials ORDER BY id
-- name: select_special_effects
SELECT id, param FROM special_effects ORDER BY id
-- name: select_stars
SELECT rarity_id, star_level FROM stars ORDER BY rarity_id
-- name: select_skill_types
SELECT type_index FROM skill_types ORDER BY type_index
-- name: select_special_types
SELECT type_index FROM special_types ORDER BY type_index
-- name: select_character_special_overrides
SELECT id, geo, attribute, icon_id, effect_id FROM character_special_overrides ORDER BY id
-- name: select_local_skill_types
SELECT type_index FROM skill_types ORDER BY type_index
-- name: select_local_special_types
SELECT type_index FROM special_types ORDER BY type_index
-- name: has_model
SELECT 1 FROM characters WHERE model_id = ? LIMIT 1
-- name: has_special
SELECT 1 FROM specials WHERE id = ?
-- name: update_character_special
UPDATE character_parameters SET special_id = ? WHERE id = ?
-- name: insert_character
INSERT INTO characters VALUES (?, ?, ?, ?, ?, ?, ?)
-- name: insert_parameter
INSERT INTO character_parameters VALUES (?, ?, ?, ?, ?, ?, ?, ?)
-- name: insert_skill
INSERT INTO skills VALUES (?, ?, ?, ?)
-- name: insert_skill_effect
INSERT INTO skill_effects VALUES (?, ?)
-- name: insert_special
INSERT INTO specials VALUES (?, ?, ?, ?)
-- name: insert_special_effect
INSERT INTO special_effects VALUES (?, ?)
-- name: insert_star
INSERT INTO stars VALUES (?, ?)
-- name: insert_character_special_override
INSERT INTO character_special_overrides VALUES (?, ?, ?, ?, ?)
-- name: insert_skill_type
INSERT INTO skill_types VALUES (?)
-- name: insert_special_type
INSERT INTO special_types VALUES (?)
-- name: begin_write
BEGIN IMMEDIATE
-- name: update_local_ordinary_slots
UPDATE character_parameters SET skill_1=?, skill_2=?, skill_3=?, skill_4=? WHERE id=?
