"""Exact manifest entries and known v63000 on-demand bundle families."""

import hashlib
import logging
import pathlib
import re
from urllib.parse import urlsplit

from game import account_handler
from game.http_content import send_content
from game.resources import avatars
from game.resource_versions import ResourceVersions
from game.quest_map_assets import MAP_IDS


ROOT_PATH = "/~app03/AssetBundles/v63000"
MESSAGE_TIMESTAMP_NAME = "Message/MessageTimeStamp.txt"
MESSAGE_TIMESTAMP_PATH = f"{ROOT_PATH}/Android/{MESSAGE_TIMESTAMP_NAME}"
NAME = re.compile(r"[A-Za-z0-9_]+(?:/[A-Za-z0-9_]+)*\Z", re.ASCII)
EVENT_NAME = re.compile(
    r"Event/(?:xml/xml_Event_[0-9]{6}|txt/txt_Event_[0-9]{6}"
    r"|Event_[0-9]{6}_bin)\.assetbundle\Z", re.ASCII
)
QUEST_BUNDLES = frozenset(f"QuestMap/map_{i:03d}" for i in MAP_IDS)
MAX_LIST_SIZE = 8 * 1024 * 1024
PORTRAITS = "UI/img_character/texture_char"
AVATARS = "UI/img_character_s/texture_char_s"
# The APK constructs these URLs by ID even when neither preload list names them.
ON_DEMAND = {
    PORTRAITS: r"No_[0-9]{1,10}",
    AVATARS: r"S_No_[0-9]{1,10}",
    "UI/img_kakeracharacter": r"character_[0-9]{2}",
    "UI/img_stage/texture_stage": r"bg_No_[0-9]{1,6}",
    "UI/img_gacha": r"UI_(?:10ren_sengoku_gacha|sengokugacha|stepupgacha|medalgacha)(?:_[0-9]{2})?",
    "UI/img_home_bg": r"home_bg[0-9]{2}",
    "UI/img_loginBonus": r"loginBonus_up_[0-9]{2}",
    "UI/img_newtitle": r"UI_newtitle_BG_[0-9]{3}",
    "QuestMap": r"map_[0-9]{3}",
}
MODEL_BUNDLE = re.compile("|".join(
    f"{re.escape(folder)}/{ON_DEMAND[folder]}" for folder in (PORTRAITS, AVATARS)
))


def load_runtime_catalog(runtime, *, assets=None):
    runtime = pathlib.Path(runtime).resolve()
    directory = runtime if assets is None else pathlib.Path(assets).resolve()
    root = directory / "resource"
    lists = (directory / "AssetList.txt", directory / "AssetListTutorial.txt")
    present = [path.exists() for path in (root, *lists)]
    if assets is None and not any(present):
        return None, ResourceCatalog()
    if not all(present):
        raise FileNotFoundError("resource and both asset lists must be configured together")
    if not root.is_dir() or not all(path.is_file() for path in lists):
        raise FileNotFoundError("resource root must be a directory and asset lists must be regular files")
    if not all(path.resolve(strict=True) == path for path in (root, *lists)):
        raise ValueError("resource root and asset lists must use their fixed runtime paths")
    return root, ResourceCatalog(root, {
        "AssetListTutorial.txt": lists[1],
        "AssetList_android.txt": lists[0],
    }, version_path=runtime / "resource-versions.json")


def _record_disabled_resource(self, name, disabled):
    if NAME.fullmatch(name) and name.startswith(("UI/", "QuestMap/")):
        url = f"{ROOT_PATH}/Android/{name}.assetbundle"
        disabled.add(url)
        self.unavailable.setdefault(url, "resource_disabled")


