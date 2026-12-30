"""Build a relocatable server ZIP without host credentials or mutable state."""

import argparse
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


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


def program_files(root):
    yield "LICENSE", "game/LICENSE"
    yield "requirements.txt", "game/requirements.txt"
    yield "src/server.py", "server.py"
    yield "src/game/news/index.html", "game/news/index.html"
    source = root / "src"
    for name in ("game", "game/domain", "game/resources", "database", "game/news", "admin", "host"):
        for path in sorted((source / name).glob("*.py")):
            if path.name not in {"restore_characters.py", "skill_research.py", "skill_simulation.py",
                                 "copy_preview_assets.py"}:
                yield path.relative_to(root).as_posix(), path.relative_to(source).as_posix()
    for extension in ("module", "endpoint", "hook", "interface", "players", "operations", "models"):
        for filename in ("index.js", "package.json"):
            path = source / "admin/directus" / ("directus-extension-pazuani-" + extension) / filename
            yield path.relative_to(root).as_posix(), path.relative_to(source).as_posix()
    for name in ("awakening_rules.json", "character_reference.csv", "character_reference_portraits.json",
                 "character_sources.json", "shiny.csv", "story_actors.csv", "normal_campaign.json"):
        yield "src/game/" + name, "game/" + name
    yield "src/admin/statements.sql", "admin/statements.sql"
    for name in ("definition_statements", "mysql_definitions", "statements"):
        yield f"src/database/{name}.sql", f"database/{name}.sql"
    yield "src/database/seed.json", "database/seed.json"
    for tool in ("directus_avatars.py", "directus_characters.py", "render_avatars.py", "pazuani-avatar-sync.service"):
        yield "tools/" + tool, "tools/" + tool


# 完整安装包带两份清单和配套资源。常规程序更新使用 program_files，避免覆盖运行配置或资源版本。
def paths(root):
    yield from program_files(root)
    for name in runtime_files(root / "runtime"):
        yield "runtime/" + name, "game/assets/" + name


def build(destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as stream:
        try:
            with ZipFile(stream, "w", compression=ZIP_DEFLATED, compresslevel=1) as archive:
                for name, member in paths(ROOT):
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
