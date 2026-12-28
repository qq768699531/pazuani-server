"""共享 HTTP 服务的新闻页面。"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
import re
from pathlib import Path
from urllib.parse import urlsplit


NEWS_PATH = "/news"
HTML_ROOT = "/~app03/HTML/"
SUGOROKU_REWARD_PATH = HTML_ROOT + "sugoroku/reward.php"
_CLOSED = frozenset("""
rare_gacha_table_v49100 rare_10_gacha_table_v49100 boss_gacha_table
stepup_gacha_table_v45000 stepup_gacha_index_v42000 select_stepup_gacha_page
absolute_gacha_table_v49100 wonder_gacha_index_v49100 rare_sengoku_gacha_table_v49100
rare_sengoku_10_gacha_table_v49100 sengoku_special_prize_information box_gacha_index
gold_gacha_index_v53000 silver_gacha_index_v53000 black_gacha_index_v53000
sengoku_lucky_bag_contents
""".split())


@dataclass(frozen=True)
class Response:
    status: int
    headers: tuple[tuple[str, str], ...]
    body: bytes


_PAGE = Path(__file__).with_name("index.html").read_bytes()
_NEWS_RESPONSE = Response(
    status=200,
    headers=(
        ("Content-Type", "text/html; charset=utf-8"),
        ("Content-Length", str(len(_PAGE))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
        (
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'",
        ),
    ),
    body=_PAGE,
)


def _html(body: bytes) -> Response:
    headers = tuple((k, str(len(body)) if k == "Content-Length" else v) for k, v in _NEWS_RESPONSE.headers)
    return Response(200, headers, body)


def event_page(title: str, content: str) -> Response:
    # 6.3.0 MyPageSugorokuTop.CButtonHelp / CButtonReward. Project guide, not original copy.
    return _html(f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
* {{ box-sizing:border-box }}
body {{ margin:0; padding:10px; color:#47200e; background:#480e0b; font:16px/1.55 sans-serif }}
main {{ margin:auto; max-width:38rem; background:#fff7dd; border:2px solid #d4a245; border-radius:12px; overflow:hidden }}
header {{ text-align:center; background:#891e12; color:#ffe3a1; padding:10px 4px; font-size:13px }}
h1 {{ font-size:22px; line-height:1.35; margin:2px 0; color:#fff8e0 }}
section {{ padding:12px 14px }}
h2 {{ font-size:17px; color:#902110; margin:0 0 4px }}
p,dl,dd {{ margin:0 }}
dl {{ border-top:1px solid #dcb776 }}
dl div {{ padding:8px 12px; display:flex; align-items:baseline }}
dl div:nth-child(odd) {{ background:#ffedc1 }}
dt {{ min-width:5em; margin-right:8px; color:#8c220d; font-weight:bold }}
dd {{ overflow-wrap:anywhere }}
</style></head><body><main><header>現行サーバーのご案内<h1>{title}</h1></header>
{content}</main></body></html>""".encode())


def _sugoroku_help() -> Response:
    from game import event_boards as board

    effects = {board.BP_ONE: "闘志を1回復", board.BP_FULL: "闘志を全回復",
               board.AGAIN: "無料でもう一度振る", board.PRESENT: f"フレンドに{board.GIFT}両を贈る"}
    effects.update({pos: f"{amount}両を獲得" for pos, amount in board.COINS.items()})
    cells = "".join(f"<div><dt>{pos}マス目</dt><dd>{effect}</dd></div>" for pos, effect in sorted(effects.items()))
    return event_page("すごろくの遊び方", f"""
<section><h2>自分のコマをタップ</h2>
<p>武将の顔をタップし、助っ人を選んで出陣します。合戦には闘志を使います。</p></section>
<section><h2>勝利してサイコロを振ろう</h2>
<p>出た目（1～{board.DIE_SIDES}）の数だけ進みます。スタートを含む{board.SIZE}マスで1周です。</p></section>
<dl><div><dt>スタート</dt><dd>通過すると周回報酬が届く</dd></div>{cells}</dl>
<section><h2>フレンドと同じマスに止まると</h2>
<p>マスの効果に加えて、{board.FRIEND_STEP["num"]}両を獲得できます。</p></section>""")


def sugoroku_rewards(db) -> Response:
    from database import gift_store
    from database.core import connect, snapshot_reader
    from game import event_boards as board

    with connect(db) as conn:
        items = gift_store.items(snapshot_reader(conn))
    rows = []
    for lap, key in sorted(board.KEY_LAPS.items()):
        item = items.get(key)
        if not item or item[0] != key or not item[1].strip():
            raise LookupError("missing lap key definition")
        rows.append(f"<div><dt>{lap}周目</dt><dd>{escape(item[1])}×1</dd></div>")
    return event_page("すごろくの周回報酬", f"""
<section><h2>スタートを通過するたびに</h2>
<p>周回報酬がメールで届きます。下の表にある周は鍵を、それ以外の周は{board.LAP_MONEY}両を獲得できます。</p></section>
<dl>{"".join(rows)}</dl>
<section><h2>受け取り方</h2><p>本陣に戻り、メールを開いて報酬を受け取ってください。</p></section>""")


def route(method: str, target: str) -> Response | None:
    """返回新闻路由的页面响应。"""
    if method != "GET" or not target.startswith("/") or target.startswith("//"):
        return None
    path = urlsplit(target).path
    if path in (NEWS_PATH, HTML_ROOT + "topics.php"):
        return _NEWS_RESPONSE
    if not path.startswith(HTML_ROOT) or not path.endswith(".php"):
        return None
    name = path[len(HTML_ROOT):-4]
    if name == "sugoroku/help":
        return _sugoroku_help()
    # Android 6.3.0 tutorial_msg.txt 83, 88–89.
    if name == "help":
        title = "遊び方"
        text = ("戦場に行くには、士気を消費して戦場へ向かいます。士気は時間で回復していきますが、"
                "アイテムを使うことで一気に回復することも可能です！"
                "助っ人選択画面では、ほかのプレイヤーの武将を一体だけ戦場に連れて行くことができます。")
    elif name == "capture":
        title = "総大将獲得ガチャ"
        text = "総大将獲得ガチャを回すと一定確率で総大将を獲得することができるぞ！"
    elif name in ("friend_gacha_index_v57000", "campaign_gacha"):
        title = "無料ガチャ"
        text = "図鑑に表示されるモデル設定済みの武将が対象です。各武将の出現確率は同じです。重複して獲得できます。"
    elif name == "gacha_end_web_view":
        title, text = "ガチャ", "この画面を閉じてゲームに戻ってください。"
    elif name in _CLOSED or re.fullmatch(r"mission/reward_chara_[0-9]+", name):
        title, text = "開催情報", "現在、このイベントは開催されていません。"
    else:
        return None
    # Only fixed local strings are rendered. Never echo query parameters.
    body = (_PAGE.decode().split("<h1>", 1)[0].replace("お知らせ", title)
            + f"<h1>{title}</h1><p>{text}</p></main></body></html>").encode()
    return _html(body)
