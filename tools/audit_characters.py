"""Read-only audit of collection numbers, source coverage and definition values."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

from character_collection import is_costume
from tools import portrait_matches
from tools.character_cache import AuditCache

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "backend/database/definition_bootstrap_v8.sqlite"
FORUM = "https://forum.gamer.com.tw/C.php?bsn=23829&snA="
FAMITSU = "https://app.famitsu.com/"
DESIGN = "https://x.com/racjin_pazani/status/"
STATS = {"cost": "cost", "maxLevel": "em_maxlv", "hp": "em_hpmini", "attack": "em_atmini",
         "recovery": "em_remini", "maxHp": "em_hpmax", "maxAttack": "em_atmax", "maxRecovery": "em_remax"}
GROUPS = {"初值": ("hp", "attack", "recovery"), "满级": ("maxHp", "maxAttack", "maxRecovery")}
NUMBERED = {"FC2 图鉴", "报道编号", "图鉴截图", "详情截图", "图鉴头像", "探索表", "攻略表"}


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"资料键重复 {key}")
        result[key] = value
    return result


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def normalized(text):
    return "".join(unicodedata.normalize("NFKC", text).split())


def evidence(root):
    """Yield source, explicit or linked number, tentative artwork, fields, citations."""
    front = root / "frontend/src/characters"

    def doc(name):
        return read(root / f"docs/character_{name}.json")

    for model, row in read(front / "famitsu.json").items():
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
    for row in read(root / "backend/account/fc2.json"):
        links = ["https://puzani.wiki.fc2.com/wiki/" + page for page in row["pages"]]
        if row.get("growthSource"):
            links.append(row["growthSource"])
        yield "FC2 旧号" if row.get("superseded") else "FC2 图鉴", row["number"], row.get("model"), row, links
    for model, row in read(front / "kemodrive.json").items():
        number = row.get("number")
        yield ("图鉴截图" if number else "进化宣传图", number, int(model), row,
               ["https://kemodrive.com/pazani-introduction"])
    matches = doc("screen_matches")
    for key, row in doc("screens").items():
        links = [row.get("url") or FORUM + str(row["post"]), row["image"]]
        for item in row.get("additional", []):
            links.extend((item["url"], item["image"]))
        if "maxImage" in row:
            links.extend((FORUM + str(row["maxPost"]), row["maxImage"]))
        if "currentNumber" in row:
            yield "历史截图", row["currentNumber"], None, dict(row, originalNumber=int(key)), links
        else:
            yield "详情截图", int(key), matches.get(key, {}).get("model"), row, links
    for key, row in doc("icons").items():
        links = [FORUM + str(row["post"]), row["image"]]
        if row.get("detailImage"):
            links.append(row["detailImage"])
        for item in row.get("additional", []):
            links.extend((item["url"], item["image"]))
        yield "图鉴头像", int(key), row["model"], row, links
    for row in doc("unlisted"):
        yield "同名笔记", None, None, row, [row.get("url") or FORUM + str(row["post"]), row["image"]]

    extra, posters, panels = doc("supplement"), doc("posters"), doc("panels")
    for key, row in read(front / "quest.json").items():
        yield "探索表", int(key), row.get("model"), row, [FORUM + "221"]
    for key, row in doc("guides").items():
        yield "攻略表", int(key), None, row, [FORUM + str(i) for i in row["sources"]]
    for key, row in doc("post_matches").items():
        yield "活动配对", int(key), row["model"], row, [row["source"]]
    for group in ("quests", "guides"):
        for key, model in extra[group].items():
            yield "补录配对", int(key), model, {}, [f"character_supplement.json#{group}/{key}"]
    for model, row in doc("atlas").items():
        yield "设计组", row.get("collectionNo"), int(model), row, [DESIGN + row["post"]]
    for post, group in doc("artwork").items():
        for name, model in group.items():
            yield "立绘候选", None, model, {"name": name}, [DESIGN + post]
    for model, row in extra["models"].items():
        if model not in panels:
            yield "补录", None, int(model), row, [DESIGN + row["post"]]
    urls = doc("poster_urls")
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
        yield "海报" if model in panels else "攻略配对", number, int(model), row, links or ["character_posters.json"]
        if "alternatePoster" in row:
            yield "海报异版", None, int(model), {"name": row["name"], "stars": row["alternateStars"]}, [
                urls[str(row["alternatePoster"])]]
    for model, row in doc("variants").items():
        name = row["name"]
        paired = name[:-1] if name.endswith(("＋", "+")) else name + "＋"
        yield "闪光配对", None, int(model), {"name": paired, "pair": row}, ["character_variants.json#" + model]
    for row in read(front / "notes.json"):
        yield "同名笔记", None, None, row, ["https://note.com/4ramak1/n/nafc99a29647f"]
    for model, row, links in portrait_matches.evidence(root):
        yield "立绘暂称" if row.get("provisional") else "立绘补录", None, model, row, links


def reported(row):
    """Only compare fields documented for this form. Missing unlock and explicit +0 differ."""
    values = {k: row[k] for k in (*STATS, "name", "special", "geo") if row.get(k) is not None}
    if "firstUnlock" in row:
        values["unlock_1"] = row["firstUnlock"]
    if row.get("stars"):
        values["stars"] = row["stars"]
    if row.get("attribute"):
        values["attribute"] = row["attribute"].replace("火", "炎")
    if isinstance(row.get("skill"), dict):
        for i, skill in enumerate([row["skill"], *row.get("awake", [])]):
            if skill:
                label = skill["name"]
                if skill.get("level") is not None:
                    label += f"LV{skill['level']}"
                values[f"skill_{i+1}"] = normalized(label)
                if i and "unlock" in skill:
                    values[f"unlock_{i}"] = skill["unlock"]
    for i, label in enumerate(row.get("skills", [])):
        if label:
            label, unlock = re.fullmatch(r"(.*?)(?:\s*\[\+(\d+)\])?", label).groups()
            values[f"skill_{i+1}"] = normalized(label)
            if i and unlock is not None:
                values[f"unlock_{i}"] = int(unlock)
    return values


def catalog(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        skills = dict(db.execute("SELECT id,name FROM skills"))
        stars = dict(db.execute("SELECT star_id,star_level FROM stars"))
        # Match the server's v8 read-time test compatibility mapping.
        stars.update({0: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7})
        query = """SELECT c.id,c.name,c.model_id,c.collection_no,c.star_id,
                   p.id AS parameter_id,p.model_id AS portrait,p.star_id AS tier,p.*,
                   s.name AS special,coalesce(o.geo,e.em_geo) AS geo, o.id AS override_id
                   FROM characters c LEFT JOIN character_parameters p USING(id)
                   LEFT JOIN specials s ON s.id=p.special_id LEFT JOIN special_effects e ON e.id=s.effect_id
                   LEFT JOIN character_special_overrides o ON o.id=c.id
                   ORDER BY c.collection_no,c.id"""
        for r in db.execute(query):
            number, model = r["collection_no"], r["model_id"]
            state = "换装" if is_costume(r["id"], {"model_id": model}) else "公开"
            item = dict(id=r["id"], number=number, model=model, state=state, name=r["name"],
                        stars=stars.get(r["star_id"]), special=r["special"], geo=r["geo"], defects=[])
            if r["parameter_id"] is None:
                item["defects"].append("缺参数行")
                yield item
                continue
            for left, right in (("id", "em_id"), ("name", "em_name"), ("model_id", "portrait"),
                                ("star_id", "tier"), ("collection_no", "book_no")):
                if r[left] != r[right]:
                    item["defects"].append(f"{left}≠{right}")
            attr = r["em_attribute"]
            # Test compatibility: poster cards explicitly marked なし use the empty shape.
            valid_shape = bool(r["geo"]) or (r["geo"] == 0 and r["special"] == "なし")
            if attr not in range(5) or item["stars"] not in range(1, 8) or not valid_shape or number <= 0:
                item["defects"].append("无效属性、星级、必杀或编号")
            item["attribute"] = "炎氷嵐聖魔"[attr] if attr in range(5) else None
            if r["override_id"] is not None:
                item["special"] = f'自定义图形 {r["geo"]}'
            item.update({k: r[col] for k, col in STATS.items()})
            for i in range(1, 5):
                key = f"skill_{i}"
                if r[key] not in skills:
                    item["defects"].append(f"{key} 引用缺失")
                item[key] = normalized(skills.get(r[key], ""))
            for lo, hi in zip(GROUPS["初值"], GROUPS["满级"]):
                if item[hi] < item[lo]:
                    item["defects"].append(f"{hi}<{lo}")
            yield item


def placeholder(item):
    return not item["name"].strip() or bool(re.fullmatch(r"Character \d+", item["name"]))


def audit(items, sources, assets=None, cache=None):
    numbers, models, names = (defaultdict(list) for _ in range(3))
    for item in items:
        numbers[item["number"]].append(item)
        models[item["model"]].append(item)
        names[normalized(item["name"])].append(item)
    source_names = defaultdict(set)
    for kind, no, _, row, _ in sources:
        if kind in NUMBERED and row.get("name"):
            source_names[no].add(normalized(row["name"]))

    estimates = read(ROOT / "backend/account/growth_estimates.json")
    overview, checks = [], []
    refs, fields = defaultdict(set), defaultdict(set)
    for kind, no, model, row, links in sources:
        # A contradictory or missing book entry must never fall back to the portrait.
        if no is not None:
            matches = numbers.get(no, [])
        elif model is not None:
            matches = models.get(model, [])
        else:
            matches = names.get(normalized(row["name"]), [])
        actual = matches[0] if len(matches) == 1 else None
        same_name = [m["number"] for m in names.get(normalized(row.get("name", "")), [])]
        if cache is not None:
            reference = row.get("pair", {}).get("source")
            if kind in ("立绘补录", "立绘暂称"):
                reference = row.get("source")
            # A referenced model contributes evidence, never its collection number.
            token, saved = cache.lookup(kind, no, model, row, links, matches, same_name,
                                        sorted(source_names.get(no, ())), models.get(reference, []),
                                        cache.stamp(reference), cache.stamp(model),
                                        cache.stamp(actual["model"]) if actual else None)
            if saved is not None:
                cache.add(token, saved, normalized)
                if actual and actual["state"] == "公开":
                    refs[actual["id"]].add(kind)
                    fields[actual["id"]].update(saved["fields"])
                checks.append(saved["result"])
                continue
        covered = []
        issues = []
        if row.get("nameOptions") and (not actual or actual["name"] not in row["nameOptions"]):
            issues.append("待定名 " + " / ".join(row["nameOptions"]))
        if kind == "FC2 图鉴" and row.get("disputed"):
            issues.append("来源分歧 " + ",".join(row["disputed"]))
        if kind in NUMBERED and (len(source_names[no]) > 1 or row.get("ambiguous")):
            issues.append("同号异名")
        if not actual:
            issues.append("无对应项" if not matches else "对应多项")
        elif actual["state"] != "公开":
            issues.append(actual["state"])
        else:
            key = actual["id"]
            refs[key].add(kind)
            if model is not None and model != actual["model"]:
                issues.append("立绘关联不同")
            if "pair" in row:
                anchors = models.get(row["pair"]["source"], [])
                if len(anchors) != 1 or anchors[0]["name"] != row["pair"]["name"]:
                    issues.append("配对来源已变")
            if kind == "同名笔记":
                issues.append("形态待核")
            elif (row.get("name") and actual["name"] not in row.get("nameOptions", ())
                  and normalized(row["name"]) != normalized(actual["name"])):
                issues.append("名称占位" if placeholder(actual) else "名称不同")
            elif kind in ("详情截图", "图鉴头像") and not row.get("name"):
                issues.append("截图名称待核")
                if placeholder(actual):
                    issues.append("名称占位")
            elif row.get("name"):
                expected = reported(row)
                if model is None or model == actual["model"] or kind in NUMBERED:
                    fields[key].update(expected)
                    covered = list(expected)
                for field, value in expected.items():
                    if field.startswith("unlock_"):
                        continue
                    if field != "name" and actual.get(field) != value:
                        issues.append(f"{field}={actual.get(field)}→{value}")
        checks.append(dict(kind=kind, no=no, name=row.get("name", row.get("nameFragment", "")),
                           current=actual["number"] if actual else None, currentName=actual["name"] if actual else "",
                           currentModel=actual["model"] if actual else None, candidate=model,
                           sameName=" / ".join(map(str, same_name)),
                           issues=" | ".join(issues), sources=" ".join(links),
                           data=json.dumps(row, ensure_ascii=False, separators=(",", ":"))))
        if cache is not None:
            cache.add(token, dict(result=checks[-1], fields=covered, reference=reference,
                                  options=row.get("nameOptions", [])), normalized)

    for item in items:
        no, model, key = item["number"], item["model"], item["id"]
        if cache is not None:
            token, saved = cache.lookup(item, len(numbers[no]), len(models[model]), sorted(refs[key]),
                                        sorted(fields[key]), estimates.get(str(model)), cache.stamp(model),
                                        model in assets if assets is not None else None)
            if saved is not None:
                cache.add(token, saved, normalized)
                overview.append(saved["result"])
                continue
        problems = list(item["defects"])
        if len(numbers[no]) > 1:
            problems.append("图鉴号重复")
        if len(models[model]) > 1:
            problems.append("多条定义共用立绘")
        if assets is not None and model not in assets:
            problems.append("缺立绘文件")
        numbered = refs[key] & NUMBERED
        gaps = [k for k in ("name", "attribute", "stars", *STATS, "special", "skill_1") if k not in fields[key]]
        estimate = estimates.get(str(model), {})
        estimated = [k for k, v in estimate.get("values", {}).items() if item.get(k) == v]
        overview.append(dict(no=no, id=key, model=model, name=item["name"], state=item["state"],
                             estimated=" ".join(estimated),
                             placeholder=int(placeholder(item)), numbered=" / ".join(sorted(numbered)),
                             indirect=" / ".join(sorted(refs[key] - NUMBERED)),
                             gaps=" ".join(gaps), issues=" | ".join(problems),
                             **{k: item.get(k) for k in ("stars", "attribute", *STATS, "special", "geo",
                                                         "skill_1", "skill_2", "skill_3", "skill_4")}))
        if cache is not None:
            cache.add(token, dict(result=overview[-1]), normalized)
    return overview, checks


def write_csv(path, rows):
    def safe(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        if rows:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
            writer.writeheader()
            for row in rows:
                writer.writerow({k: safe(v) for k, v in row.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=ROOT / "runtime/definitions.sqlite")
    parser.add_argument("--output", type=Path, help="将全表及逐条差异导出为 UTF-8 CSV")
    parser.add_argument("--incremental", action="store_true", help="复用本机立绘配对与资料索引，核对变化项")
    lookup = parser.add_mutually_exclusive_group()
    lookup.add_argument("--number", type=int, help="查询图鉴号")
    lookup.add_argument("--model", type=int, help="查询模型与立绘参照")
    lookup.add_argument("--name", help="查询名称及候选名")
    args = parser.parse_args()
    query = next(((key, normalized(str(value))) for key in ("number", "model", "name")
                  if (value := getattr(args, key)) is not None), None)
    folder = args.database.parent / "resource/UI/img_character/texture_char"
    cache = None
    if args.incremental or query:
        cache = AuditCache(args.database.parent / "character-audit/index.json", folder)
        if cache.unchanged(args.database, reuse=not args.output):
            print(json.dumps(cache.report(query), ensure_ascii=False, indent=2))
            return
    items = list(catalog(args.database))
    sources = list(evidence(ROOT))
    assets = None
    if folder.is_dir():
        assets = {int(p.stem[3:]) for p in folder.glob("No_*.assetbundle") if p.stem[3:].isdigit()}
    overview, checks = audit(items, sources, assets, cache)
    summary = cache.report(query) if cache is not None else None
    if summary is not None and not args.output:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return
    numbers = [r for r in checks if r["kind"] in NUMBERED]
    public = [r for r in overview if r["state"] == "公开"]
    seed = {r["id"] for r in catalog(SEED)}
    ids = {r["id"] for r in items}
    print(json.dumps({
        **({"增量": summary} if summary is not None else {}),
        "定义": dict(Counter(r["state"] for r in overview)),
        "模板中缺少的 ID": sorted(ids - seed),
        "库中缺少的模板 ID": sorted(seed - ids),
        "资源数": len(assets) if assets is not None else None,
        "未关联立绘资源": sorted(assets - {r["model"] for r in items}) if assets is not None else None,
        "公开占位名称": sum(r["placeholder"] for r in public),
        "测试兼容成长估值": sum(bool(r["estimated"]) for r in overview),
        "定义异常行": sum(bool(r["issues"]) for r in overview),
        "公开且无编号资料": sum(not r["numbered"] for r in public),
        "资料条数": dict(Counter(r["kind"] for r in checks)),
        "有编号资料的图鉴号": len({r["no"] for r in numbers}),
        "同号异名": sorted({r["no"] for r in numbers if "同号异名" in r["issues"]}),
        "编号资料中有差异或待核的条数": sum(bool(r["issues"]) for r in numbers),
    }, ensure_ascii=False, indent=2))
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
        write_csv(args.output / "catalog.csv", overview)
        write_csv(args.output / "evidence.csv", checks)
        write_csv(args.output / "review.csv", sorted(
            (r for r in numbers if r["issues"]), key=lambda r: r["no"]))


if __name__ == "__main__":
    main()
