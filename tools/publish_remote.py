"""通过 SSH 执行程序切换。表结构变更按 mysql_mirror.rebaseline 的停写流程单独处理。"""
import hashlib
from importlib.metadata import PackageNotFoundError, version
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from zipfile import ZipFile

EXT = "admin/directus/"
SERVICES = ("pazuani", "pazuani-directus", "pazuani-mirror")


def digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def inventory(root, program=False):
    result = {}
    for folder, dirs, files in os.walk(root, onerror=raise_error):
        for name in dirs + files:
            path = Path(folder) / name
            if path.is_symlink():
                raise RuntimeError(f"unexpected link: {path}")
        if "__pycache__" in dirs:
            dirs.remove("__pycache__")
        if program and Path(folder) == root / "game" and "assets" in dirs:
            dirs.remove("assets")
        for name in files:
            path = Path(folder) / name
            result[path.relative_to(root).as_posix()] = digest(path.read_bytes())
    return result


def raise_error(error):
    raise error


def differences(old, new):
    return sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))


def extension_files(files):
    # Directus 独立安装的扩展只比较扩展名和内容，程序内的包位置可能变化。
    return {name.split("/directus/", 1)[1]: value for name, value in files.items() if "/directus/" in name}


def verify(base, expected):
    current = base / "current"
    extensions = base / "directus/extensions"
    for path in (current, current / "game/assets", extensions):
        if not path.is_dir() or path.resolve() != path:
            raise RuntimeError(f"unexpected directory: {path}")
    drift = differences(expected, inventory(current, True))
    ext = extension_files(expected)
    drift += ["extensions/" + k for k in differences(ext, inventory(extensions))]
    if drift:
        raise RuntimeError("unexpected production differences: " + ", ".join(drift))


def system(action, *services):
    subprocess.run(["systemctl", action, *services], check=True, timeout=180)


def probes(base):
    sys.path.insert(0, str(base / "current"))
    # 切换前按当前版本生成探测请求，首次拆包时客户端协议仍在旧包中。
    from importlib import import_module
    service = import_module("client.service" if (base / "current/client/service.py").is_file() else "game.service")
    runtime = base / "runtime"
    config = service.load_config(runtime / "original-cipher.key", runtime / "original-signature.key", 63000)
    return {service.VERSION_PATH: service.version_response(config),
            service.TEMPORARY_CREDENTIAL_PATH: service.response(
                config, {"session_id": service.TEST_SESSION_ID, "oauth_token": ""})}


def healthy(expected, *, starting=False):
    # 两个公网入口 共用后端。发布后仍需实测改动入口。
    # 正式服冷启动实测 35 秒。切换和回滚都留出至少 60 秒，预检维持原次数。
    attempts = 31 if starting else 12
    for attempt in range(attempts):
        try:
            for host in ("223.254.150.120", "223-254-150-120.sslip.io"):
                for path, body in expected.items():
                    url = "https://" + host + path
                    with urllib.request.urlopen(url, timeout=5) as response:
                        if response.url != url or response.status != 200 or response.read() != body:
                            raise RuntimeError("invalid response: " + url)
            system("is-active", *SERVICES)
            print("Public version and temporary credential checks passed")
            return
        except (OSError, RuntimeError, subprocess.CalledProcessError):
            if attempt == attempts - 1:
                raise
            time.sleep(2)


def check_dependencies(requirements):
    # 发布程序与服务使用同一个虚拟环境，停服前核对所有固定版本。
    for line in requirements.decode("utf-8").splitlines():
        pin = line.partition("#")[0].strip()
        if not pin:
            continue
        package, _, expected = pin.partition("==")
        try:
            installed = version(package.partition("[")[0])
        except PackageNotFoundError:
            installed = None
        if not expected or installed != expected:
            raise RuntimeError(f"Install {pin} before switching, installed version is {installed}")


def check_game_rules():
    # 只读预检。在停服前识别缺表或未导入数据，不能靠重启服务初始化正式库。
    sql = """SELECT EXISTS(SELECT model_id,unlock_level FROM character_appearances)
                AND EXISTS(SELECT model_id,book_no,name,attribute,hp,attack FROM battle_profiles)
                AND EXISTS(SELECT src_book,src_model,src_name,src_stars,dst_book,dst_model,dst_name,dst_stars
                           FROM evolution_routes)
                AND EXISTS(SELECT book_no,model_id,slot_no,material_id,name FROM evolution_recipes)
                AND EXISTS(SELECT identity_type,identity_id,slot_no,skill_name,unlock_level FROM awakening_rules)
                AND EXISTS(SELECT area_id,position,stage_id,stage_name,area_name,adv_part_id,area_consumption,
                                  money,exp,bg_id,bgm_id,boss_bgm_id,game_time,prerequisites,enemies,drops,options
                           FROM normal_campaign)
                AND EXISTS(SELECT id,payload FROM story_actors)
                AND NOT EXISTS(SELECT 1 FROM quest_map_override
                               WHERE id<>1 OR NOT JSON_VALID(map_data) OR NOT JSON_VALID(boards))"""
    try:
        ready = subprocess.check_output(["mysql", "-N", "-B", "pazuani", "-e", sql], timeout=15)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError("Check game rules schema before publishing") from exc
    if ready.strip() != b"1":
        raise RuntimeError("Import game rules before publishing")


