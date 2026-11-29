"""Testes do que foi medido na revisão do push: falha de um dispositivo e demora do serviço de push."""
import os
import threading
import time
from unittest import mock

import requests
from django.contrib.auth.models import User
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from .models import Entrega, PushSubscription
from .push import agendar_push_entrega, enviar_push_entrega
from .tests_rastreio import montar_cenario

ENV = {"WEBPUSH_VAPID_PUBLIC_KEY": "pub", "WEBPUSH_VAPID_PRIVATE_KEY": "priv", "WEBPUSH_VAPID_SUBJECT": "mailto:a@b.com"}


def inscrever(usuario, n):
    ep = f"https://fcm.googleapis.com/fcm/send/{n}"
    PushSubscription.objects.create(user=usuario, endpoint=ep, subscription={"endpoint": ep, "keys": {"p256dh": "a", "auth": "b"}})


class FalhaPorDispositivoTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="x")
        _, _, urna = montar_cenario()
        Entrega.objects.filter(urna=urna).update(status=Entrega.ENTREGUE)
        self.entrega = Entrega.objects.get(urna=urna)
        for n in "abc":
            inscrever(self.user, n)

    def test_timeout_de_um_dispositivo_nao_impede_os_outros(self):
        with mock.patch.dict(os.environ, ENV), mock.patch(
                "api.push.webpush", side_effect=[requests.exceptions.ConnectTimeout("lento"), None, None]) as wp:
            enviar_push_entrega(self.entrega.pk)
        self.assertEqual(wp.call_count, 3)          # antes da correção: 1

    def test_erro_inesperado_tambem_nao_impede_os_outros(self):
        with mock.patch.dict(os.environ, ENV), mock.patch(
                "api.push.webpush", side_effect=[ValueError("chave"), None, None]) as wp:
            enviar_push_entrega(self.entrega.pk)
        self.assertEqual(wp.call_count, 3)

    def test_agendar_dispara_thread_em_segundo_plano_sem_enviar_na_hora(self):
        with mock.patch("api.push.threading.Thread") as thread, mock.patch("api.push.enviar_push_entrega") as enviar:
            agendar_push_entrega(7)
        thread.assert_called_once()
        self.assertTrue(thread.call_args.kwargs["daemon"])
        thread.return_value.start.assert_called_once()
        enviar.assert_not_called()                  # só roda quando a thread executar

    def test_erro_na_thread_e_engolido_e_conexao_fechada(self):
        with mock.patch("api.push.threading.Thread") as thread:
            agendar_push_entrega(7)
        alvo = thread.call_args.kwargs["target"]
        with mock.patch("api.push.enviar_push_entrega", side_effect=RuntimeError("boom")), \
                mock.patch("api.push.connection") as conexao:
            alvo()                                   # não pode levantar
        conexao.close.assert_called_once()


class ConfirmacaoNaoEsperaPushTests(TransactionTestCase):
    def test_resposta_ao_motorista_nao_espera_o_servico_de_push(self):
        user = User.objects.create_user("u", password="x")
        _, _, urna = montar_cenario()
        for n in "abc":
            inscrever(user, n)

        def lento(*a, **k):
            time.sleep(1.0)

        with mock.patch.dict(os.environ, ENV), mock.patch("api.push.webpush", side_effect=lento):
            inicio = time.time()
            r = APIClient().post("/api/confirmar/", {"patrimonio": urna.patrimonio, "nome": "Maria"}, format="json")
            duracao = time.time() - inicio
            for t in threading.enumerate():          # espera o envio terminar antes de limpar o banco
                if t.name == "push-entrega":
                    t.join(15)
        self.assertEqual(r.json()["resultado"], "confirmada")
        self.assertLess(duracao, 1.0)                # antes da correção: ~3 s (3 dispositivos x 1 s)
