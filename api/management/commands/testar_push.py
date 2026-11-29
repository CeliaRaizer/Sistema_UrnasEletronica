"""Envia uma notificação de teste a todos os dispositivos inscritos e mostra o resultado de cada um.

Uso (na mesma janela em que as variáveis WEBPUSH_VAPID_* foram definidas):
    python manage.py testar_push

Serve para separar "o servidor não enviou" de "o envio funcionou, mas o sistema não mostrou o aviso".
"""
import json
from urllib.parse import urlparse

from django.core.management.base import BaseCommand, CommandError
from pywebpush import WebPushException, webpush

from api.models import PushSubscription
from api.push import configuracao_push

DICAS = {
    404: "inscrição expirada. No painel, clique em 'Desativar notificações' e depois em 'Ativar' de novo.",
    410: "inscrição expirada. No painel, clique em 'Desativar notificações' e depois em 'Ativar' de novo.",
    400: "o serviço de push recusou o pedido (chave ou dados inválidos).",
    401: "chaves VAPID diferentes das usadas na inscrição. Desative e ative as notificações de novo.",
    403: "chaves VAPID diferentes das usadas na inscrição. Desative e ative as notificações de novo.",
}


class Command(BaseCommand):
    help = "Envia uma notificação de teste a todos os dispositivos inscritos."

    def handle(self, *args, **opcoes):
        config = configuracao_push()
        nomes = {"public_key": "WEBPUSH_VAPID_PUBLIC_KEY", "private_key": "WEBPUSH_VAPID_PRIVATE_KEY",
                 "subject": "WEBPUSH_VAPID_SUBJECT"}
        faltando = [nomes[k] for k, v in config.items() if not v]
        if faltando:
            raise CommandError("Variáveis não definidas nesta janela: " + ", ".join(faltando))

        inscricoes = list(PushSubscription.objects.select_related("user"))
        self.stdout.write(f"{len(inscricoes)} dispositivo(s) inscrito(s).")
        if not inscricoes:
            self.stdout.write(self.style.WARNING(
                "Nenhuma inscrição. No painel, clique em 'Ativar notificações' (e confirme que o botão passou a "
                "'Desativar notificações'). Se já ativou, o pedido pode ter falhado: veja o terminal do servidor."))
            return

        corpo = json.dumps({"title": "Teste de notificação", "body": "Se você está vendo isto, o push funciona.", "url": "/"})
        for i in inscricoes:
            servico = urlparse(i.endpoint).hostname
            quem = f"{i.user.username} ({servico})"
            try:
                resposta = webpush(subscription_info=i.subscription, data=corpo, vapid_private_key=config["private_key"],
                                   vapid_claims={"sub": config["subject"]}, timeout=10)
                self.stdout.write(self.style.SUCCESS(
                    f"ENVIADO  {quem}: o serviço de push aceitou (HTTP {getattr(resposta, 'status_code', '?')}). "
                    "O aviso deve aparecer agora; se não aparecer, o bloqueio está no navegador ou no Windows."))
            except WebPushException as exc:
                status = getattr(getattr(exc, "response", None), "status_code", None)
                self.stdout.write(self.style.ERROR(f"FALHOU   {quem}: HTTP {status}. {DICAS.get(status, 'veja o código de erro.')}"))
            except Exception as exc:  # noqa: BLE001
                self.stdout.write(self.style.ERROR(f"FALHOU   {quem}: {type(exc).__name__} (rede ou internet fora do ar?)"))
