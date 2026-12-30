"""Read-only audit of collection numbers, source coverage and definition values."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
from database import core
from database.mysql_definitions import seed_data
from tools.research_db import configured
import unicodedata

from tools.character_data import character_reference
from tools.character_data.character_sources import research_data
from game.character_collection import is_artwork_only
from tools.character_cache import AuditCache
from tools.research_paths import RESEARCH

ROOT = Path(__file__).resolve().parents[1]
STATS = {"cost": "cost", "maxLevel": "em_maxlv", "hp": "em_hpmini", "attack": "em_atmini",
         "recovery": "em_remini", "maxHp": "em_hpmax", "maxAttack": "em_atmax", "maxRecovery": "em_remax"}
GROUPS = {"初值": ("hp", "attack", "recovery"), "满级": ("maxHp", "maxAttack", "maxRecovery")}
NUMBERED = {"FC2 图鉴", "报道编号", "图鉴截图", "详情截图", "图鉴头像", "探索表", "攻略表"}


def normalized(text):
    return "".join(unicodedata.normalize("NFKC", text).split())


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
            if not skill:
                continue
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


def _check_catalog_fields(r, item, skills):
    attr = r["em_attribute"]
    # poster cards explicitly marked なし use the empty shape.
    valid_shape = bool(r["geo"]) or (r["geo"] == 0 and r["special"] == "なし")
    if attr not in range(5) or item["stars"] not in range(1, 8) or not valid_shape or item["number"] <= 0:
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


def catalog(path):
    with core.connect(path) as db:
        db.execute("START TRANSACTION READ ONLY")
        skills = dict(db.execute("SELECT id,name FROM skills"))
        stars = dict(db.execute("SELECT star_id,star_level FROM stars"))
        # Match the server's v8 read-time provisional mapping.
        stars.update({0: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7})
        roles = defaultdict(set)
        for awake, costume in db.execute("SELECT awake_model_id,costume_model_id FROM character_models"):
            if awake:
                roles[awake].add("觉醒")
            if costume:
                roles[costume].add("换装")
        query = """SELECT c.id,c.name,m.model_id,c.collection_no,c.star_id,
                   p.id AS parameter_id,p.*,k.skill_1,k.skill_2,k.skill_3,k.skill_4,
                   s.name AS special,coalesce(o.geo,e.em_geo) AS geo, o.id AS override_id
                   FROM characters c JOIN character_models m USING(id) LEFT JOIN character_parameters p USING(id)
                   LEFT JOIN character_skills k USING(id)
                   LEFT JOIN specials s ON s.id=k.special_id LEFT JOIN special_effects e ON e.id=s.effect_id
                   LEFT JOIN character_special_overrides o ON o.id=c.id
                   ORDER BY c.collection_no,c.id"""
        result = db.execute(query)
        fields = [field[0] for field in result.description]
        for row in result:
            # The character identity takes precedence over duplicate columns from the optional parameter row.
            r = dict(zip(reversed(fields), reversed(row)))
            number, model = r["collection_no"], r["model_id"]
            state = "公开"
            if is_artwork_only(r["id"], {"model_id": model}):
                state = "、".join(sorted(roles[model])) or "用途待核"
            item = dict(id=r["id"], number=number, model=model, state=state, name=r["name"],
                        stars=stars.get(r["star_id"]), special=r["special"], geo=r["geo"], defects=[])
            if r["parameter_id"] is None:
                item["defects"].append("缺参数行")
                yield item
                continue
            _check_catalog_fields(r, item, skills)
            yield item


def placeholder(item):
    return not item["name"].strip() or bool(re.fullmatch(r"Character \d+", item["name"]))


def _record_cached_fields(actual, refs, fields, kind, saved):
    if actual and actual["state"] == "公开":
        refs[actual["id"]].add(kind)
        fields[actual["id"]].update(saved["fields"])


def _compare_report(actual, model, kind, row, models, fields, issues, key):
    covered = []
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
    return covered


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

    estimates = research_data.growth_estimates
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
                _record_cached_fields(actual, refs, fields, kind, saved)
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
            covered = _compare_report(actual, model, kind, row, models, fields, issues, key)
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


# 增量复核先查变更及其同号、同名和镜像关联。缓存仅供定位，确认后写回资料源。
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=ROOT / "runtime")
    parser.add_argument("--cache", type=Path, default=RESEARCH / "character-audit/index.json",
                        help="增量索引文件路径")
    parser.add_argument("--output", type=Path, help="将全表及逐条差异导出为 UTF-8 CSV")
    parser.add_argument("--incremental", action="store_true", help="复用本机立绘配对与资料索引，核对变化项")
    lookup = parser.add_mutually_exclusive_group()
    lookup.add_argument("--number", type=int, help="查询图鉴号")
    lookup.add_argument("--model", type=int, help="查询模型与立绘参照")
    lookup.add_argument("--name", help="查询名称及候选名")
    args = parser.parse_args()
    query = next(((key, normalized(str(value))) for key in ("number", "model", "name")
                  if (value := getattr(args, key)) is not None), None)
    folder = args.runtime / "resource/UI/img_character/texture_char"
    with configured(args.runtime) as database:
        items = list(catalog(database))
    cache = None
    if args.incremental or query:
        cache = AuditCache(args.cache, folder)
        if cache.unchanged(items, reuse=not args.output):
            print(json.dumps(cache.report(query), ensure_ascii=False, indent=2))
            return
    sources = [*research_data.evidence(), *character_reference.evidence(), *character_reference.shiny_evidence()]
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
    seed = {row[0] for row in seed_data()["characters"]["rows"]}
    ids = {r["id"] for r in items}
    print(json.dumps({
        **({"增量": summary} if summary is not None else {}),
        "定义": dict(Counter(r["state"] for r in overview)),
        "模板中缺少的 ID": sorted(ids - seed),
        "库中缺少的模板 ID": sorted(seed - ids),
        "资源数": len(assets) if assets is not None else None,
        "未关联立绘资源": sorted(assets - {r["model"] for r in items}) if assets is not None else None,
        "公开占位名称": sum(r["placeholder"] for r in public),
        "待核实成长估值": sum(bool(r["estimated"]) for r in overview),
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
