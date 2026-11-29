"""Tempo real: avisa o painel (WebSocket) sempre que algo muda. O painel então recarrega os dados
pela API normal, então o WebSocket carrega só um aviso curto, nunca dados pessoais."""
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

log = logging.getLogger("urnas.realtime")
GRUPO_PAINEL = "painel"


def avisar_painel(tipo, **extra):
    """Publica um evento no grupo do painel. Falha de infraestrutura nunca pode quebrar a operação."""
    camada = get_channel_layer()
    if camada is None:
        return
    try:
        async_to_sync(camada.group_send)(GRUPO_PAINEL, {"type": "evento.painel", "evento": {"tipo": tipo, **extra}})
    except Exception:  # noqa: BLE001
        log.exception("Não foi possível publicar o evento '%s' no painel", tipo)
