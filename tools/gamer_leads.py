"""巴哈姆特《動物戰國大會戰》公开图鉴线索。输出 JSON 行，图片只供人工核对。"""
import argparse
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
BOARD = "https://forum.gamer.com.tw/B.php?bsn=23829"
TOPIC = "https://forum.gamer.com.tw/C.php?bsn=23829&snA="
FIELDS = {"編號", "稀有度", "武將名", "常時能力", "覺醒能力1", "覺醒能力2", "覺醒能力3"}


def verified():
    def records(key):
        path = ROOT / "docs" / f"character_{key}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else data.values()

    known = {221}  # quest.json
    for row in records("guides"):
        known.update(row["sources"])
    for group in ("screens", "icons", "unlisted"):
        for row in records(group):
            known.update(row[key] for key in ("post", "maxPost") if key in row)
            for extra in row.get("additional", []):
                if extra["url"].startswith(TOPIC):
                    known.add(int(extra["url"][len(TOPIC):]))
    return known


class Leads(HTMLParser):
    def __init__(self, board=False):
        super().__init__()
        self.board = board
        self.pages, self.topics = 1, {}
        self.depth, self.images, self.rows = 0, {}, []
        self.columns, self.cells, self.cell = [], [], None
        self.found = False

    def board_link(self, href):
        url = urlsplit(urljoin(BOARD, href))
        params = parse_qs(url.query)
        if url.hostname != "forum.gamer.com.tw" or params.get("bsn") != ["23829"]:
            return
        if url.path == "/C.php" and (key := params.get("snA", [""])[0]).isdecimal():
            self.topics[int(key)] = None
        if url.path == "/B.php" and (page := params.get("page", [""])[0]).isdecimal():
            self.pages = max(self.pages, int(page))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self.board:
            if tag in ("a", "p") and attrs.get("href"):
                self.board_link(attrs["href"])
            return
        if tag == "div" and (self.depth or "c-article__content" in attrs.get("class", "").split()):
            self.depth += 1
            self.found = True
        if not self.depth:
            return
        if tag in ("a", "img"):
            src = attrs.get("data-src") or attrs.get("src") or attrs.get("href") or ""
            url = urlsplit(urljoin(BOARD, src))
            if url.hostname == "truth.bahamut.com.tw" and re.fullmatch(
                    r"/s01/[\w./-]+\.(?:png|jpe?g|gif|webp)", url.path, re.I):
                self.images["https://truth.bahamut.com.tw" + url.path] = None
        if tag == "table":
            self.columns = []
        if tag == "tr":
            self.cells = []
        if tag in ("td", "th"):
            self.cell = ""
        if tag == "br" and self.cell is not None:
            self.cell += "\n"

    def handle_data(self, data):
        if self.cell is not None:
            self.cell += data

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if tag == "div":
            self.depth -= 1
        if tag == "article":
            self.depth = 0
        if tag in ("td", "th") and self.cell is not None:
            self.cells.append(self.cell.strip().split("\n")[0].strip())
            self.cell = None
        if tag == "tr":
            if "編號" in self.cells:
                self.columns = self.cells
            else:
                row = {k: v for k, v in zip(self.columns, self.cells) if k in FIELDS}
                if row.get("編號", "").isdecimal() and row.get("武將名"):
                    self.rows.append(row)
        if tag == "table" or not self.depth:
            self.columns, self.cell = [], None


def read_page(cache, key, url, *, offline=False, refresh=False):
    path, fixture = cache / f"{key}.json", cache / f"{key}.html"
    if not refresh and path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if not refresh and fixture.exists():
        html = fixture.read_text(encoding="utf-8")
    elif offline:
        return None
    else:
        time.sleep(5)
        with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as response:
            html = response.read().decode("utf-8")
    parser = Leads(key.startswith("b"))
    parser.feed(html)
    parser.close()
    if not (parser.topics or parser.found):
        raise ValueError(f"未识别版面或正文，未缓存 {url}")
    data = (dict(pages=parser.pages, topics=list(parser.topics)) if parser.board else
            dict(url=url, images=list(parser.images), rows=parser.rows))
    if not offline:
        cache.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        temp.replace(path)
    return data


def scan(cache, topics=(), limit=10, offline=False, refresh=False):
    queue = dict.fromkeys(topics)
    if not queue:
        page, last = 1, 1
        while page <= last:
            data = read_page(cache, f"b{page}", f"{BOARD}&page={page}", offline=offline, refresh=refresh)
            if data:
                queue.update(dict.fromkeys(data["topics"]))
                last = max(last, data["pages"])
            page += 1
    known = set() if offline or refresh else verified()
    for topic in queue:
        key = f"t{topic}"
        if not offline and (refresh or not any((cache / (key + ext)).exists() for ext in (".json", ".html"))):
            if topic in known or limit <= 0:
                continue
            limit -= 1
        data = read_page(cache, key, TOPIC + str(topic), offline=offline, refresh=refresh)
        if data:
            yield data


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("topics", nargs="*", type=int, help="限定 snA，省略时自动遍历版面")
    cli.add_argument("--cache", type=Path, default=ROOT / "runtime/character-audit/gamer")
    cli.add_argument("--limit", type=int, default=10, help="本次最多联网读取的主题数，默认 10")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="只读缓存，支持 b页号.html 和 t主题号.html")
    mode.add_argument("--refresh", action="store_true", help="重取指定范围，含已核实的帖子")
    try:
        for lead in scan(**vars(cli.parse_args())):
            print(json.dumps(lead, ensure_ascii=False), flush=True)
    except HTTPError as error:
        raise SystemExit("HTTP 429，停止访问，请稍后续查" if error.code == 429 else str(error))
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
