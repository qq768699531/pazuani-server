import unittest

from tests import boss_settlement


class BossSettlementTests(unittest.TestCase):
    def test_nonlethal_damage_uses_persisted_remaining_hp(self):
        result = boss_settlement.settle_damage(37, 12)
        self.assertEqual(result, {
            "result_type": boss_settlement.RESULT_TYPE_FAILURE,
            "remaining_hp": 25,
        })

    def test_lethal_and_overkill_damage_set_hp_to_zero(self):
        for damage in (17, 90):
            with self.subTest(damage=damage):
                result = boss_settlement.settle_damage(17, damage)
                self.assertEqual(result, {
                    "result_type": boss_settlement.RESULT_TYPE_SUCCESS,
                    "remaining_hp": 0,
                })

    def test_zero_remaining_hp_is_already_successful(self):
        self.assertEqual(
            boss_settlement.settle_damage(0, 0),
            {"result_type": boss_settlement.RESULT_TYPE_SUCCESS, "remaining_hp": 0},
        )

    def test_values_must_be_nonnegative_signed_64_bit_integers(self):
        for remaining_hp, damage in (
                (-1, 0), (0, -1), (2 ** 63, 0), (0, 2 ** 63),
                (True, 0), (0, False), (1.0, 0), (0, 1.0)):
            with self.subTest(remaining_hp=remaining_hp, damage=damage):
                with self.assertRaises(ValueError):
                    boss_settlement.settle_damage(remaining_hp, damage)


if __name__ == "__main__":
    unittest.main()
