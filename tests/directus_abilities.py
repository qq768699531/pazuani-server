"""Opt-in Directus 12.8 + MySQL 8 + real game gateway integration test."""
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import uuid

from tests import home_fixtures, inventory_fixtures, player_fixtures
from database import core
from database.activities import Activities
from database.inventory import InventoryTransaction
from game import item_definitions, preferences, numeric_rules
from tools.directus_avatars import configure as configure_avatars
from tools.render_avatars import render, file_id
from tools.directus_resources import configure as configure_resources
from tools.directus_operations import configure as configure_operations
from tools.directus_players import configure as configure_players
from game import character_definitions, gacha
from tools.directus_pools import configure as configure_pools
from game import character_collection
from admin import atlas, image_versions
from database import story_store
from resources import events, preview
from resources.resource_catalog import load_runtime_catalog
from tools.directus_stories import configure as configure_stories
from host.launcher import ServerHandler
from tests.isolated_server import endpoint
from tests.mysql_instance import instance, seed_db
from tools.directus_abilities import configure, EXCLUDED
from tools.directus_characters import configure as configure_characters

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from directus_merge import copy_studio


@contextmanager
def studio():
    mysql = instance()
    db = seed_db()
    catalog = character_definitions.load(db)
    for uid in ("player-a", "player-b"):
        player_fixtures.create_save(db, uid, 1)
        with core.transaction(db, Activities) as tx:
            tx.initialize_commander_experience(uid, numeric_rules.load_commander_progression(db)["initial_total_experience"])
        inventory_fixtures.initialize_starter_inventory(db, uid, character_definitions.stock_character(catalog, 1, db=db))
        with core.transaction(db, InventoryTransaction) as tx:
            tx.create_wallet(uid, 10, 0)
            tx.initialize_account_display_name(uid, "Original")
        preferences.set_picture(db, uid, 0)
        home_fixtures.save_settings(db, uid, "Original", dict(numeric_rules.load_home_menu(db)["initial_settings"]))
    lab = Path(os.environ.get("PAZUANI_TEST_DIRECTUS") or subprocess.check_output(
        ["git", "config", "--local", "--path", "--get", "pazuani.directus"], cwd=ROOT, text=True
    ).strip())
    temp = Path(mysql.temp.name)
    with tempfile.TemporaryDirectory(dir=lab) as directory:
        with run_studio(mysql, db, temp, lab, Path(directory)) as args:
            yield args


@contextmanager
def run_studio(mysql, db, temp, lab, extensions):
    for kind in ("interface", "hook", "module", "endpoint", "players", "operations", "models"):
        name = "directus-extension-pazuani-" + kind
        shutil.copytree(ROOT / "src/admin/directus" / name, extensions / name)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    pwd = secrets.token_hex(18)
    uploads = temp / "uploads"
    uploads.mkdir(exist_ok=True)
    cache = temp / "avatar-cache"
    cli = ["node", "node_modules/directus/cli.js"]
    with ThreadingHTTPServer(("127.0.0.1", 0), ServerHandler) as game:
        game.db = db
        game.trusted_proxies = ()
        game.admin_lock = threading.Lock()
        game.game_endpoint = endpoint(game.server_port)
        game.admin_gateway = secrets.token_hex(36)
        game.resource_catalog = None
        game.diagnostic_path = None
        game.character_catalog = character_collection.project(character_definitions.load(db), game.resource_catalog)
        (temp / "wiki-gateway.key").write_text(game.admin_gateway)
        (temp / "listeners.json").write_text(json.dumps(dict(
            bind="127.0.0.1", port=game.server_port, public_origin=game.game_endpoint.origins[0])))
        env = dict(os.environ, SECRET=secrets.token_hex(36), HOST="127.0.0.1", PORT=str(port),
                   PUBLIC_URL=url, STORAGE_LOCAL_ROOT=str(uploads), DB_CLIENT="mysql", DB_HOST="127.0.0.1", DB_PORT=str(mysql.options["port"]),
                   DB_USER="root", DB_PASSWORD=mysql.options["password"], DB_DATABASE="pazuani_test",
                   DB_EXCLUDE_TABLES=",".join(k for k in EXCLUDED if k not in ("characters", "character_models", "character_parameters", "character_skills", "story_schedule", "draw_pool_config", "player_saves", "chara_boost", "login_rewards", "gift_campaigns", "stars")), TELEMETRY="false", CACHE_ENABLED="false",
                   ADMIN_EMAIL="admin@example.org", ADMIN_PASSWORD=pwd, PAZUANI_PRIVATE=str(temp),
                   EXTENSIONS_PATH="./" + extensions.name, EXTENSIONS_MUST_LOAD="true", PM2_HOME=str(temp / "pm2"))
        with mysql.admin.cursor() as cur:
            cur.execute("CREATE DATABASE `pazuani-wiki`")
        subprocess.run(cli + ["bootstrap"], env=dict(env, DB_DATABASE="pazuani-wiki"), cwd=lab, check=True)
        with mysql.admin.cursor() as cur:
            cur.execute("INSERT IGNORE INTO `pazuani-wiki`.directus_settings(id) VALUES (1)")
            for name, key in (("资料编辑", "PAZUANI_EDITOR_ROLE"), ("游戏管理员", "PAZUANI_MANAGER_ROLE")):
                role, policy, access = (str(uuid.uuid4()) for _ in range(3))
                cur.execute("INSERT INTO `pazuani-wiki`.directus_roles(id,name) VALUES (%s,%s)", (role, name))
                cur.execute("INSERT INTO `pazuani-wiki`.directus_policies(id,name,app_access) VALUES (%s,%s,1)",
                            (policy, name))
                cur.execute("INSERT INTO `pazuani-wiki`.directus_access(id,role,policy) VALUES (%s,%s,%s)",
                            (access, role, policy))
                env[key] = role
        with mysql.template.lease() as conn:
            copy_studio(conn, apply=True)
        configure(mysql.template, apply=True)
        configure_characters(mysql.template, apply=True)
        configure_stories(mysql.template, apply=True)
        configure_pools(mysql.template, apply=True)
        configure_players(mysql.template, apply=True)
        configure_operations(mysql.template, apply=True)
        configure_resources(mysql.template, apply=True)
        render(mysql.template, ROOT / "runtime", cache)
        configure_avatars(mysql.template, cache, uploads, apply=True)
        configure_avatars(mysql.template, cache, uploads, apply=True, sync=True)
        with mysql.template.lease() as conn, conn.cursor() as c:
            c.execute("""SELECT filter FROM directus_presets WHERE collection='character_models'
                         AND bookmark IS NULL AND user IS NULL AND role IS NULL""")
            assert {"model_id":{"_nin":[5103]}} in json.loads(c.fetchone()[0])["_and"]
            c.execute("UPDATE character_models SET model_id=999999 WHERE id=1")
            c.execute("SELECT avatar FROM character_models WHERE id=1")
            assert c.fetchone()[0] == file_id(999999)
            conn.rollback()
        mysql.template.verify()
        threading.Thread(target=game.serve_forever, daemon=True).start()
        process = subprocess.Popen(cli + ["start"], env=env, cwd=lab)
        try:
            for _ in range(90):
                if process.poll() is not None:
                    raise RuntimeError("Directus stopped")
                try:
                    with urlopen(url + "/server/ping", timeout=2) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(1)
            else:
                raise TimeoutError("Directus did not start")
            yield url, env, game
        finally:
            process.terminate()
            game.shutdown()
            process.wait(timeout=30)


