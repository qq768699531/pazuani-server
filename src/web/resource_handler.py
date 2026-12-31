"""Serve published asset bundles and manifests."""

import hashlib
import re
from urllib.parse import urlsplit

from game import story_progress
from resources.resource_catalog import ROOT_PATH, MESSAGE_TIMESTAMP_PATH, ANDROID_LIST
from . import account_handler
from .http_content import send_content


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
                    body = story_progress.event_bundle(self.server.db, catalog, int(event[2]), event[1])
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
        cache = self.server.resource_catalog.cache
        cookie = self.headers.get("Cookie", "")
        if cache and path == ANDROID_LIST:
            body = cache.extend(cookie, body)
        digest = None
        if path != MESSAGE_TIMESTAMP_PATH:
            digest = hashlib.sha256(body).hexdigest()
            expected = self.server.resource_catalog.preload_digests.get(path)
            if expected is not None and expected != digest:
                self.error_reason = "resource_changed_since_startup"
                self.respond(503, {"error": "resource changed since startup"})
                return
        headers = [("Vary", "Cookie")] if cache and path == ANDROID_LIST else ()
        send_content(self, body, content_type, digest=digest, headers=headers)
        if cache:
            cache.record(cookie, path)
