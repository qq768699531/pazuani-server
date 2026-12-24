import importlib.util
import json
import os
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch

from database.mysql_store import Pool, TABLES
from tests.mysql_instance import instance


@unittest.skipUnless(importlib.util.find_spec("wiki"), "install portal requirements")
class PortalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = instance()
        with db.admin.cursor() as cur:
            cur.execute("CREATE DATABASE pazuani CHARACTER SET utf8mb4")
            cur.execute("CREATE DATABASE `pazuani-wiki` CHARACTER SET utf8mb4")
        pool = Pool(**db.options, database="pazuani")
        cls.addClassCleanup(pool.close)
        pool.verify(initialize=True)
        root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        private = root / "private"
        private.mkdir()
        (root / "wiki-static").mkdir()
        config = db.options.copy()
        (private / "mysql-password.txt").write_text(config.pop("password"))
        (private / "mysql.json").write_text(json.dumps(config))
        (private / "listeners.json").write_text(json.dumps(
            dict(bind="127.0.0.1", port=80, public_origin="http://testserver")))
        for key in ("django.key", "wiki-gateway.key"):
            (private / key).write_text(secrets.token_hex(32))
        cls.enterClassContext(patch.dict(os.environ, PAZUANI_RUNTIME=str(root),
                                        DJANGO_SETTINGS_MODULE="game.admin.portal.settings"))
        import django
        from django.conf import settings
        if settings.configured:
            raise RuntimeError("Run portal tests in a fresh process")
        django.setup()
        from django.core.management import call_command
        from django.db import connection
        cls.addClassCleanup(connection.close)
        call_command("migrate", interactive=False, verbosity=0)
        pool.verify()
        cls.pool = pool

    def test_separate_schemas(self):
        from django.db import connection
        with connection.cursor() as cur:
            cur.execute("SELECT DATABASE()")
            self.assertEqual(cur.fetchone()[0], "pazuani-wiki")
        tables = set(connection.introspection.table_names())
        self.assertTrue({"auth_user", "django_session", "wiki_article"} <= tables)
        self.assertTrue(tables.isdisjoint(TABLES))
        with instance().admin.cursor() as cur:
            cur.execute("SHOW TABLES FROM pazuani")
            self.assertEqual({row[0] for row in cur}, TABLES)

    def test_game_backup_excludes_portal(self):
        from tools.rds import copy_empty
        with instance().admin.cursor() as cur:
            cur.execute("CREATE DATABASE `pazuani-backup` CHARACTER SET utf8mb4")
            copy_empty(self.pool)
            cur.execute("SHOW TABLES FROM `pazuani-backup`")
            self.assertEqual({name for name, in cur}, TABLES)
            with self.assertRaisesRegex(ValueError, "destination must be empty"):
                copy_empty(self.pool)

    def test_permissions(self):
        from django.contrib.auth.models import User, Group
        from django.http import HttpResponse, JsonResponse
        from django.test import Client
        from game.admin.portal import views
        from wiki.models import URLPath
        URLPath.create_root(title="Wiki", content="Test")
        client = Client(enforce_csrf_checks=True)
        def get(path):
            return client.get("/admin/" + path, secure=True)

        with patch.object(views, "internal", return_value=JsonResponse(
                dict(total=0, items=[], page=1, more=False))) as gateway:
            self.assertIn("武将图鉴".encode(), get("").content)
            self.assertEqual(get("login/").status_code, 200)
            self.assertEqual(get("editor/").status_code, 302)
            self.assertEqual(get("wiki/").status_code, 302)
            self.assertEqual(get("api/players").status_code, 403)
            member = User.objects.create_user("member")
            client.force_login(member)
            self.assertEqual(get("editor/").status_code, 403)
            self.assertEqual(gateway.call_count, 1)
            member.groups.add(Group.objects.create(name=views.EDITORS))
            gateway.return_value = HttpResponse("</head>")
            self.assertIn(b'content="editor"', get("editor/").content)
            self.assertEqual(get("api/characters").status_code, 200)
            self.assertEqual(get("api/players").status_code, 403)
            self.assertEqual(get("accounts/").status_code, 403)
            self.assertEqual(get("wiki/").status_code, 200)
            def post(route, **headers):
                return client.post("/admin/api/" + route, {}, content_type="application/json",
                                   secure=True, HTTP_ORIGIN="https://testserver", **headers).status_code
            self.assertEqual(post("characters"), 403)
            token = client.cookies["__Host-pazuani-csrf"].value
            self.assertEqual(post("characters", HTTP_X_CSRFTOKEN=token), 200)
            self.assertEqual(post("players", HTTP_X_CSRFTOKEN=token), 403)
            member.groups.add(Group.objects.create(name=views.ADMINS))
            self.assertEqual(get("api/players").status_code, 200)
            self.assertEqual(get("accounts/").status_code, 403)
            client.force_login(User.objects.create_superuser("admin"))
            self.assertEqual(get("accounts/").status_code, 200)
            self.assertEqual(get("password/").status_code, 200)
