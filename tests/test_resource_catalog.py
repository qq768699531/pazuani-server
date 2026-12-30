import io
import json
import shutil
import tempfile
from email.message import Message
from http.client import HTTPConnection
from http.server import HTTPServer
from threading import Thread
import unittest
from .isolated_server import endpoint
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from web.resource_handler import ResourceHandler
from resources.resource_catalog import (
    AVATARS, MESSAGE_TIMESTAMP_PATH, PORTRAITS, ROOT_PATH, ResourceCatalog,
    load_runtime_catalog,
)


class ResourceCatalogTests(unittest.TestCase):
    def test_android_preloads_tutorial_models_and_fetches_other_models_on_demand(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage = "UI/img_stage/texture_stage/bg_No_1"
            names = [stage, f"{PORTRAITS}/No_5", f"{AVATARS}/S_No_5", f"{AVATARS}/S_No_index",
                     f"{PORTRAITS}/No_89", f"{AVATARS}/S_No_89"]
            for name in names:
                path = root / "resource" / (name + ".assetbundle")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(name.encode())
            rows = [f"{32768 if name.startswith(AVATARS) else 0},{name},1,\n" for name in names]
            (root / "AssetListTutorial.txt").write_text("".join(rows[1:3]))
            (root / "AssetList.txt").write_text("".join(rows))
            _, catalog = load_runtime_catalog(root)

            def entries(manifest):
                data = catalog.manifests[f"{ROOT_PATH}/{manifest}.txt"]
                return [row.split(",")[1] for row in data.decode().splitlines()]

            self.assertEqual(entries("AssetList_android"), names[:4])
            self.assertEqual(entries("AssetListTutorial"), names[1:3])
            self.assertIn(89, catalog.complete_models)
            for name in names[4:]:
                url = f"{ROOT_PATH}/Android/{name}.assetbundle"
                self.assertEqual(self.request(catalog, url).wfile.getvalue(), name.encode())
                self.assertIn(url, catalog.preload_digests)

            # A device may already have cached this model under the old full list.
            (root / "resource" / (names[4] + ".assetbundle")).write_bytes(b"revision")
            _, catalog = load_runtime_catalog(root)
            self.assertEqual(entries("AssetList_android"), names[:5])
            self.assertIn(f"0,{names[4]},1,1,8\n".encode(),
                          catalog.manifests[f"{ROOT_PATH}/AssetList_android.txt"])

    def test_empty_default_catalog_exposes_no_placeholder_resources(self):
        catalog = ResourceCatalog()
        self.assertEqual(catalog.files, {})
        self.assertEqual(catalog.manifests, {})
        with self.assertRaises(ValueError):
            ResourceCatalog(source_root=Path("."))

    def test_only_available_indexed_ui_and_known_events_are_exposed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "UI").mkdir()
            (root / "UI" / "present.assetbundle").write_bytes(b"resource")
            (root / "Event" / "xml").mkdir(parents=True)
            (root / "Event" / "xml" / "xml_Event_000001.assetbundle").write_bytes(b"event")
            (root / "Event" / "xml" / "unknown.assetbundle").write_bytes(b"ignored")
            index = root / "index.txt"
            index.write_text("0,UI/present,1,\n0,UI/missing,1,\n", encoding="ascii")
            catalog = ResourceCatalog(root, {"AssetListTutorial.txt": index})
            self.assertEqual(catalog.manifests[f"{ROOT_PATH}/AssetListTutorial.txt"],
                             b"0,UI/present,1,0,8\n")
            self.assertEqual(len(catalog.files), 2)
            self.assertIn(f"{ROOT_PATH}/Android/Event/xml/xml_Event_000001.assetbundle", catalog.files)

    def test_on_demand_bundles_do_not_expand_preload_or_override_disabled(self):
        from game import gacha

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            portrait = "UI/img_character/texture_char/No_"
            avatar = "UI/img_character_s/texture_char_s/S_No_"
            names = [portrait+"2969", avatar+"2969", portrait+"4916",
                     "UI/img_stage/texture_stage/bg_No_107", "UI/img_kakeracharacter/character_01",
                     "UI/img_gacha/UI_stepupgacha_02", "UI/img_loginBonus/loginBonus_up_01",
                     "UI/img_newtitle/UI_newtitle_BG_004", "UI/img_home_bg/home_bg06", "QuestMap/map_001"]
            excluded = [avatar+"4916", portrait+"private", portrait+"2/No_3", "QuestMap/map_002",
                        "UI/img_gacha/UI_other", "UI/unlisted"]
            for name in ["UI/preload", *names, *excluded]:
                asset = root / (name + ".assetbundle")
                asset.parent.mkdir(parents=True, exist_ok=True)
                asset.write_bytes(name.encode())
            index = root / "index.txt"
            index.write_text(f"0,UI/preload,1,\n0,{avatar}4916,0,\n0,QuestMap/map_002,0,\n", encoding="ascii")
            catalog = ResourceCatalog(root, {"AssetList_android.txt": index})
            self.assertEqual(catalog.manifests[f"{ROOT_PATH}/AssetList_android.txt"], b"0,UI/preload,1,0,10\n")
            for name in names:
                handler = self.request(catalog, f"{ROOT_PATH}/Android/{name}.assetbundle")
                handler.send_response.assert_called_once_with(200)
                self.assertEqual(handler.wfile.getvalue(), name.encode())
            for name in excluded:
                self.assertNotIn(f"{ROOT_PATH}/Android/{name}.assetbundle", catalog.files)
            self.assertEqual(catalog.complete_models, {2969})
            records = {i: dict(model_id=i, param={}, awake_param={}) for i in (2969, 4916)}
            server = SimpleNamespace(resource_catalog=catalog, character_catalog=records)
            from game import character_collection
            server.character_catalog = character_collection.project(records, server.resource_catalog)
            self.assertEqual(gacha.pool_ids(server.character_catalog), [2969])
            self.assertEqual(gacha.pool_ids(records), [2969, 4916])

    def test_changed_preload_cannot_be_advertised_to_exploration_before_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            names = ("QuestMap/map_001", "UI/img_character/texture_char/No_5")
            index = root / "index.txt"
            index.write_text(f"134217728,{names[0]},1,\n0,{names[1]},1,\n", encoding="ascii")
            for name in names:
                bundle = root / (name + ".assetbundle")
                bundle.parent.mkdir(parents=True)
                bundle.write_bytes(b"old")
            lists = {"AssetList_android.txt": index}
            catalog = ResourceCatalog(root, lists)
            self.assertTrue(catalog.quest_map_available(1))
            self.assertTrue(catalog.portrait_available(5))
            for name in names:
                (root / (name + ".assetbundle")).write_bytes(b"new")
                with self.assertLogs(level="WARNING"):
                    response = self.request(catalog, f"{ROOT_PATH}/Android/{name}.assetbundle")
                response.send_response.assert_called_once_with(503)
            self.assertFalse(catalog.quest_map_available(1))
            self.assertFalse(catalog.portrait_available(5))
            refreshed = ResourceCatalog(root, lists)
            self.assertTrue(refreshed.quest_map_available(1))
            self.assertTrue(refreshed.portrait_available(5))

    def test_reviewed_avatar_is_persisted_and_shared_by_preview_and_download(self):
        from resources import preview
        from admin import resources
        from resources.resource_catalog import AVATARS, PORTRAITS

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / PORTRAITS).mkdir(parents=True)
            (root / AVATARS).mkdir(parents=True)
            for model in (4916, 4917, 4918, 4919, 42):
                (root / PORTRAITS / f"No_{model}.assetbundle").write_bytes(b"portrait")
            (root / AVATARS / "S_No_4917.assetbundle").write_bytes(b"original")
            index = root / "index.txt"
            index.write_text(f"0,{PORTRAITS}/No_4916,1,\n0,{AVATARS}/S_No_4916,1,\n"
                             f"0,{AVATARS}/S_No_4918,0,\n", encoding="ascii")
            lists = {"AssetList_android.txt": index}
            generated = b"UnityFS\0generated-bundle"
            with (mock.patch.object(preview, "generate_avatar",
                                    side_effect=[generated, preview.PreviewError("decode_failed")]) as make,
                  self.assertLogs(level="WARNING")):
                catalog = ResourceCatalog(root, lists)
            self.assertEqual([call.args[1] for call in make.call_args_list], [4916, 4919])
            self.assertEqual(catalog.generated_avatars, {4916})
            self.assertEqual(catalog.complete_models, {4916, 4917})
            self.assertEqual(resources._model_images(catalog)[4916], {"portrait", "avatar"})
            target = root / AVATARS / "S_No_4916.assetbundle"
            url = f"{ROOT_PATH}/Android/{AVATARS}/S_No_"
            self.assertEqual(catalog.files[url + "4916.assetbundle"], target)
            self.assertEqual(target.read_bytes(), generated)
            self.assertEqual(self.request(catalog, url + "4916.assetbundle").wfile.getvalue(), generated)
            self.assertEqual(self.request(catalog, url + "4917.assetbundle").wfile.getvalue(), b"original")
            self.assertNotIn(b"S_No_", catalog.manifests[f"{ROOT_PATH}/AssetList_android.txt"])
            for model in (42, 4918, 4919):
                self.assertFalse((root / AVATARS / f"S_No_{model}.assetbundle").exists())
            with mock.patch.object(preview, "_run_decoder", return_value=b"preview-png") as decode:
                self.assertEqual(preview.character_image(catalog, {"model_id": 4916}, "avatar", None),
                                 b"preview-png")
                decode.assert_called_once_with(generated, "S_No_4916")

            (root / PORTRAITS / "No_4919.assetbundle").unlink()
            with mock.patch.object(preview, "generate_avatar") as make:
                reloaded = ResourceCatalog(root, lists)
                self.assertEqual(reloaded.generated_avatars, {4916})
                self.assertEqual(reloaded.manifests, catalog.manifests)
                self.assertEqual(reloaded.files[url + "4916.assetbundle"], target)
                target.write_bytes(b"recovered original")
                restored = ResourceCatalog(root, lists)
                self.assertFalse(restored.generated_avatars)
                self.assertEqual(self.request(restored, url + "4916.assetbundle").wfile.getvalue(),
                                 b"recovered original")
                make.assert_not_called()

    def test_new_avatar_directory_and_concurrent_original(self):
        from resources import preview
        from resources.resource_catalog import AVATARS, PORTRAITS

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / PORTRAITS).mkdir(parents=True)
            for model in (4916, 4917):
                (root / PORTRAITS / f"No_{model}.assetbundle").write_bytes(b"portrait")
            index = root / "index.txt"
            index.write_text(f"0,{PORTRAITS}/No_4916,1,\n", encoding="ascii")
            original = root / AVATARS / "S_No_4917.assetbundle"

            def build(source, model, metadata):
                if model == 4917:
                    original.write_bytes(b"supplied meanwhile")
                return b"generated"

            with mock.patch.object(preview, "generate_avatar", side_effect=build), self.assertLogs(level="WARNING"):
                catalog = ResourceCatalog(root, {"AssetList_android.txt": index})
            self.assertEqual(catalog.generated_avatars, {4916})
            self.assertEqual(original.read_bytes(), b"supplied meanwhile")
            self.assertEqual((original.parent / "S_No_4916.assetbundle").read_bytes(), b"generated")

    def test_on_demand_link_outside_root_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "resource"
            (root / "QuestMap").mkdir(parents=True)
            (root / "UI").mkdir()
            (root / "UI/preload.assetbundle").write_bytes(b"asset")
            index = root.parent / "index.txt"
            index.write_text("0,UI/preload,1,\n", encoding="ascii")
            try:
                (root / "QuestMap/map_001.assetbundle").symlink_to(index)
            except OSError as error:
                self.skipTest(str(error))
            with self.assertRaisesRegex(ValueError, "bundle file link"):
                ResourceCatalog(root, {"AssetList_android.txt": index})

    def test_model_image_index_is_reused_for_catalog_instance(self):
        from admin import resources

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "UI" / "img_character" / "texture_char").mkdir(parents=True)
            (root / "UI" / "img_character_s" / "texture_char_s").mkdir(parents=True)
            (root / "UI" / "img_character" / "texture_char" / "No_1.assetbundle").write_bytes(b"portrait")
            (root / "UI" / "img_character_s" / "texture_char_s" / "S_No_2.assetbundle").write_bytes(b"avatar")
            index = root / "index.txt"
            index.write_text(
                "0,UI/img_character/texture_char/No_1,1,\n"
                "0,UI/img_character_s/texture_char_s/S_No_2,1,\n", encoding="ascii")
            catalog = ResourceCatalog(root, {"AssetListTutorial.txt": index})
            first = resources._model_images(catalog)
            self.assertEqual(first, {1: {"portrait"}, 2: {"avatar"}})
            self.assertIs(resources._model_images(catalog), first)

    def test_rejects_empty_or_unsafe_index(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            index = root / "index.txt"
            for content in ("0,UI/missing,1,\n", "0,UI/../outside,1,\n"):
                index.write_text(content, encoding="ascii")
                with self.assertRaises(ValueError):
                    ResourceCatalog(root, {"AssetListTutorial.txt": index})

    def test_fixed_runtime_resource_and_partial_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            root, catalog = load_runtime_catalog(runtime)
            self.assertIsNone(root)
            self.assertFalse(catalog.configured)
            (runtime / "resource-root.txt").write_text("ignored", encoding="utf-8")
            self.assertIsNone(load_runtime_catalog(runtime)[0])
            (runtime / "resource" / "UI").mkdir(parents=True)
            (runtime / "resource" / "UI" / "sample.assetbundle").write_bytes(b"fixture")
            with self.assertRaisesRegex(FileNotFoundError, "both asset lists"):
                load_runtime_catalog(runtime)
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            root, catalog = load_runtime_catalog(runtime)
            self.assertEqual(root, runtime / "resource")
            self.assertIn(f"{ROOT_PATH}/Android/UI/sample.assetbundle", catalog.files)

    def test_fixed_runtime_paths_reject_outside_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            runtime = base / "runtime"
            runtime.mkdir()
            (runtime / "resource" / "UI").mkdir(parents=True)
            (runtime / "resource" / "UI" / "sample.assetbundle").write_bytes(b"fixture")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            source = runtime / "AssetList.txt"
            outside = base / "outside.txt"
            outside.write_text("0,UI/sample,1,\n", encoding="ascii")
            source.unlink()
            try:
                source.symlink_to(outside)
            except OSError as error:
                self.skipTest(f"file symlinks unavailable: {error}")
            with self.assertRaisesRegex(ValueError, "fixed runtime paths"):
                load_runtime_catalog(runtime)

    def test_preload_versions_follow_content_across_deployments(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / "original"
            ui = runtime / "resource" / "UI"
            ui.mkdir(parents=True)
            for asset in ("first", "other"):
                (ui / (asset + ".assetbundle")).write_bytes(b"abc")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/first,1,\n0,UI/first,1,\n0,UI/other,1,\n", encoding="ascii")

            state = Path(directory) / "state"
            state.mkdir()
            with self.assertRaises(FileNotFoundError):
                load_runtime_catalog(state, assets=state / "absent")

            def check(version):
                _, catalog = load_runtime_catalog(state, assets=runtime)
                for name in ("AssetList_android.txt", "AssetListTutorial.txt"):
                    self.assertEqual(catalog.manifests[f"{ROOT_PATH}/{name}"],
                                     f"0,UI/first,1,{version},3\n0,UI/other,1,0,3\n".encode())
                return catalog

            check(0)
            runtime = shutil.copytree(runtime, Path(directory) / "moved")
            asset = runtime / "resource/UI/first.assetbundle"
            asset.touch()
            old = check(0)
            asset.write_bytes(b"xyz")
            with self.assertLogs(level="WARNING"):
                self.request(old, ROOT_PATH + "/Android/UI/first.assetbundle").send_response.assert_called_once_with(503)
            check(1)
            check(1)
            asset.unlink()
            load_runtime_catalog(state, assets=runtime)
            asset.write_bytes(b"abc")
            check(2)
            self.assertFalse((runtime / "resource-versions.json").exists())
            index = state / "resource-versions.json"
            index.write_text('{"UI/first":["invalid",2]}', encoding="ascii")
            with self.assertRaisesRegex(ValueError, "invalid resource version"):
                load_runtime_catalog(state, assets=runtime)

    def test_conditional_resource_download_over_http(self):
        with tempfile.TemporaryDirectory() as directory, HTTPServer(("127.0.0.1", 0), ResourceHandler) as server:
            root = Path(directory)
            (root / "UI").mkdir()
            asset = root / "UI/sample.assetbundle"
            asset.write_bytes(b"original")
            index = root / "list.txt"
            index.write_text("0,UI/sample,1,\n", encoding="ascii")
            server.resource_catalog = ResourceCatalog(root, {"AssetList_android.txt": index})
            server.game_endpoint = endpoint(server.server_port)
            thread = Thread(target=server.serve_forever, args=(0.01,), daemon=True)
            thread.start()
            try:
                def get(path, tag=""):
                    conn = HTTPConnection(*server.server_address, timeout=5)
                    try:
                        conn.request("GET", ROOT_PATH + path, headers={"If-None-Match": tag} if tag else {})
                        reply = conn.getresponse()
                        return reply.status, reply.headers, reply.read()
                    finally:
                        conn.close()

                for path in ("/AssetList_android.txt", "/Android/UI/sample.assetbundle"):
                    status, headers, body = get(path)
                    self.assertEqual(status, 200)
                    self.assertTrue(body)
                    self.assertEqual(headers["Cache-Control"], "private, no-cache")
                    tag = headers["ETag"]
                    for condition in (tag, '"other", W/' + tag, "*"):
                        status, headers, body = get(path, condition)
                        self.assertEqual((status, headers["ETag"], body), (304, tag, b""))
                    self.assertEqual(get(path, '"stale"')[0], 200)
                asset.write_bytes(b"modified")
                server.resource_catalog = ResourceCatalog(root, {"AssetList_android.txt": index})
                status, headers, body = get(path, tag)
                self.assertEqual((status, body), (200, b"modified"))
                self.assertNotEqual(headers["ETag"], tag)
                asset.unlink()
                with self.assertLogs(level="WARNING"):
                    self.assertEqual(get(path, "*")[0], 404)
            finally:
                server.shutdown()
                thread.join()

    def request(self, catalog, target):
        handler = object.__new__(ResourceHandler)
        handler.server = SimpleNamespace(resource_catalog=catalog)
        handler.headers = Message()
        handler.path = target
        handler.request_handler = "unmatched"
        handler.send_response = mock.Mock()
        handler.send_header = mock.Mock()
        handler.end_headers = mock.Mock()
        handler.wfile = io.BytesIO()
        handler.game_access = mock.Mock(return_value=None)
        handler.do_GET()
        return handler

    def test_missing_disabled_and_unregistered_resources_remain_distinct_404s(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "UI").mkdir()
            for name in ("present", "disabled", "unlisted"):
                (root / "UI" / f"{name}.assetbundle").write_bytes(b"resource")
            index = root / "index.txt"
            index.write_text(
                "0,UI/present,1,\n0,UI/disabled,0,\n0,UI/missing,1,\n", encoding="ascii")
            catalog = ResourceCatalog(root, {"AssetListTutorial.txt": index})
            for name, reason in (("disabled", "resource_disabled"),
                                 ("missing", "resource_file_missing"),
                                 ("unlisted", "resource_not_registered"),
                                 ("img_character_s/texture_char_s/S_No_301919",
                                  "resource_not_registered")):
                target = f"{ROOT_PATH}/Android/UI/{name}.assetbundle"
                with self.subTest(name=name), self.assertLogs(level="WARNING") as logs:
                    handler = self.request(catalog, target + "?token=private")
                handler.send_response.assert_called_once_with(404)
                details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
                self.assertEqual((details["path"], details["handler"], details["reason_code"]),
                                 (target, "resource", reason))
                self.assertNotIn("private", logs.output[0])

    def test_exact_whitelist_paths_and_bytes_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "UI").mkdir()
            asset = root / "UI" / "present.assetbundle"
            asset.write_bytes(b"original-resource")
            index = root / "index.txt"
            index.write_text("0,UI/present,1,\n", encoding="ascii")
            catalog = ResourceCatalog(root, {"AssetListTutorial.txt": index})
            target = f"{ROOT_PATH}/Android/UI/present.assetbundle"
            for path, body in ((target, b"original-resource"),
                               (f"{ROOT_PATH}/AssetListTutorial.txt", b"0,UI/present,1,0,17\n")):
                handler = self.request(catalog, path)
                handler.send_response.assert_called_once_with(200)
                self.assertEqual(handler.wfile.getvalue(), body)
            for path in (target.replace("/~app03", "/\\~app03"), target.replace("UI", "ui"),
                         target.replace("present", "%70resent"), target.replace("UI", "UI/.."),
                         target.replace("Android", "android"), target.replace("v63000", "v63001"),
                         target.replace("UI/", "UI\\"),
                         target.replace("present", "..%2fpresent")):
                with self.subTest(path=path), self.assertLogs(level="WARNING"):
                    handler = self.request(catalog, path)
                handler.send_response.assert_called_once_with(404)
                self.assertNotEqual(handler.wfile.getvalue(), b"original-resource")
            with self.assertLogs(level="WARNING"):
                handler = self.request(catalog, target + "?token=private")
            handler.send_response.assert_called_once_with(400)
            asset.unlink()
            with self.assertLogs(level="WARNING") as logs:
                handler = self.request(catalog, target)
            handler.send_response.assert_called_once_with(404)
            self.assertIn('"reason_code":"resource_file_missing"', logs.output[0])

    def test_message_timestamp_reads_real_file_and_accepts_client_query(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            resource = runtime / "resource"
            (resource / "UI").mkdir(parents=True)
            (resource / "UI" / "sample.assetbundle").write_bytes(b"fixture")
            (resource / "Message").mkdir()
            timestamp = resource / "Message" / "MessageTimeStamp.txt"
            timestamp.write_bytes(b"134419861825914020\n")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            _, catalog = load_runtime_catalog(runtime)
            self.assertEqual(catalog.files[MESSAGE_TIMESTAMP_PATH], timestamp.resolve())
            target = MESSAGE_TIMESTAMP_PATH + "?datetime=134419861825914020"
            handler = self.request(catalog, target)
            handler.send_response.assert_called_once_with(200)
            handler.send_header.assert_any_call("Content-Type", "text/plain; charset=utf-8")
            handler.send_header.assert_any_call("Cache-Control", "no-store")
            self.assertEqual(handler.wfile.getvalue(), b"134419861825914020\n")
            self.assertEqual(self.request(catalog, MESSAGE_TIMESTAMP_PATH).wfile.getvalue(),
                             b"134419861825914020\n")
            for legacy in (f"{ROOT_PATH}/Android/UI/sample.assetbundle",
                           f"{ROOT_PATH}/AssetList_android.txt",
                           f"{ROOT_PATH}/AssetListTutorial.txt"):
                handler = self.request(catalog, legacy)
                handler.send_response.assert_called_once_with(200)
            timestamp.unlink()
            with self.assertLogs(level="WARNING") as logs:
                handler = self.request(catalog, target)
            handler.send_response.assert_called_once_with(404)
            details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
            self.assertEqual((details["path"], details["handler"], details["reason_code"]),
                             (MESSAGE_TIMESTAMP_PATH, "resource", "resource_file_missing"))

    def test_missing_message_timestamp_uses_client_defaults_only_for_exact_path(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            resource = runtime / "resource"
            (resource / "UI").mkdir(parents=True)
            (resource / "UI" / "sample.assetbundle").write_bytes(b"fixture")
            (resource / "Message").mkdir()
            (resource / "Message" / "other.txt").write_bytes(b"not exposed")
            (runtime / "outside.txt").write_bytes(b"not under resource root")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            _, catalog = load_runtime_catalog(runtime)
            target = MESSAGE_TIMESTAMP_PATH + "?datetime=134419861825914020"
            for url in (MESSAGE_TIMESTAMP_PATH, target):
                handler = self.request(catalog, url)
                handler.send_response.assert_called_once_with(200)
                handler.send_header.assert_any_call("Content-Type", "text/plain; charset=utf-8")
                handler.send_header.assert_any_call("Cache-Control", "no-store")
                self.assertEqual(handler.wfile.getvalue().split(b"\n"), [b"0"] * 5)
            for path, reason in (
                (f"{ROOT_PATH}/Android/Message/other.txt?datetime=1", "resource_not_registered"),
                (f"{ROOT_PATH}/Android/Message/../UI/sample.assetbundle", "resource_not_registered"),
                (f"{ROOT_PATH}/Android/Message/%2e%2e/UI/sample.assetbundle", "resource_not_registered"),
                (f"{ROOT_PATH}/Android/Message/messagetimestamp.txt", "resource_not_registered"),
                ("/outside.txt", "get_route_not_implemented"),
            ):
                with self.subTest(path=path), self.assertLogs(level="WARNING") as logs:
                    handler = self.request(catalog, path)
                handler.send_response.assert_called_once_with(404)
                details = json.loads(logs.records[0].getMessage().split("details=", 1)[1])
                self.assertEqual(details["reason_code"], reason)
            with self.assertLogs(level="WARNING") as logs:
                handler = self.request(ResourceCatalog(), target)
            handler.send_response.assert_called_once_with(404)
            self.assertIn('"reason_code":"resource_catalog_not_configured"', logs.output[0])

    def test_message_timestamp_symlink_outside_root_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            runtime = base / "runtime"
            resource = runtime / "resource"
            (resource / "UI").mkdir(parents=True)
            (resource / "UI" / "sample.assetbundle").write_bytes(b"fixture")
            (resource / "Message").mkdir()
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            outside = base / "outside.txt"
            outside.write_bytes(b"private marker")
            timestamp = resource / "Message" / "MessageTimeStamp.txt"
            try:
                timestamp.symlink_to(outside)
            except OSError as error:
                self.skipTest(f"file symlinks unavailable: {error}")
            with self.assertRaisesRegex(ValueError, "resource outside source root"):
                load_runtime_catalog(runtime)

    def test_unconfigured_catalog_and_disabled_duplicate_do_not_mask_missing_file(self):
        with self.assertLogs(level="WARNING") as logs:
            handler = self.request(ResourceCatalog(), f"{ROOT_PATH}/Android/UI/missing.assetbundle")
        handler.send_response.assert_called_once_with(404)
        self.assertIn('"reason_code":"resource_catalog_not_configured"', logs.output[0])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "UI").mkdir()
            (root / "UI" / "present.assetbundle").write_bytes(b"resource")
            index = root / "index.txt"
            index.write_text(
                "0,UI/present,1,\n0,UI/missing,1,\n0,UI/missing,0,\n0,UI/present,0,\n",
                encoding="ascii")
            catalog = ResourceCatalog(root, {"AssetListTutorial.txt": index})
            self.assertEqual(catalog.unavailable[f"{ROOT_PATH}/Android/UI/missing.assetbundle"],
                             "resource_file_missing")
            handler = self.request(catalog, f"{ROOT_PATH}/Android/UI/present.assetbundle")
            handler.send_response.assert_called_once_with(200)


if __name__ == "__main__":
    unittest.main()
