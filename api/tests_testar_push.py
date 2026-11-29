import os
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase
from pywebpush import WebPushException

from .models import PushSubscription

ENV = {"WEBPUSH_VAPID_PUBLIC_KEY": "pub", "WEBPUSH_VAPID_PRIVATE_KEY": "priv", "WEBPUSH_VAPID_SUBJECT": "mailto:a@b.com"}


class TestarPushTests(TestCase):
    def rodar(self):
        saida = StringIO()
        call_command("testar_push", stdout=saida)
        return saida.getvalue()

    def inscrever(self):
        u = User.objects.create_user("celia", password="x")
        ep = "https://fcm.googleapis.com/fcm/send/abc"
        PushSubscription.objects.create(user=u, endpoint=ep, subscription={"endpoint": ep, "keys": {"p256dh": "a", "auth": "b"}})

    def test_sem_variaveis_explica_quais_faltam(self):
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(CommandError) as e:
            self.rodar()
        self.assertIn("WEBPUSH_VAPID_PUBLIC_KEY", str(e.exception))

    def test_sem_inscricao_orienta(self):
        with mock.patch.dict(os.environ, ENV):
            self.assertIn("Nenhuma inscrição", self.rodar())

    def test_envio_aceito(self):
        self.inscrever()
        with mock.patch.dict(os.environ, ENV), mock.patch(
                "api.management.commands.testar_push.webpush", return_value=mock.Mock(status_code=201)):
            texto = self.rodar()
        self.assertIn("ENVIADO", texto)
        self.assertIn("celia (fcm.googleapis.com)", texto)
        self.assertIn("HTTP 201", texto)

    def test_inscricao_expirada_tem_dica(self):
        self.inscrever()
        erro = WebPushException("gone", response=mock.Mock(status_code=410))
        with mock.patch.dict(os.environ, ENV), mock.patch("api.management.commands.testar_push.webpush", side_effect=erro):
            texto = self.rodar()
        self.assertIn("FALHOU", texto)
        self.assertIn("expirada", texto)

    def test_falha_de_rede_e_explicada(self):
        self.inscrever()
        with mock.patch.dict(os.environ, ENV), mock.patch(
                "api.management.commands.testar_push.webpush", side_effect=ConnectionError("x")):
            self.assertIn("rede", self.rodar())
