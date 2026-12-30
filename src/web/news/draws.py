"""6.3.0 MyPageGachaTop, GetInfoURL and MyPageShopLuckyBag public WebViews."""

from game import draw_panels, shop_catalog
from web.news import HTML_ROOT, event_page
from web.news.activities import section, table


# Never trust the WebView's query string for identity, balances or availability.
PAGES = {HTML_ROOT + name + ".php": kind for name, kind in {
    "friend_gacha_index_v57000": "friend",
    "campaign_gacha": "campaign",
    "rare_gacha_table_v49100": "rare",
    "rare_10_gacha_table_v49100": "rare_10",
    "boss_gacha_table": "boss",
    "stepup_gacha_table_v45000": "steps",
    "stepup_gacha_index_v42000": "steps",
    "select_stepup_gacha_page": "steps",
    "absolute_gacha_table_v49100": "absolute",
    "wonder_gacha_index_v49100": "wonder",
    "rare_sengoku_gacha_table_v49100": "sengoku",
    "rare_sengoku_10_gacha_table_v49100": "sengoku10",
    "sengoku_special_prize_information": "special_prize",
    "box_gacha_index": "shared",
    "gold_gacha_index_v53000": "gold",
    "silver_gacha_index_v53000": "silver",
    "black_gacha_index_v53000": "black",
    "sengoku_lucky_bag_contents": "bag",
}.items()}


def _rates(catalog, pool, weights):
    total = sum(weights[key] for key in pool)
    return table([(f"{weights[key] / total:.4%}", f"★{catalog[key]['star_level']} {catalog[key]['name']}")
                  for key in pool])


def _rules(offer):
    kind, cost = offer.kind, offer.cost
    if cost:
        currency = offer.material or "友情点"
        daily = f"単発は1日{cost.daily_free}回まで無料です。" if cost.daily_free else ""
        return f"1回につき{currency}×{cost.amount}を使います。{daily}"
    return {
        "rare_10": "10回＋1回。最初の10回で★5が出なかった場合のみ、11回目は★5確定枠になります。",
        "sengoku": "1回で武将を3体獲得できます。",
        "sengoku10": "10回＋1回。11回とも同じ提供割合です。",
        "boss": "対象の総大将との合戦後に挑戦できます。",
        "box": "新しい箱の候補です。箱の中の武将は重複しません。",
    }.get(kind, "1回で武将を1体獲得できます。")


def _panel(catalog, offer):
    content = section(offer.title, _rules(offer))
    if offer.kind == "box":
        return content + _rates(catalog, offer.pool, offer.weights)
    if offer.bonuses:
        content += section("おまけ", "3回目は最高レアの武将が確定します。その後は1回目に戻ります。")
        content += table([(f"{step}回目", f"{item}×1")
                          for step, item in enumerate(offer.bonuses, 1)])
    content += section("通常枠", "1回ごとの提供割合です。同じ武将が複数回出ることがあります。")
    content += _rates(catalog, offer.pool, offer.weights)
    if offer.guaranteed:
        content += section("確定枠", "確定条件を満たしたときの提供割合です。")
        content += _rates(catalog, offer.guaranteed, offer.weights)
    return content


def render(path, db, catalog):
    name = PAGES[path]
    if name == "special_prize":
        return event_page("戦国ガチャ", section("特賞", "現在、別枠の特賞はありません。"))
    if name == "bag":
        items = shop_catalog.weekly_items(db)
        return event_page("本サーバー無料週福袋",
                          section("週に1回、無料で受け取れます", "毎週木曜日の午前9時（日本時間）に更新します。")
                          + table([(f"その{num}", f"{item[1]}×{amount}")
                                   for num, (item, amount) in enumerate(items, 1)]))
    content = "".join(_panel(catalog, offer) for offer in draw_panels.public_offers(db, catalog, name))
    return event_page("ガチャ提供割合", content or section("開催情報", "現在、このガチャは開催されていません。"))