def verify(url, env, game):
    def api(path, token=None, method="GET", data=None, expected=200, version=None):
        headers = {"Content-Type": "application/json", "Origin": url}
        if version:
            headers["X-Pazuani-Revision"] = version
        if token:
            headers["Authorization"] = "Bearer " + token
        request = Request(url + path, method=method, headers=headers,
                          data=json.dumps(data).encode() if data is not None else None)
        try:
            with urlopen(request, timeout=30) as response:
                assert response.status == expected
                return json.load(response)["data"] if expected != 204 else None
        except HTTPError as error:
            if error.code != expected:
                raise AssertionError((path, error.code, error.read()[:300])) from error

    def login(email):
        return api("/auth/login", method="POST", data=dict(email=email, password=env["ADMIN_PASSWORD"]))["access_token"]

    for suffix in ("", "/1/avatar", "/1/portrait"):
        api("/pazuani/catalog" + suffix, expected=404)
    for path in ("public-catalog", "atlas", "operator-players?search=player-a", "player-operation?id=player-a"):
        api("/pazuani/api/" + path, expected=403)
    admin = login(env["ADMIN_EMAIL"])
    for index, key in enumerate(("PAZUANI_EDITOR_ROLE", "PAZUANI_MANAGER_ROLE")):
        email = f"staff{index}@example.org"
        api("/users", admin, "POST", dict(email=email, password=env["ADMIN_PASSWORD"], role=env[key]))
        user = login(email)
        if index == 0:
            api("/pazuani/api/operator-players?search=player-a", user, expected=403)
            api("/pazuani/api/player-operation", user, "POST", {}, 403)
        api("/items/player_wallets", user, expected=403)
        api("/items/stars", expected=403)
        levels = api("/items/stars?sort=star_level", user)
        assert [(int(r["star_id"]),int(r["star_level"])) for r in levels] == [(0,1), *[(i,i) for i in range(2,8)]]
        for actor in (user, admin):
            api("/items/stars/2", actor, "PATCH", dict(star_level=4), 403)
            api("/items/stars/2", actor, "DELETE", expected=403)
            api("/items/stars", actor, "POST", dict(star_id=8,star_level=8), 403)
        item = api("/items/item_master?limit=1&sort=item_id", user)[0]
        item_id = int(item["item_id"])
        item_path = f"/items/item_master/{item_id}"
        change = dict(_original=item, name=f"道具 {index}")
        api(item_path, user, "PATCH", dict(change, use_item_id=1), 400)
        api(item_path, user, "PATCH", dict(change, name=" "), 400)
        updated = api(item_path, user, "PATCH", change)
        assert updated["name"] == change["name"]
        entry = next(row for row in item_definitions.catalog(game.db)["items"] if row["item_id"] == item_id)
        assert entry["values"]["name"] == change["name"]
        api(item_path, user, "PATCH", change, 409)
        api(item_path, user, "PATCH", dict(_original=updated, name=item["name"]))
        api("/items/item_master", user, "PATCH", dict(keys=[item_id], data={"name":"bulk"}), 403)
        saves = "/items/player_saves"
        api(saves, expected=403)
        if index == 0:
            api(saves, user, expected=403)
            api("/pazuani/api/player-state?id=player-a", user, expected=403)
        else:
            rows = api(saves+"?search=player-a", user)
            assert len(rows) == 1 and rows[0]["user_id"] == "player-a"
            for actor in (user, admin):
                api(saves, actor, "POST", dict(user_id="extra", character_id=1), 403)
                api(saves+"/player-a", actor, "PATCH", dict(character_id=2), 403)
                api(saves+"/player-a", actor, "DELETE", expected=403)
        for table in ("chara_boost","login_rewards","gift_campaigns"):
            path = "/items/" + table
            api(path, expected=403)
            api(path, user, expected=200 if index else 403)
            api(path, user, "POST", {"id":1}, expected=403)
            api(path, admin, "POST", {"id":1}, expected=403)
        pools = "/items/draw_pool_config"
        create = {"kind": "stepup", "title": "Test festival"}
        api(pools, expected=403)
        if index == 0:
            api(pools, user, expected=403)
            api(pools + "/friend", user, expected=403)
            api(pools, user, "POST", create, 403)
            api(pools + "/friend", user, "PATCH", {}, 403)
            api(pools + "/friend", user, "DELETE", expected=403)
        else:
            created = api(pools, user, "POST", create)
            assert created["kind"] == "stepup4"
            url4 = pools + "/stepup4"
            new = api(url4, user)
            assert not new["enabled"] and new["entries"] == []
            key4 = gacha.eligible_ids(game.character_catalog, "stepup")[0]
            entries = [{"id": key4, "weight": 7}]
            edit = dict(_original=new["form_revision"], enabled=1, entries=entries, daily_free="2")
            for invalid in (dict(starts_at="20", ends_at="10"), dict(entries=[]), dict(entries=entries*2),
                            dict(entries=[dict(id=key4, weight=0)]), dict(sequence_no=123)):
                api(url4, user, "PATCH", edit | invalid, 400)
            assert api(url4, user) == new
            saved = api(url4, user, "PATCH", edit)
            assert saved["enabled"] and saved["entries"] == entries and saved["daily_free"] == 2
            api(url4, user, "PATCH", edit, 409)
            api(url4, user, "DELETE", expected=409, version=new["form_revision"])
            api(pools, user, "PATCH", dict(keys=["stepup4"], data={"title":"bulk"}), 403)
            api(url4, user, "DELETE", expected=204, version=saved["form_revision"])
            assert api(pools, user, "POST", create)["kind"] == "stepup5"
            print("Pool API OK")
        path = "/items/character_models/1"
        api(path, expected=403)
        listing = api("/items/character_models?fields=id,identity.name&sort=identity.collection_no&limit=1", user)
        assert len(listing) == 1 and "name" in listing[0]["identity"]
        for image, base in ((305379, 5379), (305265, 5265), (309304, 9303)):
            found = api(f"/items/character_models?fields=model_id&filter[model_id][_lt]=300000&search={image}", user)
            assert {r["model_id"] for r in found} == ({9303, 9304} if image == 309304 else {base})
        card = api("/items/character_models?fields=id,model_id,avatar.id,avatar.type&sort=id&limit=1", user)[0]
        uid = file_id(card["model_id"])
        assert card["avatar"] == {"id": uid, "type": "image/png"}
        asset = "/assets/" + uid + "?key=system-medium-contain"
        api(asset, expected=403)
        with urlopen(Request(url + asset, headers={"Authorization": "Bearer " + user})) as response:
            assert response.read(8) == b"\x89PNG\r\n\x1a\n"
        api("/files/" + uid, user, "DELETE", expected=403)
        row = api(path, user)
        assert row["avatar"] == uid and row["portrait"] == file_id(1, "portrait")
        assert row["costume_avatar"] is None and row["costume_portrait"] is None
        identity = "/items/characters/1"
        stats = "/items/character_parameters/1"
        abilities = "/items/character_skills/1"
        for endpoint, field in ((identity, "star_id"), (stats, "em_hpmax"), (abilities, "skill_1")):
            api(endpoint, expected=403)
            detail = api(endpoint, user)
            assert detail[field] and detail["form_revision"] == row["form_revision"]
            assert detail["name"] == game.character_catalog[1]["name"]
            assert "costume_model_id" not in detail
            api(endpoint, user, "PATCH", dict(_original=detail["form_revision"], model_id=2), 400)
            api(endpoint, user, "DELETE", expected=403)
            api(endpoint.rsplit("/", 1)[0], user, "PATCH", dict(keys=[1], data={field:"1"}), 403)
        assert "skill_1" not in row and "em_hpmax" not in row and "star_id" not in row
        linked = api(path, user, "PATCH", dict(_original=row["form_revision"], awake_model_id="2",
                                               costume_model_id="3"))
        for key, model in (("awake", 2), ("costume", 3)):
            for kind in ("avatar", "portrait"):
                assert linked[key+"_"+kind] == file_id(model, kind)
        row = api(path, user, "PATCH", dict(_original=linked["form_revision"], awake_model_id="0",
                                             costume_model_id=None))
        assert row["awake_avatar"] is None and row["costume_portrait"] is None
        versions = atlas.versions(game)
        token = row["form_revision"]
        for field in ("avatar", "portrait", "awake_avatar", "awake_portrait", "costume_avatar", "costume_portrait"):
            api(path, user, "PATCH", {"_original": token, field: file_id(2)}, 400)
        for target, bad in ((abilities, dict(skill_1="-1")), (path, dict(costume_model_id="0")),
                            (stats, dict(awake_lv="999")), (path, dict(name="bypass"))):
            api(target, user, "PATCH", {"_original": token, **bad}, 400)
        assert atlas.versions(game) is versions
        name = f"hero {index}"
        hero = api(identity, user, "PATCH", dict(_original=token, name=name))
        assert hero["name"] == name
        api(stats, user, "PATCH", dict(_original=token, em_hpmax="999"), 409)
        fields = dict(em_hpmax=str(2**53+1+index), awake_hp_up=str(3+index))
        numbers = api(stats, user, "PATCH", dict(_original=hero["form_revision"], **fields))
        assert all(numbers[k] == value for k, value in fields.items())
        next_skill = str(2000 + index)
        updated = api(abilities, user, "PATCH", dict(_original=numbers["form_revision"], skill_1=next_skill))
        assert updated["skill_1"] == next_skill and updated["name"] == name
        links = api("/items/character_skills?filter[id][_eq]=1&fields=id,skill_1.id,skill_1.name,"
                    "skill_1.effect_id.id,special_id.id,special_id.effect_id.id", user)[0]
        assert str(links["skill_1"]["id"]) == next_skill and links["skill_1"]["name"]
        for key in ("skill_1", "special_id"):
            assert links[key]["effect_id"]["id"] is not None
        one_star = api("/items/characters?filter[star_id][_eq]=0&fields=id,star_id.star_level&limit=1", user)[0]
        assert int(one_star["star_id"]["star_level"]) == 1
        env["TEST_ONE_STAR"] = str(one_star["id"])
        for table in ("characters", "character_models", "character_parameters", "character_skills"):
            hits = api(f"/items/{table}?fields=id,name,collection_no&search=hero%20{index}", user)
            assert any(int(x["id"]) == 1 and x["name"] == name and int(x["collection_no"]) == 1
                       for x in hits), (table, hits[:2])
        assert atlas.versions(game)["list"] != versions["list"]
        assert game.character_catalog == character_definitions.load(game.db)
        api(identity, user, "PATCH", dict(_original=token, name="obsolete"), 409)
        api(path, user, "DELETE", expected=403)
        api("/items/character_models", user, "PATCH", dict(keys=[1], data={"name":"bulk"}), 403)
        print("Character API OK", index)
        for collection, pk, field, value in (
                ("skill_type_labels", 0, "name", f"type {index}"),
                ("skills", 2000, "description", f"skill {index}"),
                ("specials", 2002, "name", f"special {index}"),
                ("skill_effects", 2000, "em_cnat_red", 0.25 + index),
                ("special_effects", 2002, "em_spaticonid", 5 + index)):
            path = f"/items/{collection}/{pk}"
            api(path, expected=403)
            old = api(path, user)
            versions, catalog = atlas.versions(game), game.character_catalog
            body = {"_original": old, field: value}
            updated = api(path, user, "PATCH", body)
            assert str(updated[field]) == str(value)
            assert atlas.versions(game)["detail"] != versions["detail"]
            assert (catalog is game.character_catalog) == (collection == "skill_type_labels")
            assert game.character_catalog == character_definitions.load(game.db)
            versions = atlas.versions(game)
            api(path, user, "PATCH", body, 409)
            api(path, user, "PATCH", {"_original": updated, "id": 55}, 400)
            api(path, user, "DELETE", expected=403)
            api("/items/" + collection, user, "PATCH", dict(keys=[pk], data={field:value}), 403)
            assert atlas.versions(game) is versions
    path = "/items/characters/1"
    row = api(path, user)

    def edit_character(name):
        try:
            api(path, user, "PATCH", {"_original": row["form_revision"], "name": name})
            return 200
        except AssertionError as error:
            if isinstance(error.__cause__, HTTPError):
                return error.__cause__.code
            raise

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(edit_character, ("hero A", "hero B"))) == [200, 409]
    assert api(path, user)["name"] == game.character_catalog[1]["name"]
    assert atlas.versions(game)["list"] != versions["list"]
    versions = atlas.versions(game)
    row = api("/items/special_effects/2002", user)
    api("/items/special_effects/2002", user, "PATCH", dict(_original=row, em_geo=-1), 400)
    assert api("/items/special_effects/2002", user) == row
    assert atlas.versions(game) is versions
    path = "/items/skill_effects/2000"
    old = api(path, user)
    def concurrent_edit(value):
        try:
            api(path, user, "PATCH", {"_original": old, "em_cnat_red": value})
            return 200
        except AssertionError as error:
            if isinstance(error.__cause__, HTTPError):
                return error.__cause__.code
            raise
    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(concurrent_edit, (0.375, 0.625))) == [200, 409]
    assert game.character_catalog == character_definitions.load(game.db)
    assert api(path, user)["em_cnat_red"] in (0.375, 0.625)
    versions = atlas.versions(game)
    old = api("/items/skills/2000", user)
    gateway = game.admin_gateway
    try:
        game.admin_gateway = secrets.token_hex(36)
        api("/items/skills/2000", user, "PATCH", dict(_original=old, name="fail closed"), 502)
        assert api("/items/skills/2000", user) == old
        assert atlas.versions(game) is versions
    finally:
        game.admin_gateway = gateway
    print("Native permissions, gameplay and snapshots OK", flush=True)
    root, catalog = load_runtime_catalog(Path(instance().temp.name), assets=ROOT / "runtime")
    game.resource_catalog = game.preview_catalog = catalog
    game.preview_lock = threading.Lock()
    game.preview_atlas_root = None
    image_versions.manifest(game)
    game.preview_metadata = preview.metadata_path(root.parent, root)
    path = "/items/story_schedule/101"
    api(path, expected=403)
    api("/items/story_edits/1", user, expected=403)
    row = api(path, user)
    assert row["form_revision"] == "0" and row["lines"] and row["actors"]
    old = dict(_original=row["form_revision"], payload="edited story")
    for bad in (dict(requires="[]"), dict(event=102), dict(frames="0"), dict(layers="not json"),
                dict(lines=[row["lines"][0]] * 2), dict(actors=[]),
                dict(actors=[dict(row["actors"][0], name="bad")])):
        api(path, user, "PATCH", {**old, **bad}, 400)
    assert api(path, user) == row
    lines = [dict(line, text="edited line") for line in row["lines"]]
    actors = [dict(row["actors"][0], star_id=4)]
    updated = api(path, user, "PATCH", dict(old, lines=lines, actors=actors))
    assert updated["form_revision"] == "1" and updated["actors"] == actors and updated["lines"] == lines
    assert api(path, user) == updated
    assert api("/items/story_schedule?search=edited", user)[0]["payload"] == "edited story"
    assert events.bundle(catalog, 101, "txt", story_store.edits(game.db))
    api(path, user, "PATCH", old, 409)
    api(path, user, "DELETE", expected=403)
    api("/items/story_schedule", user, "PATCH", dict(keys=[101], data={"payload":"bulk"}), 403)
    print("Story API OK")
    return admin


