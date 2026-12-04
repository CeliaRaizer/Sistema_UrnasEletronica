import json
import logging
import os
import threading

from django.db import connection
from pywebpush import WebPushException, webpush

from .models import Entrega, PushSubscription

log = logging.getLogger("urnas.push")


def configuracao_push():
    return {
        "public_key": os.environ.get("WEBPUSH_VAPID_PUBLIC_KEY", ""),
        "private_key": os.environ.get("WEBPUSH_VAPID_PRIVATE_KEY", ""),
        "subject": os.environ.get("WEBPUSH_VAPID_SUBJECT", ""),
    }


def enviar_push_entrega(entrega_id):
    config = configuracao_push()
    if not all(config.values()):
        log.warning("Web Push não enviado: configure as três variáveis WEBPUSH_VAPID_*.")
        return

    entrega = (Entrega.objects.select_related("urna__secao__local", "local_informado")
               .filter(pk=entrega_id, status=Entrega.ENTREGUE).first())
    if entrega is None:
        return

    urna = entrega.urna
    local = (urna.secao.local if urna.secao_id else entrega.local_informado)
    nome_local = local.nome if local else "local não informado"
    payload = json.dumps({
        "title": "Urna entregue",
        "body": f"Urna {urna.patrimonio} entregue em {nome_local}.",
        "url": "/",
    })

    for inscricao in PushSubscription.objects.iterator():
        try:
            webpush(
                subscription_info=inscricao.subscription,
                data=payload,
                vapid_private_key=config["private_key"],
                vapid_claims={"sub": config["subject"]},
                timeout=8,
            )
        except WebPushException as exc:
            response = getattr(exc, "response", None)
            status = response.status_code if response is not None else None
            if status in (404, 410):
                inscricao.delete()
                log.info("Inscrição push expirada removida (status %s).", status)
            else:
                log.warning("Falha ao enviar push para usuário %s (status %s).",
                            inscricao.user_id, status)
        except Exception as exc:  # noqa: BLE001
            # Timeout, rede fora do ar, DNS... não são WebPushException: sem este bloqueio, UM dispositivo
            # com problema interrompia o laço e os demais ficavam sem aviso.
            log.warning("Falha de rede ao enviar push para usuário %s (%s).", inscricao.user_id, type(exc).__name__)


def agendar_push_entrega(entrega_id):
    """
    Envia em segundo plano. O serviço de push pode demorar até 8 s POR dispositivo, e quem espera é o celular
    do motorista que acabou de confirmar a urna: a resposta a ele não pode depender disso.
    """
    def tarefa():
        try:
            enviar_push_entrega(entrega_id)
        except Exception:  # noqa: BLE001
            log.exception("Erro inesperado no envio de push da entrega %s", entrega_id)
        finally:
            connection.close()  # a thread abriu a própria conexão com o banco

    threading.Thread(target=tarefa, name="push-entrega", daemon=True).start()


def _enviar_para_todos(payload):
    """Envia o mesmo payload JSON para todas as inscrições push do cartório."""
    config = configuracao_push()
    if not all(config.values()):
        log.warning("Web Push não enviado: configure as três variáveis WEBPUSH_VAPID_*.")
        return

    data = json.dumps(payload) if isinstance(payload, dict) else payload
    for inscricao in PushSubscription.objects.iterator():
        try:
            webpush(
                subscription_info=inscricao.subscription,
                data=data,
                vapid_private_key=config["private_key"],
                vapid_claims={"sub": config["subject"]},
                timeout=8,
            )
        except WebPushException as exc:
            response = getattr(exc, "response", None)
            status = response.status_code if response is not None else None
            if status in (404, 410):
                inscricao.delete()
                log.info("Inscrição push expirada removida (status %s).", status)
            else:
                log.warning("Falha ao enviar push para usuário %s (status %s).",
                            inscricao.user_id, status)
        except Exception as exc:  # noqa: BLE001
            log.warning("Falha de rede ao enviar push para usuário %s (%s).",
                        inscricao.user_id, type(exc).__name__)


def enviar_push_chegada(rota_numero, nome_local, municipio=""):
    """Notifica o cartório de que o motorista confirmou a chegada a um local de entrega."""
    corpo = f"Rota {rota_numero}: motorista chegou em {nome_local}"
    if municipio:
        corpo += f" ({municipio})"
    _enviar_para_todos({
        "title": "Motorista chegou ao local",
        "body": corpo + ".",
        "url": "/",
    })


def agendar_push_chegada(rota_numero, nome_local, municipio=""):
    """Mesmo motivo do push de entrega: não atrasa a resposta do celular do motorista."""
    def tarefa():
        try:
            enviar_push_chegada(rota_numero, nome_local, municipio)
        except Exception:  # noqa: BLE001
            log.exception("Erro inesperado no envio de push de chegada (rota %s)", rota_numero)
        finally:
            connection.close()

    threading.Thread(target=tarefa, name="push-chegada", daemon=True).start()
