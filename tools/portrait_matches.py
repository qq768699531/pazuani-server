"""Test compatibility for independently reviewed portraits without a printed No."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("stars", "attribute", "cost", "maxLevel", "hp", "attack", "recovery",
          "maxHp", "maxAttack", "maxRecovery", "special", "skills", "noAbility")


def evidence(root=ROOT):
    """Never propagate a reference's number, model, evolution or inventory identity."""
    def read(path):
        return json.loads((root / path).read_text(encoding="utf-8"))

    wiki = {row["model"]: row for row in read("backend/account/fc2.json")
            if "model" in row and not row.get("ambiguous")}
    panels = read("docs/character_panels.json")
    urls = read("docs/character_poster_urls.json")
    for model, match in read("docs/character_portrait_matches.json").items():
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
                links.append(urls[str(panel["poster"])])
                if "detailImage" in panel:
                    links.append(panel["detailImage"])
                for field in FIELDS:
                    # Poster star count 0 means unknown. Zero can be real for other fields.
                    if field == "stars" and panel.get(field) == 0:
                        continue
                    if panel.get(field) is not None and field not in (card or {}).get("disputed", []):
                        row[field] = panel[field]
            if card:
                row.update({field: card[field] for field in FIELDS if field in card})
            if "skills" in row:
                row["skills"] = [label.replace(" LV", "LV") for label in row["skills"]]
        yield int(model), row, links or [f"character_portrait_matches.json#{model}"]
