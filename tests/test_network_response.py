"""Android 6.3.0 NETWORK_RESPONSE_ID, Cpp2IL token 0x20005CE."""
import csv
import re
import unittest
from pathlib import Path

from client.network_response import NETWORK_RESPONSE_ID


class NetworkResponseTests(unittest.TestCase):
    def test_reference_covers_every_original_enum_name_and_value(self):
        source = Path(__file__).resolve().parents[1] / "docs/evidence/network_response_id.csv"
        with source.open(encoding="utf8", newline="") as stream:
            rows = [(row["id"], row["NETWORK_RESPONSE_ID"]) for row in csv.DictReader(stream)]
        self.assertEqual(len(rows), 43)
        actual = [(str(member.value), name) for name, member in NETWORK_RESPONSE_ID.__members__.items()]
        self.assertEqual(actual, rows)
        source = Path("../pazuani-decompile/Pazuani-6.3.0/evidence/unity-recovery/"
                      "cpp2il-csharp-reference/NETWORK_RESPONSE_ID.cs")
        if source.is_file():
            pairs = re.findall(r"^\s*([A-Z0-9_]+) = (\d+)", source.read_text(encoding="utf8"), re.M)
            self.assertEqual(actual, [(number, name) for name, number in pairs])
