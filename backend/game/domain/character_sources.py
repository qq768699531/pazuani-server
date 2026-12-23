"""Reviewed character references. A portrait association never assigns a book number."""
from dataclasses import dataclass

FORUM = "https://forum.gamer.com.tw/C.php?bsn=23829&snA="
FAMITSU = "https://app.famitsu.com/"
DESIGN = "https://x.com/racjin_pazani/status/"
FIELDS = ("stars", "attribute", "cost", "maxLevel", "hp", "attack", "recovery",
          "maxHp", "maxAttack", "maxRecovery", "special", "skills", "noAbility")


def _add_panel_fields(panel, urls, row, links, card):
    links.append(urls[str(panel["poster"])])
    if "detailImage" in panel:
        links.append(panel["detailImage"])
    for field in FIELDS:
        # Poster star count 0 means unknown. Zero can be real for other fields.
        if field == "stars" and panel.get(field) == 0:
            continue
        if panel.get(field) is not None and field not in (card or {}).get("disputed", []):
            row[field] = panel[field]


@dataclass(frozen=True, slots=True)
class CharacterSources:
    """Keep numbered reports, artwork associations and independent skill sources distinct."""

    fc2: list
    fc2_slots: list
    growth_estimates: dict
    artwork: dict
    atlas: dict
    guides: dict
    icons: dict
    panels: dict
    portrait_matches: dict
    post_matches: dict
    poster_pages: dict
    poster_skills: dict
    poster_urls: dict
    posters: dict
    post_urls: list
    screen_matches: dict
    screens: dict
    supplement: dict
    unlisted: list
    variants: dict
    skill_types: dict
    famitsu: dict
    kemodrive: dict
    notes: list
    quest: dict

    def evidence(self):
        """Yield source, explicit or linked number, tentative artwork, fields, citations."""
        for model, row in self.famitsu.items():
            # Keys are historic project associations. Never extract No. from a filename or model.
            number = int(row["number"]) if row.get("number") else None
            links = [FAMITSU + row[key] + "/" for key in ("source", "artSource") if key in row]
            if row.get("growthSource"):
                links.append(row["growthSource"])
            if row.get("evolution"):
                links.append("https://apk.tw/thread-298789-1-1.html")
            if row.get("tactics"):
                links.append(FAMITSU + "20130214_128894/")
            if row.get("formation"):
                links.append(FAMITSU + "20130219_131331/")
            links.extend(f"https://apk.tw/thread-123515-{page}-1.html" for page in row.get("playerPages", []))
            yield "报道编号" if number else "报道未编号", number, int(model), row, links
        for row in self.fc2:
            links = ["https://puzani.wiki.fc2.com/wiki/" + page for page in row["pages"]]
            if row.get("growthSource"):
                links.append(row["growthSource"])
            yield "FC2 旧号" if row.get("superseded") else "FC2 图鉴", row["number"], row.get("model"), row, links
        for model, row in self.kemodrive.items():
            number = row.get("number")
            yield ("图鉴截图" if number else "进化宣传图", number, int(model), row,
                   ["https://kemodrive.com/pazani-introduction"])
        matches = self.screen_matches
        for key, row in self.screens.items():
            links = [row.get("url") or FORUM + str(row["post"]), row["image"]]
            for item in row.get("additional", []):
                links.extend((item["url"], item["image"]))
            if "maxImage" in row:
                links.extend((FORUM + str(row["maxPost"]), row["maxImage"]))
            if "currentNumber" in row:
                yield "历史截图", row["currentNumber"], None, dict(row, originalNumber=int(key)), links
            else:
                yield "详情截图", int(key), matches.get(key, {}).get("model"), row, links
        for key, row in self.icons.items():
            links = [FORUM + str(row["post"]), row["image"]]
            if row.get("detailImage"):
                links.append(row["detailImage"])
            for item in row.get("additional", []):
                links.extend((item["url"], item["image"]))
            yield "图鉴头像", int(key), row["model"], row, links
        for row in self.unlisted:
            yield "同名笔记", None, None, row, [row.get("url") or FORUM + str(row["post"]), row["image"]]

        extra, posters, panels = self.supplement, self.posters, self.panels
        for key, row in self.quest.items():
            yield "探索表", int(key), row.get("model"), row, [FORUM + "221"]
        for key, row in self.guides.items():
            yield "攻略表", int(key), None, row, [FORUM + str(i) for i in row["sources"]]
        for key, row in self.post_matches.items():
            yield "活动配对", int(key), row["model"], row, [row["source"]]
        for group in ("quests", "guides"):
            for key, model in extra[group].items():
                yield "补录配对", int(key), model, {}, [f"character_sources.json#/supplement/{group}/{key}"]
        for model, row in self.atlas.items():
            yield "设计组", row.get("collectionNo"), int(model), row, [DESIGN + row["post"]]
        for post, group in self.artwork.items():
            for name, model in group.items():
                yield "立绘候选", None, model, {"name": name}, [DESIGN + post]
        for model, row in extra["images"].items():
            yield "活动原图与截图", None, int(model), row, [row["source"]]
        for model, row in extra["models"].items():
            if model not in panels:
                yield "补录", None, int(model), row, [DESIGN + row["post"]]
        urls = self.poster_urls
        # Panel revisions supersede earlier multi-stage imports. Retain non-panel guide links.
        for model, row in {**posters, **panels}.items():
            links = [urls[str(row[k])] for k in ("poster", "skillPoster") if k in row]
            if "post" in row:
                links.append(DESIGN + row["post"])
            if "officialPost" in row:
                links.append("https://x.com/RacjinTweet/status/" + row["officialPost"])
            if "detailImage" in row:
                links.append(row["detailImage"])
            number = row.get("number") or row.get("guideNo") or row.get("questNo")
            yield "海报" if model in panels else "攻略配对", number, int(model), row, links or ["character_sources.json#/posters"]
            if "alternatePoster" in row:
                yield "海报异版", None, int(model), {"name": row["name"], "stars": row["alternateStars"]}, [
                    urls[str(row["alternatePoster"])]]
        for model, row in self.variants.items():
            name = row["name"]
            paired = name[:-1] if name.endswith(("＋", "+")) else name + "＋"
            yield "闪光配对", None, int(model), {"name": paired, "pair": row}, ["character_sources.json#/variants/" + model]
        for row in self.notes:
            yield "同名笔记", None, None, row, ["https://note.com/4ramak1/n/nafc99a29647f"]
        for model, row, links in self.portrait_evidence():
            yield "立绘暂称" if row.get("provisional") else "立绘补录", None, model, row, links

    def portrait_evidence(self):
        """Never propagate a reference's number, model, evolution or inventory identity."""
        wiki = {row["model"]: row for row in self.fc2
                if "model" in row and not row.get("ambiguous")}
        panels = self.panels
        urls = self.poster_urls
        for model, match in self.portrait_matches.items():
            links = [match["url"]] if "url" in match else []
            row = dict(match)
            # Only a reviewed same-form association (normal or mirrored) supplies parameters.
            if "mirrored" in match:
                source = match["source"]
                card = wiki.get(source)
                panel = panels.get(str(source))
                if (type(match["mirrored"]) is not bool or source == int(model) or not (card or panel)
                        or (card or panel)["name"] != match["name"] or match.get("provisional")):
                    raise ValueError(f"invalid portrait association for model {model}")
                if card:
                    links.extend("https://puzani.wiki.fc2.com/wiki/" + page for page in card["pages"])
                if panel and panel["name"] == match["name"]:
                    _add_panel_fields(panel, urls, row, links, card)
                if card:
                    row.update({field: card[field] for field in FIELDS if field in card})
                if "skills" in row:
                    row["skills"] = [label.replace(" LV", "LV") for label in row["skills"]]
            yield int(model), row, links or [f"character_sources.json#/portrait_matches/{model}"]
