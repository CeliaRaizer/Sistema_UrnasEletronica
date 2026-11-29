import json
import os
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import Entrega, LocalVotacao, Municipio, PushSubscription, Secao, Urna


class PushSubscriptionApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("cartorio", password="x")
        self.client = APIClient()

    def autenticar(self):
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")

    def test_configuracao_expoe_somente_a_chave_publica(self):
        with mock.patch.dict(os.environ, {
            "WEBPUSH_VAPID_PUBLIC_KEY": "public",
            "WEBPUSH_VAPID_PRIVATE_KEY": "private",
            "WEBPUSH_VAPID_SUBJECT": "mailto:admin@example.com",
        }):
            resposta = self.client.get("/api/push/config/")
        self.assertEqual(resposta.status_code, 401)
        self.autenticar()
        with mock.patch.dict(os.environ, {
            "WEBPUSH_VAPID_PUBLIC_KEY": "public",
            "WEBPUSH_VAPID_PRIVATE_KEY": "private",
            "WEBPUSH_VAPID_SUBJECT": "mailto:admin@example.com",
        }):
            resposta = self.client.get("/api/push/config/")
        self.assertEqual(resposta.json(), {"enabled": True, "public_key": "public"})
        self.assertNotIn("private", resposta.content.decode())

    def test_inscricao_requer_autenticacao_e_endpoint_de_push_conhecido(self):
        corpo = {
            "endpoint": "https://fcm.googleapis.com/fcm/send/token",
            "keys": {"p256dh": "public", "auth": "secret"},
        }
        self.assertEqual(self.client.post("/api/push/subscriptions/", corpo, format="json").status_code, 401)
        self.autenticar()
        resposta = self.client.post("/api/push/subscriptions/", corpo, format="json")
        self.assertEqual(resposta.status_code, 201)
        self.assertEqual(PushSubscription.objects.get().user, self.user)

        corpo["endpoint"] = "https://127.0.0.1/admin/"
        self.assertEqual(self.client.post("/api/push/subscriptions/", corpo, format="json").status_code, 400)

    def test_usuario_remove_somente_sua_inscricao(self):
        inscricao = PushSubscription.objects.create(
            user=self.user, endpoint="https://fcm.googleapis.com/fcm/send/token",
            subscription={"endpoint": "https://fcm.googleapis.com/fcm/send/token"},
        )
        outro_usuario = User.objects.create_user("outro", password="x")
        PushSubscription.objects.create(
            user=outro_usuario, endpoint="https://fcm.googleapis.com/fcm/send/outro",
            subscription={"endpoint": "https://fcm.googleapis.com/fcm/send/outro"},
        )
        self.autenticar()
        resposta = self.client.delete(
            "/api/push/subscriptions/",
            {"endpoint": inscricao.endpoint},
            format="json",
        )
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(list(PushSubscription.objects.values_list("user_id", flat=True)), [outro_usuario.pk])


class EntregaPushTests(TestCase):
    def setUp(self):
        municipio, _ = Municipio.objects.get_or_create(nome="Treze Tílias")
        local = LocalVotacao.objects.create(municipio=municipio, nome="Escola A")
        secao = Secao.objects.create(local=local, zona=47, numero=10)
        self.urna = Urna.objects.create(patrimonio="U1", secao=secao)
        self.entrega = Entrega.objects.create(urna=self.urna)
        self.client = APIClient()

    def confirmar(self, local_id=None):
        dados = {"patrimonio": self.urna.patrimonio, "nome": "Motorista"}
        if local_id is not None:
            dados["local_id"] = local_id
        return self.client.post("/api/confirmar/", dados, format="json")

    def test_push_agendado_apenas_na_primeira_confirmacao_valida(self):
        with mock.patch("api.views_urnas.agendar_push_entrega") as enviar:
            with self.captureOnCommitCallbacks(execute=True):
                primeira = self.confirmar()
            with self.captureOnCommitCallbacks(execute=True):
                repetida = self.confirmar()

        self.assertEqual((primeira.json()["resultado"], repetida.json()["resultado"]),
                         ("confirmada", "ja_confirmada"))
        enviar.assert_called_once_with(self.entrega.pk)

    def test_entrega_divergente_nao_envia_push(self):
        municipio = self.urna.secao.local.municipio
        outro_local = LocalVotacao.objects.create(municipio=municipio, nome="Escola B")
        with mock.patch("api.views_urnas.agendar_push_entrega") as enviar:
            with self.captureOnCommitCallbacks(execute=True):
                resposta = self.confirmar(local_id=outro_local.pk)
        self.assertEqual(resposta.json()["resultado"], "divergente")
        enviar.assert_not_called()

    def test_envia_payload_da_entrega_aos_dispositivos_inscritos(self):
        user = User.objects.create_user("cartorio", password="x")
        PushSubscription.objects.create(
            user=user,
            endpoint="https://fcm.googleapis.com/fcm/send/token",
            subscription={
                "endpoint": "https://fcm.googleapis.com/fcm/send/token",
                "keys": {"p256dh": "public", "auth": "secret"},
            },
        )
        self.entrega.status = Entrega.ENTREGUE
        self.entrega.save()

        from .push import enviar_push_entrega

        with mock.patch.dict(os.environ, {
            "WEBPUSH_VAPID_PUBLIC_KEY": "public",
            "WEBPUSH_VAPID_PRIVATE_KEY": "private",
            "WEBPUSH_VAPID_SUBJECT": "mailto:admin@example.com",
        }), mock.patch("api.push.webpush") as enviar:
            enviar_push_entrega(self.entrega.pk)

        payload = json.loads(enviar.call_args.kwargs["data"])
        self.assertEqual(payload["title"], "Urna entregue")
        self.assertEqual(payload["body"], "Urna U1 entregue em Escola A.")