def verify_resources(page, url):
    from playwright.sync_api import expect
    page.goto(url + "/admin/pazuani")
    expect(page.get_by_role("link", name="模型资源", exact=True)).to_have_count(0)
    expect(page.get_by_role("button", name="查找玩家")).to_have_count(0)
    page.goto(url + "/admin/content/character_models")
    page.locator('img[src*="/assets/d1a70a01-"]').first.wait_for()
    page.locator('.accordion-trigger:has([data-icon="layers"])').first.click()
    page.locator(".layout-options .v-select").first.click()
    page.get_by_text("立绘预览", exact=True).last.click()
    root = page.locator(".pz-models")
    expect(root.locator(".model-cards button")).to_have_count(24,timeout=25000)
    root.locator(".model-cards img").first.wait_for()
    root.locator("aside img").first.wait_for()
    expect(root.locator('aside a[href*="/content/character_models/"]').first).to_be_visible()
    root.locator(".model-cards button").nth(1).click()
    expect(root.locator(".model-cards button").nth(1)).to_have_attribute("aria-pressed","true")
    with page.expect_response(lambda r:"/api/atlas?" in r.url and "resource_state=complete" in r.url) as listing:
        root.locator("select").select_option("complete")
    assert listing.value.status==200
    root.get_by_text("下一页",exact=True).click()
    expect(root.locator("nav span")).to_contain_text("2 /")
    root.locator("aside a").first.click()
    page.locator('[data-field="model_id"] input').first.wait_for()
    page.goto(url+"/admin/content/stars")
    page.locator("tbody tr").first.wait_for()
    expect(page.locator("tbody tr")).to_have_count(7)
    print("Model gallery and stars OK")


