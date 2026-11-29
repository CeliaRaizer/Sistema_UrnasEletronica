from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from rest_framework.authtoken.models import Token

from .realtime import GRUPO_PAINEL


@database_sync_to_async
def _usuario_do_token(chave):
    t = Token.objects.select_related("user").filter(key=chave).first()
    return t.user if t and t.user.is_active else None


class PainelConsumer(AsyncJsonWebsocketConsumer):
    """
    ws(s)://host/ws/painel/ -- somente o cartório (usuário logado) acompanha em tempo real.
    A autenticação é a PRIMEIRA mensagem ({"token": "..."}), não a URL: tokens em query string vazam
    em logs de acesso e do proxy.
    """
    async def connect(self):
        self.autenticado = False
        await self.accept()

    async def receive_json(self, content, **kwargs):
        if self.autenticado:
            return
        usuario = await _usuario_do_token(str(content.get("token", "")))
        if usuario is None:
            await self.close(code=4401)
            return
        self.autenticado = True
        await self.channel_layer.group_add(GRUPO_PAINEL, self.channel_name)
        await self.send_json({"tipo": "conectado"})

    async def disconnect(self, code):
        await self.channel_layer.group_discard(GRUPO_PAINEL, self.channel_name)

    async def evento_painel(self, mensagem):
        await self.send_json(mensagem["evento"])
