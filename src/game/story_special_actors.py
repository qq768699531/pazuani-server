"""Event-only views of existing portraits. [立绘证据](../../docs/STORY_ACTOR_ART.md)

IDs on the left are XML cast references. The right-hand side uses the
one-based portrait number, converted once by service.response. The two
versions of the same scene must remain separate even when both are visible.
"""


def _actor(key, name, model, rarity):
    return dict(id=key, name=name, model_id=model, star_id=rarity)


ACTORS = {
    32001: _actor(32001, "チビ村正", 4169, 3),
    32007: _actor(32007, "お祓い・後鳥羽尊成", 304714, 6),
    32009: _actor(32009, "落書き現場（楠木なし）", 4916, 0),
    32010: _actor(32010, "食い逃げ現場（楠木なし）", 4917, 0),
    32011: _actor(32011, "夫婦げんか現場（楠木なし）", 4918, 0),
    32012: _actor(32012, "落書き現場", 304707, 3),
    32013: _actor(32013, "食い逃げ現場", 304708, 4),
    32014: _actor(32014, "夫婦げんか現場", 304709, 5),
}