def verify_forms(url, env, game):
    from playwright.sync_api import expect, sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("PAZUANI_TEST_BROWSER"))
        page = browser.new_page()
        page.on("pageerror", lambda error: print("Studio error", error.stack[:600]))
        page.set_default_timeout(12000)
        page.goto(url + "/admin/login")
        page.locator("input[type=email]").fill("staff0@example.org")
        page.locator("input[type=password]").fill(env["ADMIN_PASSWORD"])
        page.locator("input[type=password]").press("Enter")
        page.wait_for_url("**/content**")
        with page.expect_response(lambda r: "/items/character_models?" in r.url and "aggregate" not in r.url) as listing:
            page.goto(url + "/admin/content/character_models")
        assert listing.value.status == 200 and listing.value.json()["data"]
        page.wait_for_load_state("networkidle")
        page.locator('img[src*="/assets/d1a70a01-"]').first.wait_for()
        page.wait_for_function("""() => document.querySelector('img[src*="/assets/d1a70a01-"]')?.naturalWidth > 1""")
        print("Native cards OK", page.locator('img[src*="/assets/d1a70a01-"]').count())
        page.goto(url + "/admin/content/characters")
        for table, label in (("characters", "武将图鉴"), ("character_models", "武将模型"),
                             ("character_parameters", "武将属性"), ("character_skills", "武将技能")):
            entry = page.locator(f'a[href="/admin/content/{table}"]').filter(has_text=label).first
            expect(entry).to_be_visible()
        card = page.locator('img[src*="/assets/d1a70a01-"]').first
        card.wait_for()
        page.wait_for_function("img => img.naturalWidth > 1", arg=card.element_handle())
        expect(page.get_by_text(game.character_catalog[1]["name"], exact=True).first).to_be_visible()
        expect(page.get_by_text("图鉴 1 · ★", exact=False).first).to_be_visible()
        card.click()
        page.wait_for_url("**/content/characters/1")
        print("Catalog card OK")
        for collection in ("character_parameters", "character_skills"):
            page.goto(url + "/admin/content/" + collection)
            expect(page.locator("tbody tr").first).to_contain_text(game.character_catalog[1]["name"])
        page.goto(url + "/admin/content/character_models/1")
        header = page.locator('[data-field="id"]')
        expect(header).to_contain_text(game.character_catalog[1]["name"])
        expect(header.locator("nav a")).to_have_count(3)
        expect(header.locator("img")).to_be_visible()
        for key, model in (("awake_model_id", "2"), ("costume_model_id", "3")):
            field = page.locator(f'[data-field="{key}"] input').first
            field.fill(model)
            field.blur()
        with page.expect_response(lambda r: r.request.method == "PATCH" and "/items/character_models/1" in r.url) as saved:
            page.keyboard.press("Control+s")
        assert saved.value.status == 200
        page.reload()
        for key in ("avatar", "portrait", "awake_avatar", "awake_portrait", "costume_avatar", "costume_portrait"):
            image = page.locator(f'[data-field="{key}"] img').first
            image.wait_for()
            page.wait_for_function("img => img.naturalWidth > 1", arg=image.element_handle())
            assert "system-large-contain" in image.get_attribute("src")
            expect(image).to_have_css("mix-blend-mode", "normal")
            expect(page.locator(f'[data-field="{key}"] .image-preview.disabled')).to_be_visible()
        for key, label in (("awake_avatar", "觉醒小头像"), ("awake_portrait", "觉醒立绘"),
                           ("costume_avatar", "换装小头像"), ("costume_portrait", "换装立绘")):
            expect(page.locator(f'[data-field="{key}"]')).to_contain_text(label)
        print("Native awakening images OK")
        verify_resources(page, url)
        page.goto(url + "/admin/content/story_schedule/101")
        title = page.locator('[data-field="payload"] input').first
        title.wait_for()
        page.wait_for_load_state("networkidle")
        assert page.get_by_text("edited line", exact=False).count() >= 1
        page.get_by_text("edited line", exact=False).first.click()
        line = page.locator(".v-drawer textarea").filter(visible=True).first
        line.fill("browser edited")
        page.locator(".v-drawer").get_by_role("button", name="Save", exact=True).last.click()
        page.get_by_text("browser edited", exact=False).first.wait_for()
        line.wait_for(state="hidden")
        print("Title before",title.input_value())
        assert title.input_value() == "edited story"
        for name in ("new story", "renamed"):
            title.fill(name)
            with page.expect_response(lambda r: r.request.method == "PATCH" and "/items/story_schedule/101" in r.url) as saved:
                page.keyboard.press("Control+s")
            assert saved.value.status == 200, saved.value.text()[:200]
            print("Saved keys", list(saved.value.request.post_data_json), saved.value.json()["data"]["payload"])
            assert saved.value.json()["data"]["payload"] == name
            assert saved.value.json()["data"]["lines"][0]["text"] == "browser edited"
            page.wait_for_load_state("networkidle")
            expect(title).to_have_value(name)
        page.reload()
        expect(title).to_have_value("renamed")
        page.get_by_text("browser edited", exact=False).first.wait_for()
        print("Form OK story_schedule")
        for path, values in (("characters/1", ["hero first", "hero second"]),
                             ("character_parameters/1", ["9007199254740995"]),
                             ("skill_type_labels/0", ["first label", "second label"]),
                             ("skills/2000", ["skill edit"]), ("specials/2002", ["special edit"]),
                             ("skill_effects/2000", ["56"]), ("special_effects/2002", ["3"])):
            page.goto(url + "/admin/content/" + path)
            key = {"characters/1":"name", "character_parameters/1":"em_hpmax"}.get(path)
            if key:
                field = page.locator(f'[data-field="{key}"] input').first
                field.wait_for()
                for other in {"model_id", "skill_1", "em_hpmax", "name"} - {key}:
                    expect(page.locator(f'[data-field="{other}"] input:not([readonly]):not([disabled])')).to_have_count(0)
            else:
                field = page.locator("input:not([disabled]):not([readonly])").filter(visible=True).first
                field.wait_for()
            page.wait_for_load_state("networkidle")
            for value in values:
                if key == "em_hpmax":
                    assert field.input_value() == "9007199254740994", field.input_value()
                if field.input_value() == value:
                    value = "55"
                before = atlas.versions(game)
                field.fill(value)
                with page.expect_response(lambda r: r.request.method == "PATCH" and "/items/" + path in r.url) as saved:
                    page.keyboard.press("Control+s")
                assert saved.value.status == 200, (path, saved.value.text())
                assert "_original" in saved.value.request.post_data_json
                page.wait_for_load_state("networkidle")
                if key:
                    assert before != atlas.versions(game)
                else:
                    assert before["detail"] != atlas.versions(game)["detail"]
                expect(field).to_have_value(value)
                if key:
                    page.reload()
                    expect(field).to_have_value(value)
                print("Form OK", path)
        page.goto(url + "/admin/content/characters/" + env["TEST_ONE_STAR"])
        expect(page.locator('[data-field="star_id"] .preview')).to_contain_text("★1")
        page.goto(url + "/admin/content/character_skills/1")
        slot = page.locator('[data-field="skill_1"] .preview')
        expect(slot).to_contain_text("2001")
        slot.click()
        row = page.locator("tbody tr:visible").filter(has_not_text="2001").first
        row.wait_for()
        chosen = row.locator("td").nth(1).inner_text().strip()
        assert chosen.isdigit(), row.inner_text()
        row.click()
        page.locator(".v-drawer").get_by_role("button", name="Save", exact=True).last.click()
        expect(slot).to_contain_text(chosen)
        expect(page.locator(".v-drawer:visible")).to_have_count(0)
        with page.expect_response(lambda r: r.request.method == "PATCH" and "/items/character_skills/1" in r.url) as saved:
            page.get_by_role("button", name="Save", exact=True).first.click()
        assert saved.value.status == 200, saved.value.text()
        assert str(saved.value.json()["data"]["skill_1"]) == chosen
        # Studio returns to the list on Save. Reopen this exact record.
        page.wait_for_url(url + "/admin/content/character_skills")
        page.goto(url + "/admin/content/character_skills/1")
        expect(slot).to_contain_text(chosen)
        print("Skill selection OK", chosen)
        verify_operations(browser, url, env)
        verify_player_form(browser, url, env, game)
        verify_pool_form(browser, url, env)
        browser.close()


