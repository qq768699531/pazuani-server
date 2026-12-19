"""List public Famitsu research leads. Never write article content or game data."""
import argparse
import json
from pathlib import Path
import re
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://app.famitsu.com/"


def article_id(value):
    if re.fullmatch(r"[0-9]{8}_[0-9]+", value):
        return value
    url = urlsplit(urljoin(SITE, value))
    if url.hostname == "app.famitsu.com" and re.fullmatch(r"/[0-9]{8}_[0-9]+/?", url.path):
        return url.path.strip("/")
    raise ValueError(value)


class Leads(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = set()
        self.images = set()
        self.title = ""
        self.heading = False
        self.link = None
        self.text = []
        self.done = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self.heading = True
        if tag == "a":
            self.link = attrs.get("href")
        if tag == "img" and not self.done:
            src = urljoin(SITE, attrs.get("src") or "")
            if "/wp-content/uploads/" in src:
                self.images.add(src)

    def handle_endtag(self, tag):
        if tag == "title":
            self.heading = False
        if tag == "a":
            self.link = None

    def handle_data(self, data):
        if self.heading:
            self.title += data
        if self.link and ("パズあに" in data or "あにまる大合戦" in data):
            try:
                self.links.add(article_id(self.link))
            except ValueError:
                pass
        if "この記事のタグ" in data:
            self.done = True
        if not self.done:
            self.text.append(data)


def scan(keys, limit):
    seen = set()
    queue = list(dict.fromkeys(keys))
    while queue and len(seen) < limit:
        key = queue.pop(0)
        if key in seen:
            continue
        if seen:
            time.sleep(1)
        seen.add(key)
        url = SITE + article_id(key) + "/"
        page = Leads()
        try:
            with urlopen(url, timeout=15) as response:
                page.feed(response.read().decode("utf-8"))
        except (OSError, UnicodeError) as error:
            yield {"url": url, "error": str(error)}
            continue
        queue.extend(sorted(page.links - seen))
        body = "".join(page.text)
        yield {"url": url, "title": page.title.split("|")[0].strip() or "无标题或已跳转",
               "signals": [word for word in ("最大LV", "初期", "必殺技", "進化", "覚醒") if word in body],
               "images": sorted(page.images), "related": sorted(page.links - {key})}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("urls", nargs="*", type=article_id)
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()
    rows = json.loads((ROOT / "frontend/src/characters/famitsu.json").read_text(encoding="utf-8"))
    known = {row[field] for row in rows.values() for field in ("source", "artSource") if field in row}
    for result in scan(args.urls or sorted(known), args.limit):
        print(json.dumps(result, ensure_ascii=False), flush=True)
