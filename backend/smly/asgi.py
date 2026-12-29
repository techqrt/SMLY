import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "smly.settings")

# Django has to be set up before anything that touches models is imported.
http_application = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402

from smly_apps.notifications.routing import websocket_urlpatterns  # noqa: E402

# No origin check: nothing is sent on cookies, a socket proves itself with a token.
application = ProtocolTypeRouter({"http": http_application, "websocket": URLRouter(websocket_urlpatterns)})
