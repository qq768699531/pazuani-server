import unittest
from tools.client_urls import redirect, OLD, LIVE


class ClientURLTests(unittest.TestCase):
    def test_only_first_party_origins_change(self):
        for path in (b"/~app03/HTML/sugoroku/help.php?id={0}", b"/~app03/HTML/topics.php",
                     b"/~app03/v63000/request_home_param.php", b"/~app03/AssetBundles/v63000"):
            data = b"hdr" + OLD + path + b"\x00https://example.com/"
            self.assertEqual(redirect(data), b"hdr" + LIVE + path + b"\x00https://example.com/")
            self.assertEqual(len(redirect(data)), len(data))

    def test_lookalike_and_unknown_origins_are_never_silently_changed(self):
        for value in (OLD + b".other/path", b"http://www.pazuani.net/", b"other"):
            with self.assertRaises(ValueError):
                redirect(value)
