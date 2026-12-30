import hashlib
import unittest
from unittest.mock import patch

from tools import quest_client_wait as quest


class QuestClientWaitTests(unittest.TestCase):
    def test_resume_checks_the_existing_queue_without_requeuing_the_map(self):
        # The coroutine's state 1 performs the real RequestExist check and
        # state 2 used to continue directly to object lookup.
        code = b"\x00" * 0x70BBCC + bytes.fromhex("800b0054 1f050071 a0070054") + b"next"
        with patch.object(quest, "LIB_SHA256", hashlib.sha256(code).hexdigest()):
            result = quest.wait_for_map(code)
        self.assertEqual(result[:0x70BBCC], code[:0x70BBCC])
        self.assertEqual(result[0x70BBD0:], code[0x70BBD0:])
        for offset in (0x70BBCC, 0x70BBD4):
            branch = int.from_bytes(result[offset:offset + 4], "little")
            self.assertEqual(branch & 0xFF00001F, 0x54000000)  # b.eq
            self.assertEqual(offset + ((branch >> 5) & 0x7FFFF) * 4, 0x70BCC8)

    def test_unknown_build_or_unexpected_branch_is_rejected(self):
        for code in (b"not the original", bytes(0x70BBD8)):
            with self.assertRaises(ValueError):
                quest.wait_for_map(code)
            with patch.object(quest, "LIB_SHA256", hashlib.sha256(code).hexdigest()):
                with self.assertRaises(ValueError):
                    quest.wait_for_map(code)