class ResourceCatalog:
    def __init__(self, source_root=None, lists=None, *, version_path=None):
        self.preload_digests = {}
        self.preload_quest_maps = False
        self.configured = source_root is not None and lists is not None
        self.unavailable = {}
        self.complete_models = None
        self.generated_avatars = frozenset()
        if source_root is None and lists is None:
            self.files = {}
            self.manifests = {}
            return
        if source_root is None or lists is None:
            raise ValueError("resource root and asset lists must be configured together")
        source_root = pathlib.Path(source_root).resolve(strict=True)
        self.source_root = source_root
        self.files = {}
        self.manifests = {}
        recorded = avatars.recorded_bundles(source_root / AVATARS)
        versions = ResourceVersions(version_path)
        disabled = set()
        tutorial = "AssetListTutorial.txt"
        tutorial_names = set()
        for manifest_name in sorted(lists, key=lambda name: name != tutorial):
            source_list = lists[manifest_name]
            lines = []
            seen = set()
            source_list = pathlib.Path(source_list)
            if source_list.stat().st_size > MAX_LIST_SIZE:
                raise ValueError("source catalog is too large")
            for row in source_list.read_text(encoding="utf-8-sig").splitlines():
                fields = row.split(",")
                if len(fields) < 3:
                    continue
                category, name = fields[:2]
                if fields[2] != "1":
                    _record_disabled_resource(self, name, disabled)
                    continue
                if not category.isascii() or not category.isdecimal() or not NAME.fullmatch(name):
                    raise ValueError("invalid source catalog row")
                # SystemIO uses 0x08000000 | map_id for quest TextAssets.
                quest = name in QUEST_BUNDLES and int(category) == 0x08000000
                if not name.startswith("UI/") and not quest:
                    continue
                key = (int(category), name)
                if key in seen:
                    continue
                seen.add(key)
                file = source_root.joinpath(*name.split("/")).with_suffix(".assetbundle")
                if not file.is_file():
                    self.unavailable[f"{ROOT_PATH}/Android/{name}.assetbundle"] = "resource_file_missing"
                    continue
                file = file.resolve(strict=True)
                if not file.is_relative_to(source_root):
                    raise ValueError("resource outside source root")
                if file.name in recorded and file.parent == source_root / AVATARS:
                    continue  # Generated bundles stay on-demand even after a restart.
                url = f"{ROOT_PATH}/Android/{name}.assetbundle"
                self.files[url] = file
                self.preload_quest_maps |= quest
                version, size, self.preload_digests[url] = versions.register(name, file)
                # 6.3.0 constructs model URLs by ID. Keep the tutorial set and
                # publish revisions for devices that cached an earlier version.
                if manifest_name == tutorial:
                    tutorial_names.add(name)
                elif (manifest_name == "AssetList_android.txt" and tutorial in lists
                      and version == 0 and name not in tutorial_names
                      and MODEL_BUNDLE.fullmatch(name)):
                    continue
                lines.append(f"{int(category)},{name},1,{version},{size}\n")
            if not lines:
                raise ValueError("no locally available resources")
            self.manifests[f"{ROOT_PATH}/{manifest_name}"] = "".join(lines).encode("ascii")
        self._register_on_demand(disabled, recorded)
        event_root = source_root / "Event"
        if event_root.is_dir():
            for candidate in event_root.rglob("*.assetbundle"):
                name = candidate.relative_to(source_root).as_posix()
                if not EVENT_NAME.fullmatch(name):
                    continue
                file = candidate.resolve(strict=True)
                if not file.is_relative_to(source_root) or not file.is_file():
                    raise ValueError("resource outside source root")
                self.files[f"{ROOT_PATH}/Android/{name}"] = file
        timestamp = source_root.joinpath(*MESSAGE_TIMESTAMP_NAME.split("/"))
        if timestamp.is_file():
            timestamp = timestamp.resolve(strict=True)
            if not timestamp.is_relative_to(source_root):
                raise ValueError("resource outside source root")
            self.files[MESSAGE_TIMESTAMP_PATH] = timestamp
        else:
            # v63000 MessageManager splits on LF and defaults missing timestamps
            # to zero. Index 0 is reserved for SYSTEM, indices 1..4 are parsed.
            self.manifests[MESSAGE_TIMESTAMP_PATH] = b"0\n0\n0\n0\n0"
        versions.publish()

    def _available(self, url):
        path = self.files.get(url)
        if path is None or not path.is_file():
            return False
        # GET rejects changed preload bytes with 503 until the next publication.
        expected = self.preload_digests.get(url)
        if expected is None:
            return True
        try:
            return hashlib.sha256(path.read_bytes()).hexdigest() == expected
        except OSError:
            return False

    def quest_map_available(self, map_id):
        url = f"{ROOT_PATH}/Android/QuestMap/map_{map_id:03d}.assetbundle"
        return self._available(url)

    def portrait_available(self, model):
        url = f"{ROOT_PATH}/Android/{PORTRAITS}/No_{model}.assetbundle"
        return self._available(url)

    def avatar_available(self, model):
        return self._available(f"{ROOT_PATH}/Android/{AVATARS}/S_No_{model}.assetbundle")

    def _register_on_demand(self, disabled, recorded):
        prefix = f"{ROOT_PATH}/Android/"
        for folder, pattern in ON_DEMAND.items():
            directory = self.source_root / folder
            if not directory.is_dir():
                continue
            if directory.resolve(strict=True) != directory:
                raise ValueError("unexpected bundle directory link")
            filename = re.compile(pattern + r"\.assetbundle")
            for path in directory.iterdir():
                if not filename.fullmatch(path.name):
                    continue
                url = f"{prefix}{folder}/{path.name}"
                if url in self.files or url in self.unavailable or not path.is_file():
                    continue
                if path.is_symlink():
                    raise ValueError("unexpected bundle file link")
                self.files[url] = path
        portraits = prefix + PORTRAITS + "/No_"
        avatar_urls = prefix + AVATARS + "/S_No_"
        self._supply_avatars(portraits, avatar_urls, disabled, recorded)
        models = set()
        for url in self.files:
            if url.startswith(portraits) and avatar_urls + url[len(portraits):] in self.files:
                number = url[len(portraits):-len(".assetbundle")]
                if re.fullmatch(r"[1-9][0-9]{0,9}", number):
                    models.add(int(number))
        self.complete_models = frozenset(models)

    def _supply_avatars(self, portraits, avatar_urls, disabled, recorded):
        """reviewed portrait-only resources."""

        directory = self.source_root / AVATARS
        metadata = None
        previous_count = len(recorded)
        for model in avatars.CROPS:
            suffix = f"{model}.assetbundle"
            source = self.files.get(portraits + suffix)
            target = avatar_urls + suffix
            if source is None or target in self.files or target in disabled:
                continue
            from game.resources import preview

            if metadata is None:
                metadata = preview.metadata_path(self.source_root.parent, self.source_root)
            try:
                bundle = preview.generate_avatar(source, model, metadata)
                self.files[target] = avatars.install(directory, model, bundle, recorded)
            except (OSError, ValueError, preview.PreviewError) as error:
                logging.warning("Cannot generate S_No_%d: %s", model, error)
                if isinstance(error, preview.PreviewError) and error.code in (
                        "dependency_missing", "decode_guard_unavailable"):
                    break
                continue
            self.unavailable.pop(target, None)
        if len(recorded) > previous_count:
            try:
                avatars.save_records(directory, recorded)
            except OSError as error:
                logging.warning("Cannot save generated avatar index: %s", error)
        self.generated_avatars = frozenset(
            model for model in avatars.CROPS if f"S_No_{model}.assetbundle" in recorded
            and avatar_urls + f"{model}.assetbundle" in self.files)


