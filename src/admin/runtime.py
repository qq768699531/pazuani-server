"""Attach management settings and caches to the shared HTTP server."""

import os
import threading

from .catalog_files import CatalogFiles


def configure_admin(server, runtime, preview_metadata, preview_atlas_root):
    server.catalog_files = CatalogFiles(server.db.mysql, os.environ.get(
        "PAZUANI_DIRECTUS_UPLOADS", runtime.parent / "directus" / "app" / "uploads"))
    gateway = runtime / "private" / "wiki-gateway.key"
    server.admin_gateway = gateway.read_text().strip() if gateway.exists() else ""
    if gateway.exists() and len(server.admin_gateway) < 50:
        raise ValueError("Invalid admin gateway key")
    server.admin_lock = threading.Lock()
    server.preview_lock = threading.Lock()
    server.preview_catalog = server.resource_catalog
    server.preview_metadata = preview_metadata
    server.preview_atlas_root = preview_atlas_root