def verify_operations(browser, url, env):
    from playwright.sync_api import expect
    page = browser.new_page()
    page.set_default_timeout(10000)
    errors = []
    page.on("pageerror", lambda error: errors.append(error.message))
    page.goto(url + "/admin/login")
    page.locator("input[type=email]").fill("staff1@example.org")
    page.locator("input[type=password]").fill(env["ADMIN_PASSWORD"])
    page.locator("input[type=password]").press("Enter")
    page.wait_for_url("**/content**")
    root = page.locator(".pz-ops")
    def open_form(table):
        page.goto(url + "/admin/content/" + table)
        page.wait_for_load_state("networkidle")
        expect(root.locator(".error")).to_have_count(0)
    def click(label):
        root.get_by_role("button", name=label, exact=True).first.click()
    def fill(field, value):
        if field in ("start_date", "end_date", "starts", "ends"):
            for segment, digits in zip(("year", "month", "day"), value.split("-")):
                part = root.locator(f'[data-field="{field}"] [data-reka-date-field-segment="{segment}"]').first
                part.click()
                part.press_sequentially(digits)
            root.locator(".op-tools").click(position={"x":2, "y":2})
            return
        control = root.locator(f'[data-field="{field}"] input').first
        control.fill(value)
        control.blur()
    def publish(route):
        with page.expect_response(lambda r:r.request.method=="POST" and "/pazuani/api/"+route in r.url) as result:
            click("保存修改")
        assert result.value.status == 200, result.value.text()[:180]
        expect(root.get_by_text("已保存",exact=True)).to_be_visible()
        return result.value.json()
    open_form("login_rewards")
    click("配置全月")
    root.locator('[data-field="kind"] .v-select').first.click()
    page.get_by_text("金币",exact=True).last.click()
    fill("amount","18")
    click("首项填充空白")
    result = publish("login-rewards")
    assert 28 <= len(result["rows"]) <= 31 and all(r=={"kind":"money","amount":18} for r in result["rows"])
    page.once("dialog",lambda d:d.accept())
    click("清空当月")
    assert not publish("login-rewards")["rows"]
    print("Calendar OK")
    open_form("chara_boost")
    root.locator("button").filter(has_text="#").first.click()
    fill("atk_rate","1.5")
    fill("start_date","2028-01-01")
    fill("end_date","2028-01-02")
    root.locator('[data-field="normal_stage"] .v-checkbox').first.click()
    boost = publish("chara-boost")["rows"][0]
    assert boost["start_date"] == 1830340800  # Studio 12.8 date picker defaults to 12:00 UTC.
    assert boost["normal_stage"] and boost["atk_rate"]==1.5
    assert boost["end_date"]-boost["start_date"]==86400
    click("移除")
    assert not publish("chara-boost")["rows"]
    print("Boost OK")
    open_form("gift_campaigns")
    click("+ 全员礼包")
    fill("title","Test")
    click("+ 金币")
    fill("amount","10")
    fill("starts","2028-01-01")
    fill("ends","2028-01-02")
    gift = publish("gifts")["rows"][0]
    assert gift["id"] and gift["title"]=="Test" and gift["rewards"][0]["amount"]==10
    click("移除")
    assert not publish("gifts")["rows"]
    assert not errors, errors
    print("Gifts OK")