class ResourceHandler(account_handler.AccountHandler):
    def do_GET(self):
        parsed = urlsplit(self.path)
        catalog = self.server.resource_catalog
        if parsed.path in catalog.manifests:
            self.request_handler = "resource"
            if parsed.query and parsed.path != MESSAGE_TIMESTAMP_PATH:
                self.error_reason = "resource_query_not_allowed"
                self.respond(400, {"error": "invalid request"})
                return
            if self.game_access():
                self.respond(403, {"error": "access denied"})
                return
            self.send_resource(parsed.path, catalog.manifests[parsed.path], "text/plain; charset=utf-8")
        elif parsed.path in catalog.files:
            self.request_handler = "resource"
            is_timestamp = parsed.path == MESSAGE_TIMESTAMP_PATH
            if parsed.query and not is_timestamp:
                self.error_reason = "resource_query_not_allowed"
                self.respond(400, {"error": "invalid request"})
                return
            if self.game_access():
                self.respond(403, {"error": "access denied"})
                return
            try:
                event = re.fullmatch(re.escape(ROOT_PATH) +
                                     r"/Android/Event/(xml|txt)/\1_Event_([0-9]{6})\.assetbundle", parsed.path)
                body = None
                if event:
                    from database import story_store
                    from game.resources import events
                    changes = story_store.edits(getattr(self.server, "db", None))
                    body = events.bundle(catalog, int(event[2]), event[1], changes)
                if body is None:
                    body = catalog.files[parsed.path].read_bytes()
            except FileNotFoundError:
                self.error_reason = "resource_file_missing"
                self.respond(404, {"error": "not found"})
                return
            self.send_resource(
                parsed.path, body, "text/plain; charset=utf-8" if is_timestamp else "application/octet-stream")
        elif parsed.path == ROOT_PATH or parsed.path.startswith(ROOT_PATH + "/"):
            self.request_handler = "resource"
            self.error_reason = (catalog.unavailable.get(parsed.path, "resource_not_registered")
                                 if catalog.configured else "resource_catalog_not_configured")
            self.respond(404, {"error": "not found"})
        else:
            super().do_GET()

    def send_resource(self, path, body, content_type):
        # MessageTimeStamp is a freshness probe with a client-supplied query.
        digest = None
        if path != MESSAGE_TIMESTAMP_PATH:
            digest = hashlib.sha256(body).hexdigest()
            expected = self.server.resource_catalog.preload_digests.get(path)
            if expected is not None and expected != digest:
                self.error_reason = "resource_changed_since_startup"
                self.respond(503, {"error": "resource changed since startup"})
                return
        send_content(self, body, content_type, digest=digest)
