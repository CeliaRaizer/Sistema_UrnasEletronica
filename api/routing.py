from django.urls import path

from .consumers import PainelConsumer

websocket_urlpatterns = [path("ws/painel/", PainelConsumer.as_asgi())]