def check_sessions(changes):
    # 文件名只能筛出部分变更。调整难度、扣费或结算时另核实受影响的场次。
    if not any(any(word in name for word in ("battle", "raid", "campaign", "puzzle", "quest"))
               for name in changes):
        return
    sql = """SELECT slot, COUNT(*) FROM battle_nodes
             WHERE (slot='raid_run' AND parent IS NULL)
                OR (slot LIKE '%.battle' AND parent=0 AND field='settled' AND value='0')
             GROUP BY slot"""
    pending = subprocess.check_output(["mysql", "-N", "-B", "pazuani", "-e", sql], timeout=15)
    if pending.strip():
        raise RuntimeError("Review pending sessions before publishing: " + pending.decode())


def switch(base, stage, services, validate):
    # 断电后先停受影响服务，按下方映射将本次 previous* 目录放回原位。
    # 若清单已切换，用 previous.json 恢复 published.json，首次则移走新清单。
    # 启动后运行 publish.bat --check。程序回滚不回退玩家账目。
    pairs = [(base / "current", stage / "program", stage / "previous")]
    if "pazuani-directus" in services:
        pairs.append((base / "directus/extensions", stage / "extensions", stage / "previous-extensions"))
    moved = []
    try:
        system("stop", *services)
        validate("before")
        for live, new, old in pairs:
            live.rename(old)
            moved.append((live, new, old))
            new.rename(live)
        system("start", *services)
        validate("after")
        (stage / "manifest.json").replace(base / "published.json")
    except BaseException:
        if moved:
            system("stop", *services)
        for live, new, old in reversed(moved):
            if live.exists():
                live.rename(new)
            old.rename(live)
        system("start", *services)
        validate("restored")
        print("Previous program restored")
        raise


def publish(base, archive):
    info = json.loads(archive.comment)
    marker = base / "published.json"
    old = json.loads(marker.read_bytes())["files"] if marker.exists() else info["baseline"]
    roots = ("game/", "admin/", "host/", "database/", "client/", "web/", "resources/", "tools/")
    new = {}
    for name in archive.namelist():
        if (name in new or ".." in Path(name).parts or name.startswith("game/assets/")
                or not (name == "server.py" or name.startswith(roots))):
            raise ValueError(name)
        data = archive.read(name)
        if name.endswith(".py"):
            compile(data, name, "exec")
        new[name] = digest(data)
    verify(base, old)
    changes = differences(old, new)
    print(f"{len(changes)} changed files", *changes, sep="\n")
    expected = probes(base)
    healthy(expected)
    if not changes:
        print("Already current")
        return
    if "game/requirements.txt" in changes:
        check_dependencies(archive.read("game/requirements.txt"))
    if {"database/rows.py", "database/tables.py"}.intersection(changes):
        for name in ("battle_v63000.json", "quest_v63000.json"):
            if (base / "runtime" / name).exists():
                raise RuntimeError(f"Review and import {name} before switching to database schedules")
        check_game_rules()
    check_sessions(changes)
    services = ["pazuani"]
    if extension_files(old) != extension_files(new):
        services.append("pazuani-directus")
    if info["check"]:
        return
    stage = Path(tempfile.mkdtemp(prefix="release-" + info["revision"][:12] + "-", dir=base))
    print("Release and recovery directory:", stage)
    program = stage / "program"
    archive.extractall(program)
    if differences(new, inventory(program)):
        raise RuntimeError("staging mismatch")
    if "pazuani-directus" in services:
        shutil.copytree(program / EXT, stage / "extensions")
        if differences(inventory(program / EXT), inventory(stage / "extensions")):
            raise RuntimeError("extension staging mismatch")
    # 新旧程序共享资源文件，更新资源时须替换文件，不能原地写入。
    shutil.copytree(base / "current/game/assets", program / "game/assets", copy_function=os.link)
    manifest = dict(revision=info["revision"], files=new)
    (stage / "manifest.json").write_text(json.dumps(manifest))
    if marker.exists():
        shutil.copy2(marker, stage / "previous.json")

    def validate(phase):
        verify(base, new if phase == "after" else old)
        if phase == "before":
            check_sessions(changes)
        else:
            healthy(expected, starting=True)

    switch(base, stage, services, validate)
    print("Published", info["revision"])


if __name__ == "__main__":
    import fcntl
    os.umask(0o022)
    base = Path.cwd()
    lock = os.open(base, os.O_RDONLY)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with ZipFile(io.BytesIO(sys.stdin.buffer.read())) as archive:
        publish(base, archive)
