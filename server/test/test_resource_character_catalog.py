import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import character_definitions as definitions
import generate_character_catalog as generator


class ResourceCharacterCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.resources = self.root / "resources"
        self.large = self.resources / "UI" / "img_character" / "texture_char"
        self.small = self.resources / "UI" / "img_character_s" / "texture_char_s"
        self.large.mkdir(parents=True)
        self.small.mkdir(parents=True)
        self.output = self.root / "output"
        for model in (9, 1, 5):
            (self.large / f"No_{model}.assetbundle").write_bytes(b"fixture")
        for model in (1, 5, 17):
            (self.small / f"S_No_{model}.assetbundle").write_bytes(b"fixture")

    def test_exact_texture_scope_union_and_materialized_files_use_explicit_local_id_convention(self):
        (self.large / "unrelated.txt").write_text("No_99", encoding="ascii")
        other = self.resources / "UI" / "other"
        other.mkdir()
        (other / "No_99.assetbundle").write_bytes(b"fixture")
        self.assertEqual(generator.resource_model_ids(self.resources), [1, 5, 9, 17])
        catalog = generator.generate_resources(self.resources, self.output)
        self.assertEqual(set(catalog), {1, 5, 9, 17})
        self.assertEqual({path.stem for path in (self.output / "characters").glob("*.json")},
                         {"1", "5", "9", "17"})
        for identifier, character in catalog.items():
            self.assertEqual((character["id"], character["model_id"], character["param"]["em_id"]),
                             (identifier, identifier, identifier))
            self.assertTrue(character["param"]["em_spat"])
            self.assertTrue(character["param"]["em_cnat"])
            self.assertTrue(character["param"]["em_cnat2"])
        second = self.root / "second"
        generator.generate_resources(self.resources, second)
        for path in self.output.rglob("*.json"):
            self.assertEqual(path.read_bytes(), (second / path.relative_to(self.output)).read_bytes())

    def test_individual_file_edit_changes_only_that_character_without_runtime_template_dependency(self):
        original = generator.generate_resources(self.resources, self.output)
        path = self.output / "characters" / "5.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["parameters"]["param"]["em_atmini"] = 345
        skills_path = self.output / "skills.json"
        skills = json.loads(skills_path.read_text(encoding="utf-8"))
        skills.append({**skills[1], "id": 99, "name": "Specific skill"})
        skills_path.write_text(json.dumps(skills), encoding="utf-8")
        record["parameters"]["skill_ids"]["em_cnat"] = 99
        path.write_text(json.dumps(record), encoding="utf-8")
        with mock.patch.object(definitions, "DEFAULT_TEMPLATE", self.root / "missing-template.json"):
            loaded = definitions.load(self.output)
        self.assertEqual(loaded[5]["param"]["em_atmini"], 345)
        self.assertEqual(loaded[5]["param"]["em_cnat"]["em_cnatname"], "Specific skill")
        for identifier in (1, 9, 17):
            self.assertEqual(loaded[identifier], original[identifier])
        record["parameters"]["skill_ids"]["em_cnat"] = 998
        path.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "character_id=5 field=em_cnat skill_id=998"):
            definitions.load(self.output)

    def test_malformed_resource_ids_fail_before_creating_output(self):
        for filename in ("No_bad.assetbundle", "No_01.assetbundle",
                         "No_2147483648.assetbundle"):
            path = self.large / filename
            path.write_bytes(b"fixture")
            with self.subTest(filename=filename), self.assertRaises(ValueError):
                generator.generate_resources(self.resources, self.output)
            self.assertFalse(self.output.exists())
            path.unlink()
        (self.large / "No_19.assetbundle").write_bytes(b"")
        with self.assertRaises(ValueError):
            generator.generate_resources(self.resources, self.output)
        self.assertFalse(self.output.exists())

    def test_missing_counterpart_is_included_but_missing_or_conflicting_definition_fails(self):
        generator.generate_resources(self.resources, self.output)
        path = self.output / "characters" / "9.json"
        source = path.read_bytes()
        path.unlink()
        with self.assertRaisesRegex(ValueError, "resource model coverage"):
            definitions.load(self.output)
        path.write_bytes(source)
        record = json.loads(source)
        record["parameters"]["id"] = 17
        path.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "conflicting character definition file: 9.json"):
            definitions.load(self.output)
        path.write_bytes(source)
        model_path = self.output / "model_ids.json"
        model_path.write_text("[1, 5, 9, 17, 17]", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "resource model coverage"):
            definitions.load(self.output)
