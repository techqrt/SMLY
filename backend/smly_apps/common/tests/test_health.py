import threading
from unittest import mock

from django.db import connections
from django.test import TestCase, override_settings
from fakeredis import TcpFakeServer

from smly.celery import app


class HealthTests(TestCase):
    databases = {"default", "archive"}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.redis = TcpFakeServer(("127.0.0.1", 0))
        cls.redis.daemon_threads = True
        threading.Thread(target=cls.redis.serve_forever, daemon=True).start()
        cls.redis_url = f"redis://127.0.0.1:{cls.redis.server_address[1]}/0"

    @classmethod
    def tearDownClass(cls):
        cls.redis.shutdown()
        cls.redis.server_close()
        super().tearDownClass()

    def test_up(self):
        with override_settings(REDIS_URL=self.redis_url):
            response = self.client.get("/health/", HTTP_AUTHORIZATION="Bearer not-a-token")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["data"], {"database": "up", "archive": "up", "redis": "up"})

    def test_redis_down(self):
        with override_settings(REDIS_URL="redis://127.0.0.1:1/0"), self.assertLogs("smly_apps.common.health"):
            response = self.client.get("/health/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["data"], {"database": "up", "archive": "up", "redis": "down"})

    def test_database_down(self):
        broken = mock.patch.object(connections["default"], "cursor", side_effect=OSError("db host secret"))
        with override_settings(REDIS_URL=self.redis_url), broken, self.assertLogs("smly_apps.common.health"):
            response = self.client.get("/health/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["data"]["database"], "down")
        self.assertNotIn("db host secret", response.content.decode())

    def test_archive_database_down(self):
        broken = mock.patch.object(connections["archive"], "cursor", side_effect=OSError("gone"))
        with override_settings(REDIS_URL=self.redis_url), broken, self.assertLogs("smly_apps.common.health"):
            response = self.client.get("/health/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["data"], {"database": "up", "archive": "down", "redis": "up"})

    def test_head(self):
        with override_settings(REDIS_URL=self.redis_url):
            self.assertEqual(self.client.head("/health/").status_code, 200)
        with override_settings(REDIS_URL="redis://127.0.0.1:1/0"), self.assertLogs("smly_apps.common.health"):
            self.assertEqual(self.client.head("/health/").status_code, 503)


class SchemaTests(TestCase):
    def test_schema_is_not_public(self):
        self.assertIn(self.client.get("/api/schema/").status_code, (401, 403))


class CeleryTests(TestCase):
    def test_app_reads_django_settings(self):
        self.assertTrue(app.conf.broker_url.startswith("redis://"))
        self.assertEqual(app.conf.timezone, "UTC")


class NotFoundTests(TestCase):
    def test_unknown_url_uses_the_envelope(self):
        response = self.client.get("/nowhere/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"status": False, "message": "Not found", "error": ["Not found"]})
