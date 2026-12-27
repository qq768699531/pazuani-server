"""共享 HTTP 服务的新闻页面。"""

from __future__ import annotations

from dataclasses import dataclass
import re
from pathlib import Path
from urllib.parse import urlsplit


NEWS_PATH = "/news"
HTML_ROOT = "/~app03/HTML/"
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
    headers = tuple((k, str(len(body)) if k == "Content-Length" else v) for k, v in _NEWS_RESPONSE.headers)
    return Response(200, headers, body)
