from django.test import SimpleTestCase
from django.urls import URLResolver, get_resolver

from smly_apps.common.permissions import DenyAll


def routes(patterns, prefix: str = ""):
    for entry in patterns:
        path = prefix + str(entry.pattern)
        if isinstance(entry, URLResolver):
            yield from routes(entry.url_patterns, path)
        else:
            yield path, entry.callback


class RoutePermissionTests(SimpleTestCase):
    def test_every_route_declares_a_permission(self):
        found = list(routes(get_resolver().url_patterns))
        self.assertTrue(found)
        for path, callback in found:
            with self.subTest(path=path):
                view = getattr(callback, "cls", None)
                self.assertIsNotNone(view, "not a DRF view")
                self.assertTrue(view.permission_classes)
                self.assertNotIn(DenyAll, view.permission_classes, "no permission declared")