def verify_workbench(page, url, game):
    from playwright.sync_api import expect
    from game import mail, player

    page.goto(url + "/admin/pazuani")
    root = page.locator(".pz-desk")
    expect(root.get_by_text("选择一名玩家")).to_be_visible()
    expect(root.locator("a")).to_have_count(0)
    for action in ("官方发信", "赠送道具", "修改昵称"):
        root.get_by_label("昵称或玩家 ID").fill("player-b")
        root.get_by_role("button", name="查找玩家").click()
        root.get_by_role("button", name="Original · 玩家 ID player-b").click()
        root.get_by_role("button", name=action).click()
        if action == "官方发信":
            root.get_by_label("邮件主题").fill("开服公告")
            root.get_by_label("正文").fill("欢迎回来")
        elif action == "赠送道具":
            root.locator("select").select_option("25")
            root.get_by_label("赠送数量").fill("2")
        else:
            root.get_by_label("新昵称").fill("青松")
        root.get_by_role("button", name="核对变更").click()
        expect(root.locator("strong")).to_contain_text(action)
        expect(root.locator("section h2").last).to_contain_text("player-b")
        with page.expect_response(lambda r: r.request.method == "POST" and "/pazuani/api/player-operation" in r.url) as sent:
            root.get_by_role("button", name="确认提交").click()
        assert sent.value.status == 200, sent.value.text()[:200]
        expect(root.get_by_role("status")).to_contain_text("player-b")
    assert [r["subject"] for r in mail.list_mail(game.db, "player-b", 1)["mailList"]] == ["开服公告"]
    assert [(r[0], r[1]) for r in player.items(game.db, "player-b")] == [(25, 2)]
    with core.read(game.db, InventoryTransaction) as tx:
        assert tx.account_display_name("player-b") == tx.home_settings("player-b")[0] == "青松"
        assert tx.home_settings("player-a")[0] == "Original"


