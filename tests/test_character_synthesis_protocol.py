import json
import unittest

from client import character_synthesis_protocol as protocol


class CharacterSynthesisProtocolTests(unittest.TestCase):
    def payload(self, data):
        return {"user_id": "user", "session_id": "session",
                "synth_json": json.dumps(data)}

    def test_decodes_character_and_material_instance_identities(self):
        payload = self.payload({"char_id": 7, "serial_no": 2, "material": [
            {"char_id": 7, "serial_no": 3}, {"char_id": 8, "serial_no": 0},
        ]})
        self.assertEqual(protocol.decode(payload), ((7, 2), [(7, 3), (8, 0)]))

    def test_rejects_malformed_or_ambiguous_requests(self):
        good = {"char_id": 7, "serial_no": 2, "material": [{"char_id": 8, "serial_no": 0}]}
        cases = [
            {"synth_json": '{"char_id":7,"char_id":8,"serial_no":2,"material":[]}'},
            {"synth_json": good},
            {**self.payload(good), "unexpected": 1},
            self.payload({**good, "material": []}),
            self.payload({**good, "serial_no": True}),
            self.payload({**good, "material": [{"char_id": 7, "serial_no": 2}]}),
            self.payload({**good, "material": good["material"] * 2}),
            self.payload({**good, "material": [{"char_id": 8, "serial_no": -1}]}),
            self.payload({**good, "material": [{"char_id": 8, "serial_no": 0, "x": 1}]}),
        ]
        for payload in cases:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                protocol.decode(payload)


if __name__ == "__main__":
    unittest.main()
