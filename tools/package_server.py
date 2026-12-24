"""Build a relocatable server ZIP without host credentials or mutable state."""

import argparse
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from game.admin.frontend_build import ensure_frontend


def runtime_files(root):
    yield from ("AssetList.txt", "AssetListTutorial.txt", "resource/GameObject/UI_common_2.prefab",
                "resource/Texture2D/UI_common_2.png", "resource/il2cpp/Metadata/global-metadata.dat")
    for name in ("resource/Message/MessageTimeStamp.txt",
                 "resource/UI/img_character_s/texture_char_s/.generated-avatars.json"):
        if (root / name).exists():
            yield name
    for folder in ("UI", "QuestMap", "Event"):
        for path in sorted((root / "resource" / folder).rglob("*.assetbundle")):
            yield path.relative_to(root).as_posix()


def paths(root, frontend):
    yield "LICENSE", "game/LICENSE"
    yield "requirements.txt", "game/requirements.txt"
    yield "src/server.py", "server.py"
    yield "src/game/news/index.html", "game/news/index.html"
    source = root / "src"
    for name in ("game", "game/domain", "game/admin", "game/admin/portal", "database", "game/news"):
        for path in sorted((source / name).glob("*.py")):
            if path.name not in {"restore_characters.py", "skill_research.py", "skill_simulation.py",
                                 "copy_preview_assets.py"}:
                yield path.relative_to(root).as_posix(), path.relative_to(source).as_posix()
    yield "src/game/admin/portal/requirements.txt", "game/admin/portal/requirements.txt"
    for path in sorted((source / "game/admin/portal/templates").rglob("*.html")):
        yield path.relative_to(root).as_posix(), path.relative_to(source).as_posix()
    for name in ("awakening_rules.json", "character_reference.csv", "character_reference_portraits.json",
                 "character_sources.json", "shiny.csv", "story_actors.csv"):
        yield "src/game/" + name, "game/" + name
    for name in ("admin_statements", "definition_statements", "mysql_definitions", "statements"):
        yield f"src/database/{name}.sql", f"database/{name}.sql"
    yield "src/database/seed.json", "database/seed.json"
    for name in frontend:
        yield "src/game/admin/dist/" + name, "game/admin/dist/" + name
    for name in runtime_files(root / "runtime"):
        yield "runtime/" + name, "game/assets/" + name


def build(destination):
    frontend = ensure_frontend()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as stream:
        try:
            with ZipFile(stream, "w", compression=ZIP_DEFLATED, compresslevel=1) as archive:
                for name, member in paths(ROOT, frontend):
                    path = ROOT / name
                    if path.resolve(strict=True) != path or not path.is_file():
                        raise ValueError(f"unexpected deployment file or link: {name}")
                    method = ZIP_STORED if name.endswith(".assetbundle") else ZIP_DEFLATED
                    archive.write(path, member, compress_type=method)
        except BaseException:
            stream.close()
            destination.unlink(missing_ok=True)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New ZIP file, never overwritten")
    build(parser.parse_args().output)