def verify_player_form(browser, url, env, game):
    from playwright.sync_api import expect
    page = browser.new_page()
    page.set_default_timeout(10000)
    page.on("pageerror", lambda error: print("Player browser error", error.stack[:500]))
    page.goto(url + "/admin/login")
    page.locator("input[type=email]").fill("staff1@example.org")
    page.locator("input[type=password]").fill(env["ADMIN_PASSWORD"])
    page.locator("input[type=password]").press("Enter")
    page.wait_for_url("**/content**")
    verify_workbench(page, url, game)
    page.goto(url + "/admin/content/player_saves")
    root = page.locator(".pz-players")
    root.get_by_text("player-a", exact=False).first.click()
    title = root.locator('[data-field="display_name"] input').first
    expect(title).to_have_value("Original")
    title.fill("Changed")
    title.blur()
    with page.expect_response(lambda r: "/pazuani/api/player-section" in r.url) as saved:
        root.get_by_text("钱包和道具", exact=True).click()
    assert saved.value.status == 200, saved.value.text()[:200]
    money = root.locator('[data-field="money"] input').first
    expect(money).to_have_value("10")
    money.fill("15")
    money.blur()
    with page.expect_response(lambda r: r.request.method=="POST" and r.url.endswith("/api/player")) as paid:
        root.get_by_text("资料与进度", exact=True).click()
    assert paid.value.status == 200, paid.value.text()[:200]
    with core.transaction(game.db, InventoryTransaction, write=False) as tx:
        assert tuple(tx.wallet_balance("player-a")) == (15, 0)
        assert tuple(tx.wallet_balance("player-b")) == (10, 0)
    expect(title).to_have_value("Changed")
    root.locator("aside button").filter(has_text="player-b").click()
    expect(title).to_have_value("青松")
    title.fill("Conflict")
    title.blur()
    home_fixtures.save_settings(game.db, "player-b", "Other", dict(numeric_rules.load_home_menu(game.db)["initial_settings"]))
    with page.expect_response(lambda r: "/pazuani/api/player-section" in r.url) as conflict:
        root.locator("aside button").filter(has_text="player-a").click()
    assert conflict.value.status in (400, 409)
    expect(title).to_have_value("Conflict")
    expect(root.locator("h2")).to_have_text("player-b")
    page.once("dialog", lambda dialog: dialog.accept())
    root.get_by_text("重新读取", exact=True).click()
    expect(title).to_have_value("Other")
    for label, route in [("武将库存", "player-instances"), ("编队", "player-formation"),
                         ("教程", "player-tutorial"), ("邮件", "player"), ("好友", "friends")]:
        with page.expect_response(lambda r: "/pazuani/api/" + route + "?" in r.url) as detail:
            root.get_by_text(label, exact=True).click()
        assert detail.value.status == 200, (label, detail.value.text()[:180])
        expect(root.locator("fieldset")).to_be_enabled()
        expect(root.locator(".error")).to_have_count(0)
    print("Player form OK")


