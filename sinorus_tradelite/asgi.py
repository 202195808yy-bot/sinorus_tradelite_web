import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sinorus_tradelite.settings")

django_asgi_app = get_asgi_application()


async def application(scope, receive, send):
    if scope["type"] == "websocket":
        from comms.ws import websocket_application

        await websocket_application(scope, receive, send)
        return
    await django_asgi_app(scope, receive, send)
