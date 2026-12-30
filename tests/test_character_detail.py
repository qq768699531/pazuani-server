import copy
import unittest

from game import character_detail, skill_definitions


def fixture():
    skill = {key: 0 for key in skill_definitions.SKILL_INTS | skill_definitions.SKILL_NUMBERS}
    skill.update({"em_cnatname": "skill", "em_cnatinst": "effect"})
    special = {key: 0 for key in skill_definitions.SPECIAL_INTS}
    special.update({"em_spatname": "special", "em_spatinst": "effect"})
    status = {
        "em_spat": special, "has_description": True,
        **{key: copy.deepcopy(skill) for key in ("em_cnat", "em_cnat2", "em_cnat3", "em_cnat4")},
    }
    return {5: {"status": status, "description": {"name": "name", "description": "detail"}}}


class CharacterDetailTests(unittest.TestCase):
    def test_exact_responses_and_independent_copies(self):
        catalog = fixture()
        status = character_detail.status(catalog[5]["status"])
        self.assertEqual(status, catalog[5]["status"])
        self.assertEqual(character_detail.description(catalog[5]["description"]), catalog[5]["description"])
        status["em_cnat"]["em_cnatname"] = "changed"
        self.assertEqual(catalog[5]["status"]["em_cnat"]["em_cnatname"], "skill")

    def test_missing_and_invalid_ids_are_not_successes(self):
        for value in (None, True, 5.0, "5", 2 ** 31):
            with self.subTest(value=value), self.assertRaises(ValueError):
                character_detail.public_detail(value, fixture(), want_status=True)
        with self.assertRaises(LookupError):
            character_detail.public_detail(9, fixture(), want_status=True)
        with self.assertRaises(LookupError):
            character_detail.public_detail(5, {5: {"model_id": 1, "param": {"em_id": 5}}}, want_status=False)
        with self.assertRaises(ValueError):
            character_detail.public_detail({"chara_id": 5}, fixture(), want_status=True)

    def test_empty_skill_text_is_preserved_without_creating_an_effect(self):
        status = fixture()[5]["status"]
        status["em_spat"].update(em_geo=0, em_spatname="なし", em_spatinst="")
        for kind, name in ((0, ""), (10000, "なし"), (69, "skill")):
            with self.subTest(kind=kind):
                status["em_cnat"].update(em_cnattypeid=kind, em_cnatname=name, em_cnatinst="")
                self.assertEqual(character_detail.status(status), status)
        status["em_cnat"]["em_cnatname"] = ""
        with self.assertRaises(ValueError):
            character_detail.status(status)
        status["em_cnat"]["em_cnatname"] = "skill"
        status["em_spat"]["em_geo"] = 6
        with self.assertRaises(ValueError):
            character_detail.status(status)

    def test_partial_or_blank_detail_never_returns_success(self):
        for change in ("missing_special", "missing_skill", "blank_name", "nonfinite", "bad_flag"):
            catalog = fixture()
            status = catalog[5]["status"]
            if change == "missing_special":
                del status["em_spat"]
            elif change == "missing_skill":
                status["em_cnat2"] = None
            elif change == "blank_name":
                status["em_cnat"]["em_cnatname"] = " "
            elif change == "nonfinite":
                status["em_cnat"]["em_cnat_red"] = float("nan")
            else:
                status["has_description"] = 1
            with self.subTest(change=change), self.assertRaises(ValueError):
                character_detail.status(catalog[5]["status"])
        for value in ("", "  ", None):
            catalog = fixture()
            catalog[5]["description"]["description"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                character_detail.description(catalog[5]["description"])


if __name__ == "__main__":
    unittest.main()
