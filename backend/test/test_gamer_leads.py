import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from tools import gamer_leads as gamer


IMAGE = "https://truth.bahamut.com.tw/s01/201309/999999.PNG"
BODY = f"""
<div class="author">private</div><img src="{IMAGE.replace('999999', '111')}">
<article><div class="c-article__content">
  private<div><a href="{IMAGE}"><img data-src="{IMAGE}?w=1000"></a></div>
  <table><tr><th>編號</th><th>武將名</th><th>覺醒能力1</th><th>帳號</th></tr>
    <tr><td>001</td><td>武將</td><td>技能 LV1 [+0]<br>说明</td><td>private</td></tr>
    <tr><td></td><td>未编号</td></tr></table>
</div></article><img src="{IMAGE.replace('999999', '222')}">"""


class GamerLeadsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cache = Path(temp.name)
        self.start_patch("time")
        self.fetch = self.start_patch("urlopen")

    def start_patch(self, attr):
        context = patch("tools.gamer_leads." + attr)
        self.addCleanup(context.stop)
        return context.start()

    def test_offline_board_pagination_and_explicit_table_numbers_only(self):
        self.cache.joinpath("b1.html").write_text(
            '<a href="?page=2&amp;bsn=23829">2</a><a href="C.php?bsn=60404&snA=10">公告</a>'
            '<a href="C.php?bsn=23829&snA=12">未缓存</a>',
            encoding="utf-8")
        link = '<p href="C.php?bsn=23829&snA=11&tnum=2">主题</p>'
        self.cache.joinpath("b2.html").write_text(link * 2, encoding="utf-8")
        for topic in (10, 11):
            self.cache.joinpath(f"t{topic}.html").write_text(BODY, encoding="utf-8")
        self.assertEqual(list(gamer.scan(self.cache, offline=True)), [{
            "url": gamer.TOPIC + "11", "images": [IMAGE],
            "rows": [{"編號": "001", "武將名": "武將", "覺醒能力1": "技能 LV1 [+0]"}],
        }])
        self.fetch.assert_not_called()
        self.assertFalse(list(self.cache.glob("*.json")))

    def test_resume_skips_verified_and_cached_requests(self):
        self.fetch.side_effect = lambda *_args, **_kwargs: io.BytesIO(BODY.encode())
        for topic in (7000, 7001):
            list(gamer.scan(self.cache, [221, 7000, 7000, 7001], limit=1))
            self.assertEqual(self.fetch.call_args.args[0].full_url, gamer.TOPIC + str(topic))
        self.assertNotIn("private", self.cache.joinpath("t7000.json").read_text(encoding="utf-8"))
        list(gamer.scan(self.cache, [221], refresh=True))
        self.assertEqual(self.fetch.call_count, 3)
        self.assertEqual(self.fetch.call_args.args[0].full_url, gamer.TOPIC + "221")

    def test_rate_limit_stops_the_batch_and_keeps_cache(self):
        self.fetch.side_effect = HTTPError(gamer.TOPIC, 429, "Too Many Requests", {}, None)
        cache = self.cache / "t221.json"
        cache.write_text(json.dumps({"rows": []}), encoding="utf-8")
        with self.assertRaises(HTTPError):
            list(gamer.scan(self.cache, [221, 222], refresh=True))
        self.fetch.assert_called_once()
        self.assertEqual(json.loads(cache.read_text(encoding="utf-8")), {"rows": []})
