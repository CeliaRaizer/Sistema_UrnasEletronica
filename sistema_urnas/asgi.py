"""ASGI: HTTP pelo Django e WebSocket (/ws/painel/) pelo Channels."""
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'sistema_urnas.settings')
django_asgi = get_asgi_application()  # precisa vir antes de importar o que usa modelos

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402

from api.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter({
    'http': django_asgi,
    # valida o cabeçalho Origin contra ALLOWED_HOSTS (barra páginas de outros sites)
    'websocket': AllowedHostsOriginValidator(URLRouter(websocket_urlpatterns)),
})