def verify_pool_form(browser, url, env):
    from playwright.sync_api import expect
    page = browser.new_page()
    page.set_default_timeout(10000)
    page.on("pageerror", lambda error: print("Pool browser error", error.stack[:500]))
    page.goto(url + "/admin/login")
    page.locator("input[type=email]").fill("staff1@example.org")
    page.locator("input[type=password]").fill(env["ADMIN_PASSWORD"])
    page.locator("input[type=password]").press("Enter")
    page.wait_for_url("**/content**")
    page.goto(url + "/admin/content/draw_pool_config/stepup5")
    page.wait_for_load_state("networkidle")
    page.locator('[data-field="enabled"] .v-select').first.click()
    page.get_by_text("启用", exact=True).last.click()
    page.locator(".pz-roster button").first.click()
    weight = page.locator(".pz-roster input[type=number]").first
    weight.fill("9")
    title = page.locator('[data-field="title"] input').first
    title.fill("Spring")
    with page.expect_response(lambda r:r.request.method=="PATCH" and "/items/draw_pool_config/" in r.url) as saved:
        page.keyboard.press("Control+s")
    assert saved.value.json()["data"]["enabled"] == 1, saved.value.text()[:300]
    assert saved.value.status == 200 and saved.value.json()["data"]["entries"][0]["weight"] == 9
    page.reload()
    expect(title).to_have_value("Spring")
    expect(weight).to_have_value("9")
    print("Pool form OK")
    page.goto(url + "/admin/content/draw_pool_config/+")
    page.wait_for_load_state("networkidle")
    assert not page.locator(".pz-roster").count()
    page.locator('[data-field="kind"] .v-select').first.click()
    page.get_by_text("独立特赏",exact=False).last.click()
    title.fill("New step")
    title.blur()
    expect(page.locator('[data-field="kind"] input').first).to_have_value("独立特赏（自动分配编号）")
    expect(title).to_have_value("New step")
    with page.expect_response(lambda r:r.request.method=="POST" and "/items/draw_pool_config" in r.url) as created:
        page.get_by_role("button", name="Save", exact=True).first.click()
    print("Pool create",created.value.status,created.value.text()[:250])
    assert created.value.status == 200 and created.value.json()["data"]["kind"] == "stepup6"
    page.goto(url + "/admin/content/draw_pool_config/stepup6")
    page.locator(".pz-roster").wait_for()
    page.wait_for_load_state("networkidle")
    page.locator('button:has([data-icon="delete"])').first.click()
    with page.expect_response(lambda r: r.request.method == "DELETE" and "/items/draw_pool_config/stepup6" in r.url) as deleted:
        page.get_by_role("button",name="Delete",exact=True).last.click()
    assert deleted.value.status == 204, deleted.value.text()[:200]
    print("Pool deletion OK")


if __name__ == "__main__":
    with studio() as args:
        verify(*args)
        verify_forms(*args)
