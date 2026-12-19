"""Collect public character reference posts. Never writes to the game databases."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from html import escape
import json
from pathlib import Path
import os
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
POST = re.compile(r"https://(?:www\.)?(?:x|twitter)\.com/(RacjinTweet|racjin_pazani)/status/([0-9]{15,20})\b", re.I)


def links(text):
    return {number: f"https://x.com/{author}/status/{number}" for author, number in POST.findall(text)}


def fetch(url, limit=2_000_000):
    with urlopen(Request(url, headers={"User-Agent": "PazuaniResearch/1.0"}), timeout=20) as response:
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("response too large")
        return data


def archive(term, token, pages):
    """Optional paid X API search. Send credentials only to the official search endpoint."""
    query = f"(from:RacjinTweet OR from:racjin_pazani) has:images ({term})"
    params = {"query": query, "max_results": 100, "expansions": "author_id", "user.fields": "username"}
    for _ in range(pages):
        url = "https://api.x.com/2/tweets/search/all?" + urlencode(params)
        request = Request(url)
        request.add_unredirected_header("Authorization", f"Bearer {token}")
        with urlopen(request, timeout=30) as response:
            result = json.load(response)
        if result.get("errors"):
            raise ValueError(result["errors"])
        authors = {u["id"]: u["username"] for u in result.get("includes", {}).get("users", [])}
        for post in result.get("data", []):
            yield f'https://x.com/{authors[post["author_id"]]}/status/{post["id"]}'
        cursor = result.get("meta", {}).get("next_token")
        if not cursor:
            break
        params["next_token"] = cursor


def lookup(url):
    author, number = POST.fullmatch(url).groups()
    embed = json.loads(fetch("https://publish.x.com/oembed?" + urlencode({"url": url})))
    if embed["url"].lower() != url.lower():
        raise ValueError("unexpected X permalink")
    tweet = json.loads(fetch(f"https://api.fxtwitter.com/{author}/status/{number}"))["tweet"]
    if str(tweet["id"]) != number or tweet["author"]["screen_name"].lower() != author.lower():
        raise ValueError("unexpected post or author")
    photos = [{"url": p["url"], "width": p["width"], "height": p["height"]}
              for p in (tweet.get("media") or {}).get("photos", [])]
    return {"url": url, "author": author, "id": number, "date": tweet["created_at"],
            "text": tweet["text"], "photos": photos}


def photo(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != "pbs.twimg.com" or not parts.path.startswith("/media/"):
        raise ValueError("unexpected photo host")
    data = fetch(url, 24_000_000)
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg", data
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", data
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp", data
    raise ValueError("unsupported image")


def collect(url, folder):
    number = url.rsplit("/", 1)[1]
    path = folder / f"{number}.json"
    try:
        if path.exists():
            row = json.loads(path.read_text(encoding="utf-8"))
            if row["url"].lower() != url.lower():
                raise ValueError("cached permalink mismatch")
        else:
            row = lookup(url)
        for index, item in enumerate(row["photos"], 1):
            if item.get("file") and (folder / item["file"]).is_file():
                continue
            ext, data = photo(item["url"])
            item["file"] = f"{number}-{index}.{ext}"
            (folder / item["file"]).write_bytes(data)
        path.write_text(json.dumps(row, ensure_ascii=False, indent=2), encoding="utf-8")
        return row
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(url, exc)
        return None


def preview_models(folder):
    """Use the existing admin preview reader, never the player database."""
    from admin import preview
    from resource_catalog import load_runtime_catalog

    runtime = ROOT / "runtime"
    root, catalog = load_runtime_catalog(runtime)
    metadata = preview.metadata_path(runtime, root)
    matches = json.loads((ROOT / "docs/character_post_matches.json").read_text(encoding="utf-8"))
    try:
        for match in matches.values():
            model = match["model"]
            path = folder / f"model-{model}.png"
            if not path.exists():
                data = preview.character_image(catalog, {"model_id": model}, "portrait", metadata)
                path.write_bytes(data)
    finally:
        preview.shutdown()


def report(folder, rows):
    matches = json.loads((ROOT / "docs/character_post_matches.json").read_text(encoding="utf-8"))
    html = ['<!doctype html><meta charset="utf-8"><title>武将资料 · X</title>',
            '<style>body{font:16px/1.6 system-ui;margin:2em auto;max-width:1000px}'
            'article{border-top:1px solid #ccc;padding:1em}img{max-width:100%;max-height:660px}img[src^="model-"]{width:320px}</style>',
            f'<h1>武将资料 · {len(rows)} 条 X 原帖</h1>',
            '<input type="search" placeholder="搜索武将、活动或帖子编号" style="padding:10px;width:100%">',
            """<script>document.querySelector('input').oninput = e => {
              const norm = s => s.normalize('NFKC').toLowerCase().replaceAll('・','')
              for (const item of document.querySelectorAll('article'))
                item.hidden = !norm(item.textContent + item.querySelector('a').href).includes(norm(e.target.value))
            }</script>"""]
    for row in rows:
        html.append(f'<article><a href="{escape(row["url"])}">@{escape(row["author"])} · '
                    f'{escape(row["date"])}</a><p>{escape(row["text"])}</p>')
        for number, match in matches.items():
            if match["source"] != row["url"]:
                continue
            label = f'No.{number} {match["name"]} · 候选模型 {match["model"]}'
            if "maxHp" in match:
                label += (f' · {match["stars"]}星 · Cost {match["cost"]} · 必杀 {match["special"]}'
                          f' · 满级 HP {match["maxHp"]} / 攻击 {match["maxAttack"]} / 回复 {match["maxRecovery"]}')
            html.append(f'<h3>{escape(label)}</h3>')
            portrait = folder / f'model-{match["model"]}.png'
            if portrait.is_file():
                html.append(f'<img src="{portrait.name}" alt="模型预览">')
        for item in row["photos"]:
            name = escape(item["file"])
            html.append(f'<a href="{name}"><img loading="lazy" src="{name}" alt="查看原图"></a>')
        html.append("</article>")
    (folder / "index.html").write_text("\n".join(html), encoding="utf-8")
    (folder / "index.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="*", help="official post URL or UTF-8 file of links")
    parser.add_argument("--models", action="store_true", help="include installed game portraits")
    parser.add_argument("--search", help="optional paid full-archive search with X_BEARER_TOKEN")
    parser.add_argument("--pages", type=int, default=1)
    parser.add_argument("--output", type=Path, default=ROOT / "runtime/x-research")
    args = parser.parse_args()
    urls = {}
    if args.search:
        token = os.environ.get("X_BEARER_TOKEN")
        if not token or args.pages < 1:
            parser.error("--search requires X_BEARER_TOKEN and positive --pages")
        urls.update(links("\n".join(archive(args.search, token, args.pages))))
    elif not args.sources:
        args.sources = [str(ROOT / "docs/character_posts.txt")]
    for source in args.sources:
        text = source if source.startswith("https://") else Path(source).read_text(encoding="utf-8")
        urls.update(links(text))
    if not urls:
        parser.error("no official post links")
    args.output.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = [row for row in pool.map(lambda u: collect(u, args.output), urls.values()) if row]
    if args.models:
        preview_models(args.output)
    cached = sorted(args.output.glob("[0-9]*.json"), reverse=True)
    report(args.output, [json.loads(p.read_text(encoding="utf-8")) for p in cached if p.stem.isdigit()])
    print(f"{len(rows)}/{len(urls)} posts, {sum(len(r['photos']) for r in rows)} photos", args.output)
    return int(len(rows) != len(urls))


if __name__ == "__main__":
    raise SystemExit(main())
