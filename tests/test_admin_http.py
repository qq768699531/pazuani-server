import io
import json
import tempfile
import threading
import unittest
import struct

from tests import inventory_fixtures, mail_fixtures, player_fixtures
from tests.mysql_instance import seed_db, test_db
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from game import account_deletion, character_collection
from admin import routes as admin
from resources import preview as admin_preview
from game import character_definitions
from game import character_inventory
from database import core
from database.activities import Activities
from database.mysql_store import Session
import database
import game.player
from game import gacha
from host import launcher as main
from .isolated_server import endpoint
from game import mail
from game import preferences
from client import service
from game import wallet
from resources.resource_catalog import load_runtime_catalog
from . import fixtures


class AdminHttpTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        path = test_db(self.directory.name)
        player_fixtures.create_save(path, "player-1", 1)
        player_fixtures.create_save(path, "player-2", 2)
        player_fixtures.put_item(path, "player-1", 707, 3, 0, "Item", "", 0, 0)
        self.server = SimpleNamespace(
            db=path, server_address=("0.0.0.0", 53184), game_endpoint=endpoint(53184, "192.168.1.2", "192.168.1.0/24"),
            admin_lock=threading.Lock(), preview_lock=threading.Lock(), character_catalog=character_definitions.load(path),
            resource_catalog=SimpleNamespace(configured=False, files={}, manifests={}), preview_metadata=None, preview_atlas_root=None,
            preview_catalog=SimpleNamespace(configured=False),
        )

    def request(self, method, path, body=b"", host="192.168.1.2:53184",
                origin=None, content_type="application/json", local="192.168.1.2",
                client="192.168.1.3", extra_headers=()):
        handler = object.__new__(main.ServerHandler)
        handler.server, handler.path, handler.command = self.server, path, method
        handler.client_address = (client, 12345)
        handler.connection = SimpleNamespace(getsockname=lambda: (local, 53184))
        handler.headers = Message()
        handler.headers["Host"] = host
        if origin is not None:
            handler.headers["Origin"] = origin
        if method == "POST":
            handler.headers["Content-Type"] = content_type
            handler.headers["Content-Length"] = str(len(body))
        for key, value in extra_headers:
            handler.headers[key] = value
        handler.rfile, handler.wfile = io.BytesIO(body), io.BytesIO()
        handler.send_response, handler.send_header, handler.end_headers = mock.Mock(), mock.Mock(), mock.Mock()
        handler.request_handler, handler.error_reason = "unmatched", None
        getattr(handler, "do_" + method)()
        return handler.send_response.call_args.args[0], handler.wfile.getvalue(), handler

    def catalog_files(self, color="red"):
        from PIL import Image
        from hashlib import sha256
        from admin.catalog_files import CatalogFiles, thumb_version
        from tools.render_avatars import file_id

        root = Path(self.directory.name)
        self.server.character_catalog = {1: self.server.character_catalog[1]}
        model = self.server.character_catalog[1]["model_id"]
        buffer = io.BytesIO()
        Image.new("RGBA", (128, 128), color).save(buffer, "PNG")
        data = buffer.getvalue()
        digest = sha256(data).hexdigest()
        entry = {}
        for kind in ("avatar", "portrait"):
            name = file_id(model, kind) + "-" + digest + ".png"
            (root / name).write_bytes(data)
            entry[kind] = name
        pool = mock.MagicMock()
        self.image_cursor = mock.Mock()
        self.image_cursor.fetchall.return_value = [(1, model, entry["avatar"], entry["portrait"])]
        connection = mock.Mock()
        connection.cursor.return_value = self.image_cursor
        pool.connection.return_value.__enter__.return_value = Session(connection)
        self.server.catalog_files = CatalogFiles(mock.Mock(mysql=pool), root)
        entry["version"] = thumb_version(entry["avatar"])
        return entry, data

    def test_public_thumbnails_follow_library_versions_and_visibility(self):
        from admin.catalog_files import _thumbnail
        _thumbnail.cache_clear()
        entry, png = self.catalog_files()
        self.server.admin_gateway = "a" * 64

        def get(path, *extra):
            return self.request("GET", path, extra_headers=[("X-Pazuani-Gateway", "a" * 64), *extra])

        url = "/admin/catalog/1/avatar?thumb=" + entry["version"]
        with mock.patch.object(admin_preview, "character_image", side_effect=AssertionError):
            page = get("/admin/")[1]
            self.assertIn(b'fetchpriority="high"', page)
            self.assertIn(url.replace("/admin/", "/pazuani/").encode(), page)
            self.assertEqual(_thumbnail.cache_info().misses, 0)
            code, data, handler = get(url)
            self.assertEqual(code, 200)
            self.assertEqual(data[8:12], b"WEBP")
            headers = dict(call.args for call in handler.send_header.call_args_list)
            self.assertEqual(headers["Content-Type"], "image/webp")
            self.assertIn("immutable", headers["Cache-Control"])
            self.assertEqual(get(url, ("If-None-Match", headers["ETag"]))[:2], (304, b""))
            self.assertEqual(_thumbnail.cache_info().misses, 1)
            self.assertEqual(_thumbnail.cache_info().hits, 1)
            self.assertEqual(get("/admin/catalog/1/portrait")[1], png)
            self.image_cursor.execute.assert_called_once()
            self.assertFalse(list(Path(self.directory.name).glob("*.webp")))
            self.assertEqual(get(url + "&file=other")[0], 400)
            self.assertEqual(get(url.replace("avatar", "portrait"))[0], 400)
            changed, _ = self.catalog_files("blue")
            self.assertIn(changed["version"].encode(), get("/admin/")[1])
            _, updated, handler = get(url)
            self.assertNotEqual(updated, data)
            self.assertNotIn("immutable", dict(call.args for call in handler.send_header.call_args_list)["Cache-Control"])
            self.server.character_catalog[1]["resource_only"] = True
            self.assertEqual(get(url)[0], 404)
            self.assertEqual(get("/admin/catalog/1/portrait")[0], 404)

    def test_private_gateway_and_public_projection(self):
        self.catalog_files()
        self.server.admin_gateway = ""
        path = "/admin/api/public-catalog"
        self.assertEqual(self.request("GET", path)[0], 403)
        self.server.admin_gateway = "a" * 64
        header = [("X-Pazuani-Gateway", self.server.admin_gateway)]
        self.assertEqual(self.request("GET", "/admin/api/players")[0], 403)
        self.assertEqual(self.request("GET", path, extra_headers=header * 2)[0], 403)
        code, data, _ = self.request("GET", path, extra_headers=header)
        self.assertEqual(code, 200, data[:200])
        self.assertEqual(set(json.loads(data)["items"][0]),
                         {"id", "number", "name", "stars", "avatar", "portrait"})

    def test_gift_config_revision_and_recreation(self):
        path = "/admin/api/gifts"
        def save(rows, version, expected=200):
            body = json.dumps(dict(rows=rows, materials=[], expected=version)).encode()
            code, data, _ = self.request("POST", path, body, origin="http://192.168.1.2:53184")
            self.assertEqual(code, expected, data[:200])
            return json.loads(data)
        initial = json.loads(self.request("GET", path)[1])
        self.assertFalse(initial["rows"])
        row = dict(id="", kind="all", title="礼", msg="", starts=0, ends=2, days=0,
                   rewards=[dict(kind="money", amount=8, id=0, level=0)])
        saved = save([row], initial["revision"])
        self.assertTrue(saved["rows"][0]["id"])
        save([], initial["revision"], 409)
        cleared = save([], saved["revision"])
        save(saved["rows"], cleared["revision"], 400)
        new = save([row], cleared["revision"])
        self.assertNotEqual(new["rows"][0]["id"], saved["rows"][0]["id"])

    def test_login_reward_month_is_atomic_and_revision_checked(self):
        path = "/admin/api/login-rewards"
        def get():
            status, data, _ = self.request("GET", path + "?month=2028-02")
            self.assertEqual(status, 200)
            return json.loads(data)
        def post(rows, revision="", status=200):
            body = json.dumps(dict(month="2028-02", rows=rows, expected=revision)).encode()
            code, data, _ = self.request("POST", path, body, origin="http://192.168.1.2:53184")
            self.assertEqual(code, status, data[:200])
            return json.loads(data)
        empty = get()
        self.assertEqual(empty["rows"], [])
        rows = [dict(kind="friend", amount=1)] * 29
        post(rows[:-1], status=400)
        post(rows[:-1]+[dict(kind="money", amount=True)], status=400)
        post(rows[:-1]+[dict(kind="character", amount=1)], status=400)
        self.assertEqual(get(), empty)
        saved = post(rows)
        self.assertEqual(saved["rows"], rows)
        post([], status=409)
        self.assertEqual(get(), saved)
        self.assertEqual(post([], saved["revision"]), empty)

    def test_character_boost_schedule_revision_and_validation(self):
        path = "/admin/api/chara-boost"

        def get():
            status, data, _ = self.request("GET", path)
            self.assertEqual(status, 200)
            return json.loads(data)

        def save(rows, revision, status=200):
            body = json.dumps(dict(rows=rows, expected=revision)).encode()
            code, data, _ = self.request("POST", path, body, origin="http://192.168.1.2:53184")
            self.assertEqual(code, status, data[:200])
            return json.loads(data)

        initial = get()
        self.assertEqual(initial["rows"], [])
        self.assertEqual(self.request("GET", path + "?user=1")[0], 400)
        self.assertEqual(self.request("POST", path, b"{}", origin="https://example.org")[0], 403)
        self.assertIs(type(initial["now"]), int)
        hero = initial["characters"][0]
        self.assertEqual(hero["name"], self.server.character_catalog[hero["id"]]["name"])
        first = dict(chara_id=hero["id"], start_date=100, end_date=200, atk_rate=1.5,
                     normal_stage=True, bigboss_stage=False, survival_stage=False, tough_enemy_stage=False)
        second = dict(first, start_date=200, end_date=300, normal_stage=False, bigboss_stage=True)
        saved = save([second, first], initial["revision"])
        self.assertEqual(saved["rows"], [first, second])
        self.assertNotEqual(saved["revision"], initial["revision"])
        save([], initial["revision"], 409)
        for changes in (dict(chara_id=True), dict(chara_id=2147483647), dict(atk_rate=1),
                        dict(atk_rate=1e100), dict(atk_rate="2"), dict(start_date=-1),
                        dict(start_date=100), dict(start_date=300), dict(end_date=2**31),
                        dict(normal_stage=1), dict(bigboss_stage=False), dict(medal=True)):
            with self.subTest(changes=changes):
                save([first, dict(second, **changes)], saved["revision"], 400)
        self.assertEqual(get()["rows"], [first, second])
        edited = save([dict(first, atk_rate=2)], saved["revision"])
        self.assertEqual(get()["rows"], [dict(first, atk_rate=2)])
        save([], edited["revision"])
        self.assertEqual(get()["rows"], [])

    def test_story_storage_rejects_same_revision_twice(self):
        from database import story_store
        from game import story_progress
        db = self.server.db
        snapshot = story_progress.catalog(db)
        original = snapshot.edits
        revision = original["revision"]
        story_progress.save(db, snapshot, revision)
        with self.assertRaisesRegex(ValueError, "剧情已被"):
            story_progress.save(db, snapshot, revision)
        self.assertEqual(story_store.edits(db), dict(original, revision=revision + 1))

    def test_story_atlas_is_read_only(self):
        from game import story_progress
        path = "/admin/api/stories"
        with mock.patch.object(story_progress, "catalog", wraps=story_progress.catalog) as load:
            status, body, _ = self.request("GET", path)
            load.assert_called_once_with(self.server.db)
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(len(data["items"]), 75)
        self.assertEqual(data["items"][0]["id"], 101)
        self.assertEqual(data["items"][5]["stages"][0]["requires"], [[105, 1]])
        self.assertIn("error", data["items"][0])
        self.assertEqual(data["actors"]["6140"]["model_id"], 4710)
        self.assertEqual(self.request("GET", path + "?user=1")[0], 400)
        self.assertEqual(self.request("GET", path, origin="https://example.org")[0], 403)
        self.assertEqual(game.player.played_story_events(self.server.db, "player-1"), [])

    def test_story_updates_validate_dependencies_and_revision(self):
        from game import story_progress
        path = "/admin/api/stories"

        def update(event, requires, expected):
            body = dict(event=event, stages=[dict(part=event, name="新章", requires=requires)],
                        expected=expected, actors={}, dialogue={})
            return self.request("POST", path, json.dumps(body).encode(), origin="http://192.168.1.2:53184")[0]

        self.assertEqual(update(101, [[102, 1]], 0), 400)
        self.assertEqual(update(102, [[102, 1]], 0), 400)
        self.assertEqual(update(102, [[101, 2]], 0), 400)
        self.assertEqual(update(102, [], 0), 400)
        self.assertEqual(update(102, [[101, 1]], 0), 200)
        self.assertEqual(update(102, [[101, 1]], 0), 400)
        rows = story_progress.parts(self.server.db)
        self.assertEqual(rows[102]["requires"], [[101, 1]])
        self.assertEqual(rows[102]["stage_info"]["stage_name"], "新章")
        self.assertEqual(rows[102]["area_info"]["area_name"], "新章")
        titles = json.loads(self.request("GET", "/admin/api/story-titles")[1])["titles"]
        self.assertEqual(titles["102"], "新章")
        from tools import story_data
        self.assertEqual(story_data.SEQUENCE[102]["requires"], [[101, 1]])
        self.assertEqual(update(101, [[102, 1]], 1), 400)

    def test_story_editor_cannot_rename_actors(self):
        from game import story_progress
        path = "/admin/api/stories"
        actor = dict(name="changed", model_id=514, star_id=4)
        body = dict(event=101, expected=0, stages=[], actors={"475": actor}, dialogue={})
        result = self.request("POST", path, json.dumps(body).encode(), origin="http://192.168.1.2:53184")
        self.assertEqual(result[0], 400)
        from database import story_store
        _, actors, changes = story_store.snapshot(self.server.db)
        self.assertEqual(changes["revision"], 0)
        changes["actors"]["475"] = actor
        _, overrides = story_progress.apply_edits({}, actors, changes)
        self.assertEqual(overrides[475]["name"], "牛若丸")

    def test_story_timeline(self):
        xml = """<root><TotalFrame>5</TotalFrame>
        <MessageFile>Assets/Event/Event_000100/Event_000101.txt</MessageFile>
        <Element Type="0"><ID>475</ID></Element>
        <Element><KeyFrame Type="4"><Key Frame="3"><Value>1</Value></Key>
        <Key Frame="1"><Value>0</Value></Key><Key Frame="5"><Value>20</Value></Key></KeyFrame>
        <KeyFrame Type="10"><Key Frame="1"><Value>0</Value></Key>
        <Key Frame="3"><Value>475</Value></Key></KeyFrame>
        <KeyFrame Type="17"><Key Frame="1"><Value>？？？</Value></Key></KeyFrame></Element></root>"""
        row = admin.stories.parse(xml, "first\\nline\nsecond", 101)
        self.assertEqual(row["actors"], [475])
        self.assertEqual([line["text"] for line in row["dialogue"]], ["first\nline", "second"])
        self.assertEqual(row["dialogue"][0]["label"], "？？？")
        self.assertEqual(row["dialogue"][1]["speaker"], 475)

    def test_edit_event_timeline(self):
        from admin import story_timeline as timeline
        xml = """<root><TotalFrame>6</TotalFrame><MessageFile>Event_000101.txt</MessageFile>
        <Element Type="2"><Text/><StartFrame>0</StartFrame><EndFrame>5</EndFrame><ID>0</ID></Element>
        <Element Type="1"><Text>街</Text><StartFrame>0</StartFrame><EndFrame>6</EndFrame><ID>132</ID>
        <KeyFrame Type="18"><Key Frame="3"><Value>133</Value></Key></KeyFrame></Element></root>"""
        line = dict(frame=4, speaker=475, style=2, label="甲&乙", text="一\n二")
        script = dict(frames=6, layers=timeline.read_layers(timeline.ET.fromstring(xml)),
                      lines=[line, dict(line, frame=1, text="先")])
        result = timeline.compile_script(xml, script)
        parsed = admin.stories._read_script(101, **result)
        self.assertEqual(parsed["dialogue"], [dict(line, frame=1, text="先", line=1), dict(line, line=2)])
        self.assertEqual(parsed["layers"], script["layers"])
        script["lines"].append(line)
        with self.assertRaises(ValueError):
            timeline.compile_script(xml, script)
        script["lines"].clear()
        result = timeline.compile_script(xml, script)
        self.assertEqual(admin.stories._read_script(101, **result)["dialogue"], [])
        script["layers"][1]["keys"][0]["value"] = "bad"
        with self.assertRaises(ValueError):
            timeline.compile_script(xml, script)

    def test_list_options_before_pagination(self):
        def get(query):
            status, body, _ = self.request("GET", "/admin/api/" + query)
            self.assertEqual(status, 200, body[:200])
            return json.loads(body)

        first = get("characters?sort=id&desc=1&page_size=1")
        row, = first["characters"]
        second = get("characters?sort=id&desc=1&page_size=1&page=2")
        self.assertGreater(row["id"], second["characters"][0]["id"])
        query = f"characters?attribute={row['attribute']}&star_level={row['star_level']}"
        result = get(query + "&sort=star_level")
        self.assertGreater(result["total"], 0)
        self.assertLess(result["total"], first["total"])
        for found in result["characters"]:
            self.assertEqual((found["attribute"], found["star_level"]), (row["attribute"], row["star_level"]))
        self.assertEqual(get(query + "&sort=id&desc=1")["characters"][0], row)
        low = second["characters"][0]["id"]
        bounds = f"characters?id_min={low}&id_max={row['id']}&page_size=1"
        self.assertEqual(get(bounds)["total"], 2)
        self.assertEqual(get(bounds + "&page=2")["characters"], [row])
        number = row["collection_no"]
        exact = query + f"&collection_no_min={number}&collection_no_max={number}"
        self.assertEqual(get(exact)["characters"], [row])
        self.assertEqual(get(exact + f"&id_max={low}")["total"], 0)
        self.assertEqual(get(f"characters?id_min={row['id']}")["total"], 1)
        self.assertEqual(get("players?character_id_min=2")["players"][0]["user_id"], "player-2")
        players = get("players?search=player&sort=character_id&desc=1&page_size=1")
        self.assertEqual(players["players"][0]["user_id"], "player-2")
        self.assertEqual(get("players?character_id=1")["total"], 1)
        models = get("atlas?kind=models&images=0&sort=id&desc=1&page_size=2")
        self.assertGreater(models["items"][0]["id"], models["items"][1]["id"])
        model = models["items"][0]
        self.assertEqual(get(f"atlas?kind=models&id_min={model['id']}&id_max={model['id']}")["items"], [model])
        self.assertEqual(get("atlas?kind=models&links_max=0")["total"], 0)
        for invalid in ("characters?id_min=3&id_max=2", "characters?collection_no_max=2147483648",
                        "characters?id_min=-1", "characters?id_max=2.5", "characters?id_min=1&id_min=2",
                        "players?character_id_min=2&character_id_max=0", "atlas?kind=models&links_min=-1",
                        "characters?sort=unknown", "characters?star_level=8", "characters?attribute=5",
                        "players?desc=1", "players?character_id=-1", "atlas?kind=models&sort=name&desc=2"):
            self.assertEqual(self.request("GET", "/admin/api/" + invalid)[0], 400)

    def test_catalog_edit_matches_restart_and_conflict_keeps_snapshot(self):
        from admin import atlas
        from game import definition_edits as definitions
        server = self.server
        server.resource_catalog.complete_models = {1, 300001}
        original = server.character_catalog
        detail = definitions.character_detail(server.db, 1)
        change = dict(id=1, expected=detail["revision"], name="Updated")
        current, _ = atlas.edit(server, definitions.update_characters, [change])
        self.assertIsNot(original, current)
        self.assertEqual(current[1]["name"], "Updated")
        self.assertIsNone(current[1].get("costume_model_id"))
        self.assertEqual(gacha.pool_ids(current), [1])
        with self.assertRaises(ValueError):
            atlas.edit(server, definitions.update_characters, [change])
        self.assertIs(server.character_catalog, current)
        server.character_catalog = character_collection.project(character_definitions.load(server.db), server.resource_catalog)
        self.assertEqual(current, server.character_catalog)

    def test_native_form_links_only_configured_awakening_and_costume_models(self):
        from admin import atlas

        self.server.resource_catalog.complete_models = {1, 2, 3, 300001}
        self.server.character_catalog[2]["model_id"] = 300001
        self.server.character_catalog = character_collection.project(self.server.character_catalog, self.server.resource_catalog)
        self.assertIn(2, atlas.excluded(self.server))
        self.assertEqual(self.request("GET", "/admin/api/characters/2")[0], 404)
        self.assertIsNone(self.server.character_catalog[1].get("costume_model_id"))

        def form():
            return json.loads(self.request("GET", "/admin/api/character-form/1")[1])

        def save(status, **changes):
            body = json.dumps(dict(id=1, expected=form()["form_revision"], changes=changes)).encode()
            code, raw, _ = self.request("POST", "/admin/api/characters", body, origin="http://192.168.1.2:53184")
            self.assertEqual(code, status, raw)

        save(400, awake_model_id="4")
        save(400, costume_model_id="4")
        save(200, awake_model_id="2", costume_model_id="3")
        current = form()
        self.assertEqual((current["awake_model_id"], current["costume_model_id"]), ("2", "3"))
        detail = json.loads(self.request("GET", "/admin/api/characters/1")[1])
        self.assertEqual((detail["awake_model_id"], detail["costume_model_id"]), (2, 3))
        for key, usage in ((2, "觉醒模型"), (3, "换装模型")):
            model = atlas.view(self.server, f"kind=models&id_min={key}&id_max={key}")["items"][0]
            self.assertEqual([link["usage"] for link in model["links"] if link["id"] == 1], [usage])
        save(200, costume_model_id=None)
        self.assertIsNone(form()["costume_model_id"])
        self.assertEqual(self.server.character_catalog[1]["awake_model_id"], 2)
        self.assertIsNone(self.server.character_catalog[1].get("costume_model_id"))

    def test_model_library_is_read_only_and_has_no_monster_catalog(self):
        endpoint = "/admin/api/atlas"
        for query in ("kind=monsters", "kind=models&filter=archived"):
            self.assertEqual(self.request("GET", endpoint + "?" + query)[0], 400)
        for op in ("transfer", "archive", "restore", "create", "update", "delete"):
            body = json.dumps(dict(operation=op, item={}, expected="")).encode()
            self.assertEqual(self.request("POST", endpoint, body, origin="http://192.168.1.2:53184")[0], 404)

    def test_completed_portrait_is_a_character_and_respects_discovery(self):
        from resources.resource_catalog import ROOT_PATH

        def get(query):
            status, raw, _ = self.request("GET", "/admin/api/atlas?" + query)
            self.assertEqual(status, 200, raw)
            return json.loads(raw)

        prefix = ROOT_PATH + "/Android/UI/"
        files = {prefix + name + ".assetbundle": None for name in (
            "img_character/texture_char/No_1", "img_character_s/texture_char_s/S_No_1",
            "img_character/texture_char/No_2", "img_character/texture_char/No_100138")}
        self.server.resource_catalog = self.server.preview_catalog = SimpleNamespace(
            configured=True, complete_models={1}, files=files, manifests={})
        self.server.character_catalog = character_collection.project(self.server.character_catalog, self.server.resource_catalog)
        choices = json.loads(self.request("GET", "/admin/api/resources?kind=model&q=2")[1])
        self.assertFalse(next(r for r in choices["items"] if r["id"] == 2)["selectable"])
        portraits = json.loads(self.request("GET", "/admin/api/resources?kind=portrait&q=2")[1])
        self.assertEqual(portraits["items"], [{"id": 2, "images": ["portrait"], "selectable": True}])
        models = get("kind=models")["items"]
        self.assertEqual(get("kind=models&page_size=1&page=2")["items"], models[1:2])
        self.assertEqual(get(f"kind=models&page_size=1&focus={models[1]['id']}")["page"], 2)
        for route in ("characters", "players", "atlas?kind=models"):
            url = "/admin/api/" + route + ("&" if "?" in route else "?") + "page_size="
            self.assertEqual(json.loads(self.request("GET", url + "7")[1])["page_size"], 7)
            for invalid in ("0", "201", "abc", "2&page_size=3"):
                self.assertEqual(self.request("GET", url + invalid)[0], 400)
        model = get("kind=models&filter=pending&search=100138")
        self.assertEqual(model["items"][0]["images"], ["portrait"])
        self.assertEqual(gacha.pool_ids(self.server.character_catalog), [1])
        entries = character_collection.from_ids({2}, {1, 2}, self.server.character_catalog)
        self.assertEqual([c["param"]["em_id"] for c in entries], [1])
        listed = json.loads(self.request("GET", "/admin/api/characters?page=1")[1])
        self.assertEqual(listed["total"], 1)
        self.assertFalse(model["items"][0]["generated_avatar"])
        self.assertEqual(get("kind=models&filter=generated")["items"], [])
        fixtures.open_pool(self.server.db, "friend", [100138])
        config = json.loads(self.request("GET", "/admin/api/gacha-config")[1])
        self.assertTrue(config["empty"])
        self.assertFalse(config["values"]["enabled"])

        files[prefix + "img_character_s/texture_char_s/S_No_100138.assetbundle"] = None
        self.server.resource_catalog.complete_models.add(100138)
        self.server.resource_catalog.generated_avatars = {100138}
        self.server.character_catalog = character_collection.project(self.server.character_catalog, self.server.resource_catalog)
        linked, = get("kind=models&filter=generated")["items"]
        self.assertTrue(linked["generated_avatar"])
        self.assertFalse(linked["pending"])
        self.assertEqual(linked["images"], ["avatar", "portrait"])
        self.assertEqual(linked["characters"][0]["id"], 100138)
        self.assertTrue(linked["characters"][0]["playable"])
        self.assertEqual(get("kind=models&filter=pending&search=100138")["total"], 0)
        self.assertEqual(set(gacha.pool_ids(self.server.character_catalog)), {1, 100138})
        self.assertFalse(json.loads(self.request("GET", "/admin/api/gacha-config")[1])["empty"])
        self.assertEqual(character_collection.from_ids(set(), set(), self.server.character_catalog), [])
        entry, = character_collection.from_ids(set(), {100138}, self.server.character_catalog)
        self.assertEqual(entry["param"]["em_id"], 100138)
        self.assertEqual(entry["collection_no"], self.server.character_catalog[100138]["collection_no"])
        self.assertTrue(entry["find_flag"])
        self.assertFalse(entry["got_flag"])
        listed = json.loads(self.request("GET", "/admin/api/characters?focus=100138")[1])
        self.assertEqual({row["id"] for row in listed["characters"]}, {1, 100138})

        origin = "http://192.168.1.2:53184"
        self.assertEqual(self.request("POST", "/admin/api/bundle-editor", b"{}", origin=origin)[0], 404)
        self.assertEqual(get("kind=models&filter=generated")["items"], [linked])

    def test_identity_lookup_matches_catalog_search(self):
        def lookup(**payload):
            code, body, _ = self.request("POST", "/admin/api/character-identities", json.dumps(payload).encode(),
                                         origin="http://192.168.1.2:53184")
            self.assertEqual(code, 200)
            return json.loads(body)["identities"]

        rows = lookup(ids=[1, 2])
        self.assertEqual({row["id"] for row in rows}, {1, 2})
        for row in rows:
            for term in (row["name"], str(row["collection_no"]), str(row["id"])):
                self.assertIn(row, lookup(search=term))

    def test_item_master_override_and_type_conflict(self):
        path = "/admin/api/items"
        db = self.server.db

        def save(values, expected=None):
            body = json.dumps(dict(item_id=707, values=values, expected=expected)).encode()
            return self.request("POST", path, body, origin="http://192.168.1.2:53184")[0]

        values = dict(use_item_id=0, name="Potion", txt="Heal", ctgry_id=1, icon_id=45)
        self.assertEqual(save(dict(values, icon_id=True)), 400)
        self.assertEqual(save(values), 404)
        with database.core.connect(db) as connection, connection:
            connection.execute("INSERT INTO item_master (item_id,use_item_id,name,txt,ctgry_id,icon_id) "
                               "VALUES (707,0,'Old','',1,45)")
        def selected():
            return next(r for r in json.loads(self.request("GET", path)[1])["items"] if r["item_id"] == 707)

        original = selected()
        self.assertEqual(save(values, original["revision"]), 200)
        self.assertEqual(save(values, original["values"]), 400)
        self.assertEqual(save(values, values), 200)
        for invalid in (dict(name=" "), dict(name="字"*129), dict(txt="x"*2049),
                        dict(txt="\0"), dict(ctgry_id=2**31)):
            self.assertEqual(save(dict(values, **invalid), values), 400)
        self.assertEqual(save(values), 400)
        row = selected()
        self.assertEqual(row["values"], values)
        self.assertEqual(game.player.items(db, "player-1"), [(707, 3, 0, "Potion", "Heal", 1, 45)])
        self.assertEqual(game.player.item_parameters(db, "player-2", 707), (0, "Potion", "Heal", 1, 45))
        self.assertEqual(game.player.items(db, "player-2"), [])
        self.assertEqual(save(dict(values, use_item_id=1), row["revision"]), 400)
        self.assertEqual(selected(), row)
        self.assertEqual(game.player.item_parameters(db, "player-1", 707), (0, "Potion", "Heal", 1, 45))
        self.assertEqual(save(None, row["revision"]), 400)
        row = selected()
        self.assertEqual(save(None, row["revision"]), 400)
        self.assertEqual(selected(), row)
        self.assertEqual(game.player.items(db, "player-1"), [(707, 3, 0, "Potion", "Heal", 1, 45)])

    def test_friend_admin_is_read_only(self):
        path = "/admin/api/friends"
        one, two = "player-1", "player-2"
        with core.transaction(self.server.db, Activities) as tx:
            for user in (one, two):
                tx.initialize_commander_experience(user, 0)

        def read(user):
            code, raw, _ = self.request("GET", path + "?id=" + user)
            self.assertEqual(code, 200)
            return json.loads(raw)

        def change(user, target, action, expected=None):
            body = json.dumps(dict(user_id=user, target=target, action=action,
                                   expected=expected or read(user)["revision"])).encode()
            return self.request("POST", path, body, origin="http://192.168.1.2:53184")[0]

        before = read(two)
        for action in ("request", "approve", "reject", "cancel", "remove"):
            self.assertEqual(change(one, two, action), 404)
        self.assertEqual(read(two), before)
        self.assertEqual(read(two)["friends"], [])


    def test_create_edit_and_remove_gacha_kinds(self):
        kinds = "/admin/api/gacha-kinds"
        config = "/admin/api/gacha-config"
        pools = "/admin/api/gacha-pools"

        def read(url):
            status, body, _ = self.request("GET", url)
            self.assertEqual(status, 200)
            return json.loads(body)

        def post(url, **payload):
            status, body, _ = self.request("POST", url, json.dumps(payload).encode(),
                                           origin="http://192.168.1.2:53184")
            self.assertEqual(status, 200)
            return json.loads(body)

        def titles():
            return {row["kind"]: row["title"] for row in read(kinds)["kinds"]}

        def enabled(kind):
            return next(row["enabled"] for row in read(kinds)["kinds"] if row["kind"] == kind)

        initial = titles()
        gold = read(config + "?kind=gold")
        self.assertEqual(gold["cost"], "金卷 ×1")
        self.assertEqual(gold["values"]["daily_free"], 0)
        changed = post(config, kind="gold", changes={"daily_free": 2}, expected=gold["revision"])
        self.assertEqual(changed["values"]["daily_free"], 2)
        self.assertEqual(next(r["cost"] for r in read(kinds)["kinds"] if r["kind"] == "gold"), "金卷 ×1")
        self.assertEqual(post(kinds, kind="stepup", title="Festival"), {"kind": "stepup4", "title": "Festival"})
        self.assertEqual(titles(), dict(initial, stepup4="Festival"))
        self.assertFalse(enabled("stepup4"))
        query = "?kind=stepup4"
        current = read(pools + query)
        self.assertEqual(current["entries"], [])
        entries = [{"id": current["characters"][0]["id"], "weight": 7}]
        post(pools, kind="stepup4", entries=entries, revision=current["revision"])
        settings = read(config + query)
        post(config, kind="stepup4", expected=settings["revision"], changes={"title": "Spring", "enabled": True})
        self.assertEqual(titles()["stepup4"], "Spring")
        self.assertEqual(read(pools + query)["entries"], entries)
        self.assertTrue(read(config + query)["values"]["enabled"])
        self.assertTrue(enabled("stepup4"))
        settings = read(config + query)
        post(config, kind="stepup4", expected=settings["revision"],
             changes={"starts_at": settings["server_time"] + 3600})
        self.assertTrue(enabled("stepup4"))
        post(pools, kind="stepup4", entries=[], revision=read(pools + query)["revision"])
        self.assertFalse(enabled("stepup4"))
        self.assertEqual(post(kinds, delete="stepup4"), {"deleted": "stepup4"})
        self.assertEqual(titles(), initial)
        self.assertEqual(post(kinds, kind="stepup", title="Summer")["kind"], "stepup5")
        self.assertEqual(read(pools + "?kind=stepup5")["entries"], [])
        self.assertEqual(post(kinds, delete="gold"), {"deleted": "gold"})
        self.assertNotIn("gold", titles())
        self.assertEqual(post(kinds, kind="gold", title="Gold")["kind"], "gold")
        self.assertEqual(titles()["gold"], "Gold")

    def test_friend_pool_management(self):
        path = "/admin/api/gacha-pools"
        current = json.loads(self.request("GET", path)[1])
        self.assertEqual(next(c for c in current["characters"] if c["id"] == 1)["star"], 3)
        self.assertEqual(next(c for c in current["characters"] if c["id"] == 21)["star"], 1)
        key = current["characters"][0]["id"]
        entries = [{"id": key, "weight": 10}]
        payload = dict(kind="friend", revision=current["revision"], entries=entries)
        self.assertEqual(self.request("POST", path, json.dumps(payload).encode())[0], 403)

        def save(data):
            return self.request("POST", path, json.dumps(data).encode(), origin="http://192.168.1.2:53184")[0]

        self.assertEqual(current["entries"], [])
        self.assertNotIn("pools", current)
        self.assertNotIn("active", current)
        self.assertEqual(save(dict(payload, entries=entries * 2)), 400)
        self.assertEqual(save(dict(payload, entries=[{"id": key, "weight": 0}])), 400)
        self.assertEqual(save(payload), 200)
        self.assertEqual(save(payload), 400)
        for next_entries in ([{"id": key, "weight": 3}], []):
            current = json.loads(self.request("GET", path)[1])
            self.assertEqual(current["entries"], payload["entries"])
            payload.update(revision=current["revision"], entries=next_entries)
            self.assertEqual(save(payload), 200)
        self.assertEqual(json.loads(self.request("GET", path)[1])["entries"], [])

    def test_typed_pool_management(self):
        path = "/admin/api/gacha-pools"
        origin = "http://192.168.1.2:53184"
        for query in ("?kind=bad", "?kind=friend&kind=box", "?kind="):
            self.assertEqual(self.request("GET", path + query)[0], 400)
        for kind in ("box", "boss", "paid", "gold", "rare_10", "limited_friend", "stepup3"):
            url = path + "?kind=" + kind
            current = json.loads(self.request("GET", url)[1])
            entry = {"id": current["characters"][0]["id"], "weight": 1}
            payload = dict(kind=kind, revision=current["revision"], entries=[entry])
            for status in (200, 400):
                self.assertEqual(self.request("POST", path, json.dumps(payload).encode(), origin=origin)[0], status)
            saved = json.loads(self.request("GET", url)[1])
            self.assertEqual(saved["entries"], [entry])
            if kind == "rare_10":
                single = json.loads(self.request("GET", path + "?kind=rare")[1])
                self.assertEqual(single["entries"], saved["entries"])
                self.assertEqual(single["revision"], saved["revision"])
                payload["kind"] = "rare"
                self.assertEqual(self.request("POST", path, json.dumps(payload).encode(), origin=origin)[0], 400)
        self.assertEqual(json.loads(self.request("GET", path)[1])["entries"], [])

    def test_read_edit_and_immediate_catalog_refresh(self):
        self.catalog_files()
        code, content, _ = self.request("GET", "/admin/")
        self.assertEqual(code, 200)
        self.assertIn(b"/pazuani/catalog/", content)
        self.assertIn(b"/admin/pazuani", content)
        self.assertNotIn(b"<script", content)
        self.assertEqual(self.request("GET", "/admin/assets/../../private.js")[0], 404)
        code, raw, _ = self.request("GET", "/admin/api/characters?search=1&page=1")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(raw)["characters"][0]["id"], 1)
        code, raw, _ = self.request("GET", "/admin/api/characters/1")
        self.assertEqual(code, 200)
        detail = json.loads(raw)
        self.assertEqual(len(detail["special_types"]), 20)
        body = json.dumps({"changes": [{"id": 1, "name": "Edited", "expected": detail["revision"]}]}).encode()
        code, _, _ = self.request("POST", "/admin/api/characters", body,
                                  origin="http://192.168.1.2:53184")
        self.assertEqual(code, 200)
        self.assertEqual(self.server.character_catalog[1]["param"]["em_name"], "Edited")
        self.assertEqual(character_definitions.load(self.server.db)[1]["name"], "Edited")

    def test_rejects_cross_origin_bad_hosts_and_non_json(self):
        body = b'{"changes":[{"id":1,"name":"bad"}]}'
        for kwargs in (
                {}, {"origin": "http://evil.example"},
                {"origin": "http://192.168.1.2:53184", "host": "evil.example:53184"},
                {"origin": "http://192.168.1.2:53184", "extra_headers": [("Host", "192.168.1.2:53184")]},
                {"origin": "http://192.168.1.2:53184", "local": "8.8.8.8"},
                {"origin": "http://192.168.1.2:53184", "client": "8.8.8.8"},
                {"origin": "http://192.168.1.2:53184", "extra_headers": [("Sec-Fetch-Site", "cross-site")]}):
            with self.subTest(kwargs=kwargs):
                self.assertEqual(self.request("POST", "/admin/api/characters", body, **kwargs)[0], 403)
        self.assertEqual(self.request("POST", "/admin/api/characters", body,
                         origin="http://192.168.1.2:53184", content_type="text/plain")[0], 400)
        self.assertNotEqual(character_definitions.load(self.server.db)[1]["name"], "bad")

    def test_character_cache_versions_scope_and_stale_urls(self):
        def versions():
            return json.loads(self.request("GET", "/admin/api/character-versions")[1])
        before = versions()
        page = "/admin/api/characters?page=1&v=" + before["list"]
        url = "/admin/api/characters/1?v=" + before["detail"]
        immutable = "private, max-age=31536000, immutable"
        for path in (page, url):
            status, body, handler = self.request("GET", path)
            self.assertEqual(status, 200)
            handler.send_header.assert_any_call("Cache-Control", immutable)
            self.assertEqual(self.request("GET", path + "&v=bad")[0], 400)
        detail = json.loads(body)
        payload = {"id": 1, "changes": {"hp_up": "123"}, "expected": detail["initial_revision"]}
        status, body, _ = self.request("POST", "/admin/api/character-initial-values",
                                       json.dumps(payload).encode(), origin="http://192.168.1.2:53184")
        self.assertEqual(status, 200)
        after = versions()
        self.assertEqual(json.loads(body)["character_versions"], after)
        self.assertEqual(before["list"], after["list"])
        self.assertEqual(before["detail"], after["detail"])
        self.assertEqual(set(after["ids"]), {"1"})
        self.request("GET", url)[2].send_header.assert_any_call("Cache-Control", "no-store")
        self.request("GET", page)[2].send_header.assert_any_call("Cache-Control", immutable)
        payload = {"changes": [{"id": 1, "name": "Renamed", "expected": detail["revision"]}]}
        self.assertEqual(self.request("POST", "/admin/api/characters", json.dumps(payload).encode(),
                                      origin="http://192.168.1.2:53184")[0], 200)
        self.assertNotEqual(versions()["list"], after["list"])
        self.request("GET", page)[2].send_header.assert_any_call("Cache-Control", "no-store")

    def test_character_statistics_require_revision_and_refresh_catalog(self):
        detail = json.loads(self.request("GET", "/admin/api/characters/1")[1])
        payload = {"id": 1, "changes": {"em_hpmini": "4294967296"},
                   "expected": detail["statistics_revision"]}
        origin = "http://192.168.1.2:53184"
        self.assertEqual(self.request("POST", "/admin/api/character-statistics",
                                      json.dumps(payload).encode(), origin=origin)[0], 400)
        payload["changes"]["em_hpmax"] = "4294967297"
        body = json.dumps(payload).encode()
        self.assertEqual(self.request("POST", "/admin/api/character-statistics", body, origin=origin)[0], 200)
        self.assertEqual(self.server.character_catalog[1]["param"]["em_hpmini"], 2 ** 32)
        self.assertEqual(self.request("POST", "/admin/api/character-statistics", body, origin=origin)[0], 400)
        self.assertEqual(self.request("POST", "/admin/api/character-statistics", body)[0], 403)

    def test_character_initial_values_refresh_catalog_and_check_revision(self):
        detail = json.loads(self.request("GET", "/admin/api/characters/1")[1])
        body = json.dumps({"id": 1, "changes": {"hp_up": "123"},
                           "expected": detail["initial_revision"]}).encode()
        origin = "http://192.168.1.2:53184"
        self.assertEqual(self.request("POST", "/admin/api/character-initial-values", body)[0], 403)
        self.assertEqual(self.request("POST", "/admin/api/character-initial-values", body, origin=origin)[0], 200)
        self.assertEqual(self.server.character_catalog[1]["awake_param"]["hp_up"], 123)
        self.assertEqual(self.request("POST", "/admin/api/character-initial-values", body, origin=origin)[0], 400)

    def test_star_definitions_are_read_only(self):
        for path, payload in (
                ("/admin/api/stars", {"star_id": 8, "star_level": 8, "expected": None}),
                ("/admin/api/stars", {"star_id": 7, "star_level": 8, "expected": 7}),
                ("/admin/api/star-delete", {"star_id": 7, "expected": 7})):
            self.assertEqual(self.request("POST", path, json.dumps(payload).encode(),
                                          origin="http://192.168.1.2:53184")[0], 404)

    def test_star_listing_search_detail_and_pagination(self):
        code, raw, _ = self.request("GET", "/admin/api/stars")
        self.assertEqual(code, 200)
        self.assertEqual([row["star_level"] for row in json.loads(raw)["stars"]], list(range(1, 8)))
        for search in ("0", "1"):
            code, raw, _ = self.request("GET", f"/admin/api/stars?search={search}&page=1")
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(raw), {"total": 1, "page": 1, "page_size": 50,
                                              "stars": [{"star_id": 0, "star_level": 1}]})
        self.assertEqual(json.loads(self.request("GET", "/admin/api/stars?page=2")[1])["stars"], [])
        code, raw, _ = self.request("GET", "/admin/api/stars/2")
        self.assertEqual((code, json.loads(raw)), (200, {"star_id": 2, "star_level": 2}))
        self.assertEqual(self.request("GET", "/admin/api/stars/8")[0], 404)
        for path in ("/admin/api/stars?bad=1", "/admin/api/stars?page=0",
                     "/admin/api/stars?page=x", "/admin/api/stars?search=a&search=b",
                     "/admin/api/stars?page=1&page=2", "/admin/api/stars/99999?page=1"):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 400)

    def test_skill_and_special_libraries_reject_cross_kind_writes(self):
        origin = "http://192.168.1.2:53184"
        for kind, other in (("skill", "special"), ("special", "skill")):
            path = "/admin/api/" + kind
            data = json.loads(self.request("GET", path + "s")[1])
            for key in ("records", "effects"):
                self.assertEqual({row["kind"] for row in data[key]}, {kind})
            self.assertEqual(set(data["indexes"]), {kind})
            self.assertEqual("missing_skills" in data, kind == "skill")
            self.assertEqual("special_rules" in data, kind == "special")
            if kind == "skill":
                self.assertEqual(data["skill_names"][20], "武者修行")
                self.assertIn("炎の召喚", data["skill_examples"]["3"])
            else:
                self.assertEqual(data["special_rules"][10]["name"], "極楽激")
            row = data["records"][0]
            payload = dict(id=row["id"], kind=kind, name="Updated", description="Updated description",
                           expected={key: row[key] for key in ("name", "description")})
            body = json.dumps(payload).encode()
            self.assertEqual(self.request("POST", "/admin/api/" + other + "s", body, origin=origin)[0], 400)
            self.assertEqual(self.request("POST", path + "s", body, origin=origin)[0], 200)

    def test_skill_type_metadata_and_level_parameters_are_independent(self):
        def library():
            return json.loads(self.request("GET", "/admin/api/skills")[1])

        def post(route, body):
            return self.request("POST", "/admin/api/" + route, json.dumps(body).encode(),
                                origin="http://192.168.1.2:53184")

        before = library()
        self.assertEqual([t["id"] for t in before["skill_types"]], list(range(127)))
        source = before["records"][0]
        index = source["param"]["em_cnattypeid"] - 1
        metadata = before["skill_types"][index]
        change = {**metadata, "name": "New label", "description": "Type only",
                  "expected": {key: metadata[key] for key in ("name", "description")}}
        self.assertEqual(post("skill-type", change)[0], 200)
        self.assertEqual(post("skill-type", change)[0], 400)
        self.assertEqual(post("skill-type", {**change, "id": 127})[0], 400)
        after = library()
        self.assertEqual(after["skill_types"][index]["name"], "New label")
        self.assertEqual(after["records"], before["records"])
        self.assertEqual(after["effects"], before["effects"])
        request = dict(source_id=source["id"], level=2, expected=source["revision"])
        self.assertEqual(post("skill-level", request)[0], 404)
        self.assertEqual(library(), after)

    def test_content_creation_and_deletion_routes_are_absent(self):
        for route in ("character-create", "character-copy", "character-delete", "skill-level", "skill-presets",
                      "skill-copy", "skill-delete", "special-copy", "special-delete", "mail-draft", "mail"):
            with self.subTest(route=route):
                self.assertEqual(self.request("POST", "/admin/api/" + route, b"{}",
                                              origin="http://192.168.1.2:53184")[0], 404)

    def test_skill_effect_write_refreshes_catalog_and_rejects_stale_revision(self):
        library = json.loads(self.request("GET", "/admin/api/skills")[1])
        effect = next(row for row in library["effects"] if row["kind"] == "skill" and row["references"])
        payload = {"id": effect["id"], "kind": "skill",
                   "changes": {"em_cnat_red": "0.375"}, "expected": effect["revision"]}
        body = json.dumps(payload).encode()
        origin = "http://192.168.1.2:53184"
        self.assertEqual(self.request("POST", "/admin/api/skill-effect", body)[0], 403)
        code, raw, _ = self.request("POST", "/admin/api/skill-effect", body, origin=origin)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(raw)["values"]["em_cnat_red"], "0.375")
        self.assertEqual(self.server.character_catalog, character_definitions.load(self.server.db))
        self.assertEqual(self.request("POST", "/admin/api/skill-effect", body, origin=origin)[0], 400)

    def test_studio_effect_snapshot_rechecks_all_fields_inside_transaction(self):
        effect = json.loads(self.request("GET", "/admin/api/skills")[1])["effects"][0]
        original = {field: float(value) for field, value in effect["values"].items()}

        def write(expected, **changes):
            body = dict(id=effect["id"], kind="skill", expected=expected, changes=changes)
            return self.request("POST", "/admin/api/skill-effect", json.dumps(body).encode(),
                                origin="http://192.168.1.2:53184")[0]

        self.assertEqual(write(original, em_cnat_red="0.375"), 200)
        snapshot = self.server.character_catalog
        versions = self.server.character_versions
        self.assertEqual(write(original, em_cnat_blue="0.25"), 400)
        self.assertEqual(write({"em_cnat_red": 0.375}, em_cnat_blue="0.25"), 400)
        self.assertIs(self.server.character_catalog, snapshot)
        self.assertIs(self.server.character_versions, versions)
        self.assertEqual(snapshot, character_definitions.load(self.server.db))

    def test_batch_writes_are_unavailable_and_missing_preview(self):
        self.assertEqual(self.request("POST", "/admin/api/player-instances", b'{}',
                         origin="http://192.168.1.2:53184")[0], 404)
        before = self.server.character_catalog[1]["name"]
        revisions = [json.loads(self.request("GET", f"/admin/api/characters/{number}")[1])["revision"]
                     for number in (1, 2)]
        body = json.dumps({"changes": [{"id": 1, "name": "bad", "expected": revisions[0]},
                                       {"id": 2, "attribute": 1, "expected": revisions[1]}]}).encode()
        self.assertEqual(self.request("POST", "/admin/api/characters", body,
                         origin="http://192.168.1.2:53184")[0], 400)
        self.assertEqual(character_definitions.load(self.server.db)[1]["name"], before)
        code, raw, _ = self.request("GET", "/admin/api/characters/1/portrait")
        self.assertEqual(code, 404)
        self.assertEqual(json.loads(raw)["reason_code"], "resource_root_missing")
        self.assertEqual(self.request("GET", "/admin/api/characters/999999/portrait")[0], 404)
        self.assertEqual(self.request("GET", "/admin/../../private")[0], 404)
        with mock.patch.object(admin_preview, "character_image", return_value=b"PNG") as image:
            code, data, _ = self.request("GET", "/admin/api/characters/1/avatar")
        self.assertEqual((code, data), (200, b"PNG"))
        self.assertEqual(image.call_args.args[1]["model_id"], 1)
        code, raw, _ = self.request("GET", "/admin/api/special-types/0/icon?attribute=2")
        self.assertEqual(code, 404)
        self.assertEqual(json.loads(raw)["reason_code"], "atlas_missing")
        self.assertEqual(self.request("GET", "/admin/api/special-types/0/icon?attribute=2&extra=1")[0], 400)
        with mock.patch.object(admin_preview, "special_icon", return_value=b"ICON") as image:
            code, data, _ = self.request("GET", "/admin/api/special-types/19/icon?attribute=4")
        self.assertEqual((code, data), (200, b"ICON"))
        self.assertEqual(image.call_args.args[1:], (19, 4))
        code, raw, _ = self.request("GET", "/admin/api/attribute-icons/0")
        self.assertEqual(code, 404)
        self.assertEqual(json.loads(raw)["reason_code"], "atlas_missing")
        self.assertEqual(self.request("GET", "/admin/api/attribute-icons/0?extra=1")[0], 400)
        self.assertEqual(self.request("GET", "/admin/api/attribute-icons/5")[0], 404)
        with mock.patch.object(admin_preview, "attribute_icon", return_value=b"ATTR") as image:
            code, data, _ = self.request("GET", "/admin/api/attribute-icons/4")
        self.assertEqual((code, data), (200, b"ATTR"))
        self.assertEqual(image.call_args.args[1], 4)

    def test_image_manifest_and_immutable_urls_follow_content(self):
        import re
        from resources.resource_catalog import ROOT_PATH
        from admin import image_versions
        avatar = Path(self.directory.name) / "avatar"
        avatar.write_bytes(b"aaa")
        prefix = ROOT_PATH + "/Android/UI/"
        catalog = self.server.preview_catalog = SimpleNamespace(configured=True, preload_digests={}, files={
            prefix + "img_character_s/texture_char_s/S_No_1.assetbundle": avatar,
            prefix + "img_character/texture_char/No_1.assetbundle": Path(__file__),
        })
        code, data, _ = self.request("GET", "/admin/api/studio-versions")
        self.assertEqual(code, 200)
        path = "/admin/api/image-versions?v=" + json.loads(data)["images"]
        status, body, handler = self.request("GET", path)
        self.assertEqual(status, 200)
        immutable = "private, max-age=31536000, immutable"
        handler.send_header.assert_any_call("Cache-Control", immutable)
        versions = json.loads(body)
        tag = versions["avatar"]["1"]
        self.assertEqual(versions["characters"]["1"], 1)
        with mock.patch.object(admin_preview, "character_image", return_value=b"PNG"):
            for url in ("/admin/api/characters/1/avatar", "/admin/api/resources/model/1/avatar"):
                status, data, handler = self.request("GET", url + "?v=" + tag)
                self.assertEqual((status, data), (200, b"PNG"))
                handler.send_header.assert_any_call("Cache-Control", immutable)
                self.assertEqual(self.request("GET", url + "?v=x")[0], 400)
                self.assertEqual(self.request("GET", url + "?v=" + tag + "&v=" + tag)[0], 400)
            avatar.write_bytes(b"bbb")
            self.server.image_versions = image_versions.build(catalog, None)
            self.server.character_catalog = self.server.character_catalog.copy()
            _, new_body, handler = self.request("GET", path)
            handler.send_header.assert_any_call("Cache-Control", "no-store")
            updated = json.loads(new_body)
            self.assertNotEqual(updated["avatar"], versions["avatar"])
            self.assertEqual(updated["portrait"], versions["portrait"])
            _, _, handler = self.request("GET", url + "?v=" + tag)
            handler.send_header.assert_any_call("Cache-Control", "private, no-cache")
        with mock.patch.object(admin_preview, "special_icon", return_value=b"icon"):
            url = "/admin/api/special-types/1/icon?attribute=2&v=" + image_versions.digest(b"icon")
            _, _, handler = self.request("GET", url)
            handler.send_header.assert_any_call("Cache-Control", immutable)

    def test_preview_revalidates_rendered_bytes_and_checks_access_first(self):
        for path, method in (
            ("/admin/api/characters/1/avatar", "character_image"),
            ("/admin/api/characters/1/portrait", "character_image"),
            ("/admin/api/resources/model/1/avatar", "character_image"),
            ("/admin/api/attribute-icons/1", "attribute_icon"),
            ("/admin/api/special-types/0/icon?attribute=2", "special_icon"),
        ):
            with self.subTest(path=path), mock.patch.object(admin_preview, method, return_value=b"one") as image:
                status, data, handler = self.request("GET", path)
                self.assertEqual((status, data), (200, b"one"))
                headers = dict(call.args for call in handler.send_header.call_args_list)
                self.assertEqual(headers["Cache-Control"], "private, no-cache")
                tag = headers["ETag"]
                conditional = [("If-None-Match", '"old", W/' + tag)]
                status, data, handler = self.request("GET", path, extra_headers=conditional)
                self.assertEqual((status, data), (304, b""))
                handler.send_header.assert_any_call("ETag", tag)
                self.assertEqual(self.request("GET", path, extra_headers=conditional, client="192.0.2.1")[0], 403)
                self.assertEqual(image.call_count, 2)
                image.return_value = b"two"
                status, data, handler = self.request("GET", path, extra_headers=conditional)
                self.assertEqual((status, data), (200, b"two"))
                self.assertNotEqual(dict(call.args for call in handler.send_header.call_args_list)["ETag"], tag)

    def test_preview_uses_runtime_catalog_and_reports_real_failure(self):
        root = Path(self.directory.name) / "preview-runtime"
        bundle = root / "resource" / "UI" / "img_character" / "texture_char" / "No_1.assetbundle"
        bundle.parent.mkdir(parents=True)
        bundle.write_bytes(struct.pack("<4I", 1, 7, 0x5E8310FA, 17) + b"x" * 20)
        for name in ("AssetList.txt", "AssetListTutorial.txt"):
            (root / name).write_text("0,UI/img_character/texture_char/No_1,1,\n", encoding="ascii")
        _, self.server.preview_catalog = load_runtime_catalog(root)
        self.server.preview_metadata = admin_preview.metadata_path(root, root / "resource")
        code, raw, _ = self.request("GET", "/admin/api/characters/1/portrait")
        self.assertEqual((code, json.loads(raw)["reason_code"]), (404, "metadata_missing"))
        code, raw, _ = self.request("GET", "/admin/api/characters/1/avatar")
        self.assertEqual((code, json.loads(raw)["reason_code"]), (404, "resource_not_registered"))
        bundle.write_bytes(b"UnityFS\0" + b"x" * 24)
        with mock.patch.object(admin_preview, "_run_decoder", return_value=b"PNG"):
            code, raw, _ = self.request("GET", "/admin/api/characters/1/portrait")
        self.assertEqual((code, raw), (200, b"PNG"))

    def test_native_character_form_is_atomic(self):
        def read():
            code, raw, _ = self.request("GET", "/admin/api/character-form/1")
            self.assertEqual(code, 200, raw)
            return json.loads(raw)

        before = read()

        def save(status, **changes):
            body = json.dumps(dict(id=1, expected=before["form_revision"], changes=changes)).encode()
            code, raw, _ = self.request("POST", "/admin/api/characters", body, origin="http://192.168.1.2:53184")
            self.assertEqual(code, status, raw)

        catalog = self.server.character_catalog
        for bad in (dict(awake_lv="999"), dict(em_maxlv="0"), dict(skill_1="-1"),
                    dict(model_id="300001"), dict(model_id="0"), dict(costume_change_id="1"), dict(em_hpmax=str(2**63))):
            save(400, name="rejected", **bad)
        self.assertIs(catalog, self.server.character_catalog)
        self.assertEqual(read(), before)
        changes = dict(name="saved", em_hpmax=str(2**53+1), awake_hp_up="3", em_spaticonid="5", grace_max="1")
        save(200, **changes)
        current = read()
        self.assertEqual({k: current[k] for k in changes}, changes)
        save(400, name="stale")
        self.assertEqual(read(), current)
        self.assertEqual(self.server.character_catalog[1]["name"], "saved")

    def test_character_revision_required(self):
        origin = "http://192.168.1.2:53184"
        def post(path, payload):
            return self.request("POST", path, json.dumps(payload).encode(), origin=origin)
        detail = json.loads(self.request("GET", "/admin/api/characters/1")[1])
        self.assertEqual(post("/admin/api/characters", {"changes": [{"id": 1, "name": "bad"}]})[0], 400)
        change = {"id": 1, "name": "first", "expected": detail["revision"]}
        self.assertEqual(post("/admin/api/characters", {"changes": [change]})[0], 200)
        self.assertEqual(post("/admin/api/characters", {"changes": [dict(change, name="stale")]})[0], 400)

    def test_collection_fields_roundtrip_and_reject_stale_writes(self):
        origin = "http://192.168.1.2:53184"
        detail = json.loads(self.request("GET", "/admin/api/characters/1")[1])
        change = {"id": 1, "expected": detail["revision"], "collection_no": 90000}
        body = json.dumps({"changes": [change]}).encode()
        self.assertEqual(self.request("POST", "/admin/api/characters", body, origin=origin)[0], 200)
        changed = json.loads(self.request("GET", "/admin/api/characters/1")[1])
        self.assertEqual((changed["id"], changed["model_id"], changed["collection_no"]),
                         (1, detail["model_id"], 90000))
        self.assertNotIn("costume_change_id", changed)
        self.assertEqual(self.server.character_catalog[1]["collection_no"], 90000)
        self.assertEqual(self.request("POST", "/admin/api/characters", body, origin=origin)[0], 400)

    def test_player_sections_existing_mail_and_gacha_config_use_persistent_endpoints(self):
        def post(path, payload):
            return self.request("POST", path, json.dumps(payload).encode(),
                                origin="http://192.168.1.2:53184")[0]
        preferences.set_picture(self.server.db, "player-1", 0)
        current = json.loads(self.request("GET", "/admin/api/player-state?id=player-1")[1])
        self.assertEqual(post("/admin/api/player-section", {
            "user_id": "player-1", "section": "preferences", "changes": {"rem_battle": True},
            "expected": current["preferences"]["revision"]}), 200)
        self.assertEqual(preferences.get(self.server.db, "player-1")["rem_battle"], 1)
        self.assertEqual(post("/admin/api/player-section", {
            "user_id": "player-1", "section": [], "changes": {},
            "expected": "wrong"}), 400)
        mail_fixtures.deliver(self.server.db, "player-1", "existing", "Old", "Body", "2026-01-01T00:00:00Z", False)
        record = json.loads(self.request("GET", "/admin/api/player?id=player-1")[1])["mail"][0]
        self.assertEqual(post("/admin/api/mail-edit", {"user_id": "player-1", "uid": "existing",
            "changes": {"subject": "New"}, "expected": record["revision"]}), 200)
        self.assertEqual(json.loads(self.request("GET", "/admin/api/player?id=player-1")[1])["mail"][0]["subject"], "New")
        config = json.loads(self.request("GET", "/admin/api/gacha-config")[1])
        payload = {"changes": {"title": "Changed"}, "expected": config["revision"]}
        self.assertEqual(post("/admin/api/gacha-config", payload), 200)
        self.assertEqual(post("/admin/api/gacha-config", payload), 400)
        self.assertEqual(gacha.parameters(self.server.db)["friend"]["title"], "Changed")
        url = "/admin/api/gacha-config"
        config = json.loads(self.request("GET", url + "?kind=box")[1])
        self.assertNotIn("max_inventory", config["values"])
        self.assertFalse(config["values"]["enabled"])
        self.assertTrue(config["empty"])
        self.assertEqual(post(url, {"kind": "box", "changes": {"enabled": True}, "expected": config["revision"]}), 400)
        self.assertEqual(post(url, {"kind": "box", "changes": {"ends_at": 100}, "expected": config["revision"]}), 200)
        self.assertIsNone(json.loads(self.request("GET", url + "?kind=friend")[1])["values"]["ends_at"])
        expired = json.loads(self.request("GET", url + "?kind=box")[1])["values"]
        self.assertEqual(expired["ends_at"], 100)
        self.assertFalse(expired["enabled"])

    def test_existing_instance_formation_and_tutorial_management_handlers(self):
        inventory_fixtures.initialize_starter_inventory(self.server.db, "player-1",
            character_definitions.stock_character(self.server.character_catalog, 1, db=seed_db()))
        def post(path, payload):
            return self.request("POST", path, json.dumps(payload).encode(),
                                origin="http://192.168.1.2:53184")
        code, raw, _ = self.request("GET", "/admin/api/player-instances?id=player-1&page=1")
        self.assertEqual(code, 200)
        record = json.loads(raw)["instances"][0]
        payload = {"user_id": "player-1", "char_id": 1, "serial_no": 0,
                   "changes": {"lv": 5}, "expected": record["revision"]}
        code, raw, _ = post("/admin/api/player-instance", payload)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(raw)["values"]["lv"], 5)
        self.assertEqual(post("/admin/api/player-instance", payload)[0], 400)
        self.assertEqual(character_inventory.stock(self.server.db, "player-1")[0]["lv"], 5)
        form = json.loads(self.request("GET", "/admin/api/player-formation?id=player-1")[1])
        self.assertEqual(post("/admin/api/player-formation", {"user_id": "player-1",
            "changes": {"tables": [{"tblId": 3, "slotList": [{"id": 1, "sn": 0}] + [None] * 4}],
                        "equip_tbl_id": 3}, "expected": form["revision"]})[0], 400)
        self.assertEqual(json.loads(self.request("GET", "/admin/api/player-formation?id=player-1")[1]), form)
        tutorial = json.loads(self.request("GET", "/admin/api/player-tutorial?id=player-1")[1])
        self.assertEqual(post("/admin/api/player-tutorial", {"user_id": "player-1", "changes": {"progress": 9},
            "expected": tutorial["revision"], "confirmed_complete": False})[0], 400)
        self.assertEqual(post("/admin/api/player-tutorial", {"user_id": "player-1", "changes": {"progress": 9},
            "expected": tutorial["revision"], "confirmed_complete": True})[0], 200)
        self.assertTrue(game.player.is_tutorial_complete(self.server.db, "player-1"))

    def test_management_rejects_unregistered_subpaths(self):
        self.assertEqual(self.request("GET", "/admin" + service.VERSION_PATH)[0], 404)
        self.assertEqual(self.request("POST", "/admin" + service.HOME_PARAM_PATH,
                                      origin="http://192.168.1.2:53184")[0], 404)

    def test_withdraw_deletion_checks_displayed_deadline(self):
        with database.core.transaction(self.server.db) as db:
            self.assertTrue(account_deletion.change(db, "player-1", cancel=False))

        def read():
            return json.loads(self.request("GET", "/admin/api/player?id=player-1")[1])["deletion_deadline"]
        def withdraw(expected):
            return self.request("POST", "/admin/api/player-withdraw-deletion",
                                json.dumps(dict(user_id="player-1", expected=expected)).encode(),
                                origin="http://192.168.1.2:53184")[0]
        due = read()
        self.assertEqual(withdraw(due - 1), 400)
        self.assertTrue(account_deletion.pending(self.server.db, "player-1"))
        self.assertEqual(withdraw(due), 200)
        self.assertFalse(account_deletion.pending(self.server.db, "player-1"))
        self.assertIsNone(read())
        self.assertTrue(game.player.save_exists(self.server.db, "player-1"))

    def test_item_batch_rejects_a_stale_quantity_without_overwriting_other_items(self):
        db = self.server.db
        player_fixtures.put_item(db, "player-1", 708, 2, 0, "Second", "", 0, 0)
        changes = [dict(id=708, quantity=8, expected=2), dict(id=707, quantity=9, expected=4)]

        def save():
            body = json.dumps(dict(user_id="player-1", changes=dict(items=changes))).encode()
            return self.request("POST", "/admin/api/player", body, origin="http://192.168.1.2:53184")[0]

        self.assertEqual(save(), 400)
        self.assertEqual(dict(row[:2] for row in game.player.items(db, "player-1")), {707: 3, 708: 2})
        changes[1]["expected"] = 3
        self.assertEqual(save(), 200)
        self.assertEqual(dict(row[:2] for row in game.player.items(db, "player-1")), {707: 9, 708: 8})
        self.assertEqual(game.player.items(db, "player-2"), [])

    def test_player_wallet_items_mail_and_rollback(self):
        origin = "http://192.168.1.2:53184"
        def post(path, payload):
            return self.request("POST", path, json.dumps(payload).encode(), origin=origin)[0]
        code, raw, _ = self.request("GET", "/admin/api/players?search=player&page=1")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(raw)["total"], 2)
        self.assertEqual(post("/admin/api/player", {"user_id": "player-1", "changes": {
            "wallet": {"money": 100, "anitama": 20, "expected": None}}}), 404)
        with database.core.connect(self.server.db) as connection, connection:
            connection.execute("INSERT INTO player_wallets VALUES ('player-1', 0, 0)")
        self.assertEqual(post("/admin/api/player", {"user_id": "player-1", "changes": {
            "wallet": {"money": 100, "anitama": 20, "expected": {"money": 0, "anitama": 0}}, "items": [{"id": 707, "quantity": 9, "expected": 3}]}}), 200)
        self.assertEqual(post("/admin/api/player", {"user_id": "player-1", "changes": {
            "wallet": {"money": 200, "anitama": 30, "expected": {"money": 100, "anitama": 20}},
            "items": [{"id": 999, "quantity": 1, "expected": 0}]}}), 404)
        self.assertEqual(post("/admin/api/player", {"user_id": "player-1", "changes": {
            "wallet": {"money": 1, "anitama": 0, "expected": None}}}), 400)
        code, raw, _ = self.request("GET", "/admin/api/player?id=player-1")
        player = json.loads(raw)
        self.assertEqual(player["wallet"], {"money": 100, "anitama": 20})
        self.assertNotIn("draws", player)
        self.assertEqual(player["items"][0]["quantity"], 9)
        other = json.loads(self.request("GET", "/admin/api/player?id=player-2")[1])
        self.assertIsNone(other["wallet"])
        message = {"user_id": "player-1", "uid": "message_1", "subject": "Hello", "body": "Body",
                   "received_at": "2026-01-02T03:04:05.000Z", "money": 5, "anitama": 1}
        self.assertEqual(post("/admin/api/mail", message), 404)
        mail_fixtures.deliver(self.server.db, "player-1", "message_1", "Hello", "Body", message["received_at"], False,
                     money=5, anitama=1)
        player = json.loads(self.request("GET", "/admin/api/player?id=player-1")[1])
        self.assertEqual(len(player["mail"]), 1)
        self.assertFalse(player["mail"][0]["claimed"])
        mail.open_mail(self.server.db, "player-1", "message_1")
        player = json.loads(self.request("GET", "/admin/api/player?id=player-1")[1])
        self.assertTrue(player["mail"][0]["claimed"])
        self.assertEqual(player["wallet"], {"money": 105, "anitama": 21})
        self.assertEqual(post("/admin/api/player", {"user_id": "player-1", "changes": {
            "wallet": {"money": 200, "anitama": 20, "expected": {"money": 100, "anitama": 20}}}}), 400)
        self.assertEqual(wallet.balance(self.server.db, "player-1"), {"money": 105, "anitama": 21})

    def test_star_skill_text_and_revision_conflict(self):
        origin = "http://192.168.1.2:53184"
        def post(path, payload):
            return self.request("POST", path, json.dumps(payload).encode(), origin=origin)[0]
        detail = json.loads(self.request("GET", "/admin/api/characters/1")[1])
        self.assertEqual(post("/admin/api/characters", {"changes": [
            {"id": 1, "rarity": 4, "expected": detail["revision"]}]}), 400)
        self.assertEqual(self.server.character_catalog[1]["star_level"], 3)
        self.assertEqual(post("/admin/api/characters", {"changes": [
            {"id": 1, "star_id": 4, "expected": detail["revision"]}]}), 200)
        self.assertEqual(self.server.character_catalog[1]["star_level"], 4)
        self.assertEqual(post("/admin/api/characters", {"changes": [
            {"id": 1, "name": "stale", "expected": detail["revision"]}]}), 400)
        old = json.loads(self.request("GET", "/admin/api/skills")[1])
        entry = next(row for row in old["records"] if row["id"] == 2000)
        self.assertEqual(post("/admin/api/skills", {"id": 2000, "kind": "skill",
                         "name": "Renamed", "description": "local",
                         "expected": {"name": entry["name"], "description": entry["description"]}}), 200)
        skills = json.loads(self.request("GET", "/admin/api/skills")[1])
        self.assertEqual(next(row for row in skills["records"] if row["id"] == 2000)["name"], "Renamed")


if __name__ == "__main__":
    unittest.main()
