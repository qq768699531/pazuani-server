"""Android 6.3.0 WebView paths. Public guides read definitions only, never player saves."""
from html import escape

from game import battles, challenge_battles as challenge, event_views, quest_maps, raid_season, raids, restaurant, server_clock
from web.news import HTML_ROOT, SUGOROKU_REWARD_PATH, event_page, sugoroku_rewards


def section(title, detail):
    return f"<section><h2>{escape(title)}</h2><p>{escape(detail)}</p></section>"


def table(rows):
    return "<dl>" + "".join(
        f"<div><dt>{escape(label)}</dt><dd>{escape(value)}</dd></div>" for label, value in rows
    ) + "</dl>"


def army(name, db):
    if name == "army/story":
        return event_page("覚醒合戦の物語", section("物語は未公開です", "現在の覚醒合戦では、物語の配信はありません。"))
    special = name.endswith("_special")
    title = ("特別覚醒合戦" if special else "覚醒合戦") + ("の報酬" if "/reward" in name else "の遊び方")
    content = section("対象武将を覚醒させよう", "イベント画面で対象武将を確認し、合成で覚醒値を上げましょう。"
                      "手持ちと預けている対象武将の覚醒値を合計します。合戦の勝利数は含みません。")
    content += section("合計覚醒値の報酬", f"前回受け取った分を超えると、増えた覚醒値1につき{event_views.BONUS}両を獲得できます。")
    if special:
        content += section("次の対象へ", f"対象は全部で{len(event_views.AWAKE['special'])}人です。"
                           "報酬を受け取ると、次の対象武将がいる場合は対象が切り替わります。")
    return event_page(title, content)


def raid(name, db):
    notice = "" if raid_season.discovery(server_clock.unix_seconds()) else section(
        "現在、妖魔は召喚出来ません。", "すでに発見した妖魔は逃走まで討伐でき、討伐点も加算されます。")
    # MyPageRaidTop.button_tokuten opens absolute_reward (ranking perks).
    if name == "ranking/absolute_reward":
        return event_page("妖魔討伐の順位報酬", notice + section("順位報酬はありません", "現行の報酬は順位ではなく、獲得した討伐点に応じて決まります。"))
    if name == "ranking/ranking":
        return event_page("妖魔討伐ランキング", notice + section("自分の順位を確認するには",
                          "妖魔討伐のトップ画面で討伐点と順位を確認できます。参加者の一覧は公開していません。"))
    if name == "ranking/relative_reward":
        return event_page("討伐点の達成報酬", notice + section("討伐点を集めよう",
                          f"討伐点{raids.POINT_INTERVAL}点ごとに{raids.POINT_MONEY}両を獲得できます。"
                          "討伐点と同じ数の幻玉も獲得できます。"))
    return event_page("妖魔討伐の遊び方", notice + section("仲間と妖魔に挑もう", "妖魔を発見したらフレンドに救援を頼めます。"
                      "合戦ごとに与えたダメージが記録されます。") +
                      section("討伐成功時", "体力がなくなると、ダメージを与えた参加者に討伐点と幻玉が一度だけ入ります。"
                              f"発見者の加算はLv1で{raids.FINDER_POINTS}点、Lv200で1100点です。逃走した場合は討伐点が入りません。"
                              f"参加者には友情ポイント50pt、撃破した人にはメッセージで{raids.KILL_MONEY}両を贈ります。") +
                      table((f"闘志{cost}", f"攻撃力 {rate:g}倍") for cost, rate in raids.RATES.items()))


def tough(name, db):
    if name == "toughEnemy/help":
        return event_page("強敵戦の遊び方", section("難易度と闘志を選ぼう",
                          "倒しきれなくても、同じ難易度で残りの体力から再挑戦できます。消費する闘志で攻撃倍率が変わります。")
                          + table((f"闘志{cost}", f"攻撃力 {rate:g}倍") for cost, rate in battles.RATES.items()))
    return event_page("強敵戦の報酬", section("撃破で強敵幻玉を獲得", "撃破後はその難易度の体力が全回復します。")
                      + table((label, f"体力 {hp:,} ／ 強敵幻玉 {medals:,}個")
                              for label, hp, medals in challenge.TOUGH.values()))


def survival(name, db):
    if name == "survival/help":
        return event_page("生き残り戦の遊び方", section("連戦に挑もう",
                          f"出陣に士気{challenge.SURVIVAL_COST}を使います。全{len(challenge.SURVIVAL)}ステージです。"
                          "途中で撤退しても、クリアしたステージの両は受け取れます。"))
    rewards = challenge.public_survival_rewards(db)
    rows = []
    for reward in rewards:
        label = reward["em_name"]
        if not label.strip():
            raise LookupError("missing survival reward name")
        if reward["em_id"] != 9:
            label += f"×{reward['em_num']}"
        rows.append((f"第{reward['em_stage_num']}戦", label))
    return event_page("生き残り戦の報酬", section("クリア報酬", "両は全戦クリアか撤退時にまとめて受け取ります。"
                      "中断したまま期限が切れた場合や、最初からやり直す場合も、クリア済みの分が支払われます。") + table(rows))


def quest(name, db):
    if name == "quest/help":
        return event_page("探索の遊び方", section("地図を進もう", "掲示板で目的地を確認しましょう。鍵を拾い、守衛を倒し、"
                          "扉を開けて両を拾うと、次の地図がある場合は再入場で進めます。扉を開けずに引き返しても１歩消費します。")
                          + section("宝箱と仲間", "宝箱の中身は宝物一覧から受け取れます。仲間のマスでは戦闘ごとに一度、贈り物をもらえます。"))
    return event_page("探索の報酬", section("探索点を集めよう", "累計探索点の達成報酬はメールで届きます。")
                      + table((f"{points}点", label) for points, label in quest_maps.point_reward(db)))


def meal(name, db):
    return event_page("飯屋の利用方法", section("満腹度を上げよう",
                      f"お団子は{restaurant.ODANGO_PRICE:,}両です。食べ物のアイテムも使えます。")
                      + section("満腹のごほうび", f"満腹になると1日1回、あに玉を1個受け取れます。"
                                f"受け取ると満腹度が{restaurant.FULL_REWARD_COST:.0%}分下がります。"))


PAGES = {
    HTML_ROOT + group + "/" + leaf + ".php": handler
    for group, handler, leaves in (
        ("army", army, "help help_special reward reward_special story"),
        ("ranking", raid, "absolute_reward help ranking relative_reward"),
        ("toughEnemy", tough, "help reward"),
        ("survival", survival, "help reward"),
        ("quest", quest, "help reward"),
        ("restaurant", meal, "help"),
    )
    for leaf in leaves.split()
}
PAGES[SUGOROKU_REWARD_PATH] = lambda name, db: sugoroku_rewards(db)


def render(path, db):
    return PAGES[path](path[len(HTML_ROOT):-4], db)
