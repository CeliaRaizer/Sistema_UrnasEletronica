from datetime import timedelta
from unittest import mock

from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from sistema_urnas.asgi import application

from . import geo
from .models import AvisoChegada, Entrega, LocalVotacao, Municipio, PosicaoRota, Rota, Secao, Urna
from .notificacoes import normalizar_telefones, somente_celulares

FLORIANOPOLIS, SAO_PAULO = (-27.5954, -48.5480), (-23.5505, -46.6333)


def montar_cenario(tel="(49) 99912-3456", hoje=True, lat=-27.10, lng=-51.40):
    """Rota 1 com um local, uma seção e uma urna em trânsito."""
    mun, _ = Municipio.objects.get_or_create(nome="Treze Tílias")
    local = LocalVotacao.objects.create(
        municipio=mun, nome="Escola A", presidente="Maria", presidente_telefone=tel,
        data_entrega=timezone.localdate() if hoje else timezone.localdate() + timedelta(days=3),
        latitude=lat, longitude=lng)
    rota = Rota.objects.create(numero=1)
    secao = Secao.objects.create(rota=rota, local=local, zona=47, numero=10)
    urna = Urna.objects.create(patrimonio="U1", secao=secao)
    Entrega.objects.create(urna=urna)
    return rota, local, urna


class GeoTests(TestCase):
    def test_distancia_conhecida(self):
        self.assertTrue(480 < geo.distancia_km(FLORIANOPOLIS, SAO_PAULO) < 500)  # ≈ 487 km em linha reta

    def test_ordem_vizinho_mais_proximo(self):
        origem = (0.0, 0.0)
        pontos = [("longe", (0.0, 3.0)), ("perto", (0.0, 1.0)), ("meio", (0.0, 2.0))]
        self.assertEqual(geo.ordenar_por_proximidade(origem, pontos), ["perto", "meio", "longe"])

    def test_coordenadas_invalidas(self):
        for lat, lng in ((91, 0), (0, 181), ("x", 1), (None, None)):
            self.assertFalse(geo.coordenadas_validas(lat, lng))

    def test_eta_minimo_um_minuto(self):
        self.assertEqual(geo.eta_minutos(0.0), 1)

    def test_osrm_desligado_por_padrao(self):
        self.assertIsNone(geo.rota_viaria((0, 0), (1, 1)))


class TelefoneTests(TestCase):
    def test_extrai_e_filtra(self):
        nums = normalizar_telefones("(49) 99912-3456 / 3535-1000 e +55 49 98888-7777")
        self.assertEqual(nums, ["+5549999123456", "+5549988887777"])  # o fixo sem DDD é descartado

    def test_fixo_com_ddd_nao_e_celular(self):
        self.assertEqual(somente_celulares(normalizar_telefones("(49) 3535-1000")), [])


class RastreioApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.cliente = APIClient()
        self.user = User.objects.create_user("cartorio", password="x")
        self.rota, self.local, self.urna = montar_cenario()
        self.token = self.rota.garantir_token()

    def logar(self):
        self.cliente.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=self.user).key)

    def posicao(self, lat=-27.10, lng=-51.39, token=None):
        return self.cliente.post(f"/api/rastreio/{token or self.token}/posicao/",
                                 {"latitude": lat, "longitude": lng}, format="json")

    def test_link_exige_login(self):
        self.assertEqual(self.cliente.post("/api/rotas/1/rastreio/").status_code, 401)
        self.logar()
        r = self.cliente.post("/api/rotas/1/rastreio/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["token"], self.token)

    def test_renovar_invalida_link_antigo(self):
        self.logar()
        novo = self.cliente.post("/api/rotas/1/rastreio/", {"renovar": True}, format="json").json()["token"]
        self.assertNotEqual(novo, self.token)
        self.cliente.credentials()
        self.assertEqual(self.posicao().status_code, 404)

    def test_token_invalido_e_posicao_invalida(self):
        self.assertEqual(self.posicao(token="x" * 30).status_code, 404)
        self.assertEqual(self.posicao(token="curto").status_code, 404)
        self.assertEqual(self.posicao(lat=500).status_code, 400)

    def test_posicao_guarda_so_a_ultima(self):
        self.posicao(-27.0, -51.0)
        self.posicao(-27.2, -51.2)
        self.assertEqual(PosicaoRota.objects.count(), 1)
        self.assertAlmostEqual(PosicaoRota.objects.get().latitude, -27.2)

    def test_resposta_publica_nao_vaza_dados_pessoais(self):
        corpo = self.posicao().content.decode()
        for proibido in ("Maria", "99912", "presidente"):
            self.assertNotIn(proibido, corpo)

    def test_km_por_estrada_e_maior_que_linha_reta_e_marcado_como_estimativa(self):
        p = self.posicao(lat=-27.10, lng=-51.30).json()["proximo"]
        self.assertGreater(p["km_estrada"], p["distancia_km"])
        self.assertAlmostEqual(p["km_estrada"], p["distancia_km"] * geo.FATOR_ESTRADA, delta=0.1)
        self.assertEqual(p["fonte"], "estimativa")

    def test_lista_publica_do_motorista_nao_tem_dados_pessoais(self):
        pend = self.posicao().json()["pendentes"]
        self.assertEqual(pend[0]["local"], "Escola A")
        self.assertEqual(set(pend[0]), {"local", "municipio", "latitude", "longitude", "distancia_km", "km_estrada", "eta_min"})

    def test_rota_real_substitui_estimativa_e_fica_em_cache(self):
        via = {"km": 31.1, "min": 45}
        with mock.patch("api.rastreio.geo.rota_viaria", return_value=via) as osrm:
            a = self.posicao(lat=-27.10, lng=-51.30).json()["proximo"]
            b = self.posicao(lat=-27.10, lng=-51.30).json()["proximo"]
        self.assertEqual((a["km_estrada"], a["eta_min"], a["fonte"]), (31.1, 45, "ruas"))
        self.assertEqual(b["fonte"], "ruas")
        self.assertEqual(osrm.call_count, 1)          # a segunda consulta saiu do cache

    def test_falha_do_servidor_de_rotas_cai_na_estimativa_sem_repetir_a_tentativa(self):
        with mock.patch("api.rastreio.geo.rota_viaria", return_value=None) as osrm:
            a = self.posicao(lat=-27.10, lng=-51.30).json()["proximo"]
            self.posicao(lat=-27.10, lng=-51.30)
        self.assertEqual(a["fonte"], "estimativa")
        self.assertEqual(osrm.call_count, 1)          # a falha também fica em cache (não trava cada requisição)

    def test_aviso_enviado_uma_unica_vez(self):
        with mock.patch("api.rastreio.enviar_sms", return_value=("console", True, "ok")) as sms:
            self.assertEqual(self.posicao().json()["avisos_enviados"], 1)
            self.assertEqual(self.posicao().json()["avisos_enviados"], 0)
        self.assertEqual(sms.call_count, 1)
        self.assertEqual(AvisoChegada.objects.count(), 1)

    def test_nao_avisa_longe(self):
        with mock.patch("api.rastreio.enviar_sms") as sms:
            self.posicao(lat=-23.5, lng=-46.6)  # ~600 km
        sms.assert_not_called()

    def test_nao_avisa_se_entrega_nao_e_hoje(self):
        self.local.data_entrega = timezone.localdate() + timedelta(days=2)
        self.local.save()
        with mock.patch("api.rastreio.enviar_sms") as sms:
            self.posicao()
        sms.assert_not_called()

    def test_nao_avisa_telefone_fixo(self):
        self.local.presidente_telefone = "(49) 3535-1000"
        self.local.save()
        with mock.patch("api.rastreio.enviar_sms") as sms:
            self.posicao()
        sms.assert_not_called()

    def test_nao_avisa_local_ja_entregue(self):
        Entrega.objects.filter(urna=self.urna).update(status=Entrega.ENTREGUE)
        with mock.patch("api.rastreio.enviar_sms") as sms:
            self.assertIsNone(self.posicao().json()["proximo"])
        sms.assert_not_called()

    def test_falha_do_sms_nao_derruba_rastreio(self):
        with mock.patch.dict("api.notificacoes.BACKENDS", {"console": mock.Mock(side_effect=RuntimeError("boom"))}):
            r = self.posicao()
        self.assertEqual(r.status_code, 200)
        self.assertFalse(AvisoChegada.objects.get().sucesso)

    def test_avaliar_ordena_e_aponta_sem_coordenadas(self):
        mun = self.local.municipio
        perto = LocalVotacao.objects.create(municipio=mun, nome="Perto", latitude=-27.101, longitude=-51.391)
        sem = LocalVotacao.objects.create(municipio=mun, nome="Sem coord")
        for i, loc in enumerate((perto, sem), start=20):
            u = Urna.objects.create(patrimonio=f"X{i}", secao=Secao.objects.create(rota=self.rota, local=loc, zona=47, numero=i))
            Entrega.objects.create(urna=u)
        self.logar()
        r = self.cliente.get("/api/rotas/1/avaliar/?lat=-27.10&lng=-51.39").json()
        self.assertEqual(r["proximo"]["local"], "Perto")
        self.assertEqual(r["ordem_sugerida"], ["Perto", "Escola A"])
        self.assertEqual(r["sem_coordenadas"], ["Sem coord"])

    def test_coordenada_impossivel_no_banco_e_ignorada_e_sinalizada(self):
        mun = self.local.municipio
        ruim = LocalVotacao.objects.create(municipio=mun, nome="Longitude errada", latitude=-27.12, longitude=-5.1e16)
        u = Urna.objects.create(patrimonio="Z9", secao=Secao.objects.create(rota=self.rota, local=ruim, zona=47, numero=99))
        Entrega.objects.create(urna=u)
        self.logar()
        r = self.cliente.get("/api/rotas/1/avaliar/?lat=-27.10&lng=-51.39").json()
        self.assertEqual([i["local"] for i in r["por_proximidade"]], ["Escola A"])
        self.assertEqual(r["sem_coordenadas"], ["Longitude errada"])

    def test_avaliar_exige_login_e_coordenadas(self):
        self.assertEqual(self.cliente.get("/api/rotas/1/avaliar/?lat=0&lng=0").status_code, 401)
        self.logar()
        self.assertEqual(self.cliente.get("/api/rotas/1/avaliar/").status_code, 400)

    def test_editar_coordenadas_do_local(self):
        self.logar()
        ok = self.cliente.patch(f"/api/locais/{self.local.id}/", {"latitude": "-27.5", "longitude": "-51.5"}, format="json")
        self.assertEqual(ok.json()["latitude"], -27.5)
        ruim = self.cliente.patch(f"/api/locais/{self.local.id}/", {"latitude": "999", "longitude": "1"}, format="json")
        self.assertEqual(ruim.status_code, 400)

    def test_painel_de_rastreio_exige_login(self):
        self.assertEqual(self.cliente.get("/api/rastreio/").status_code, 401)
        self.posicao()
        self.logar()
        item = self.cliente.get("/api/rastreio/").json()[0]
        self.assertTrue(item["rastreando"])
        self.assertEqual(item["proximo"]["local"], "Escola A")
        self.assertEqual(item["pendentes"][0]["latitude"], -27.10)   # o mapa precisa das coordenadas
        self.assertEqual(item["posicao"]["latitude"], -27.1)


class WebSocketTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user("cartorio", password="x")
        self.chave = Token.objects.create(user=self.user).key

    async def _conectar(self):
        com = WebsocketCommunicator(application, "/ws/painel/", headers=[(b"origin", b"http://testserver")])
        ok, _ = await com.connect()
        self.assertTrue(ok)
        return com

    async def test_token_invalido_fecha_conexao(self):
        com = await self._conectar()
        await com.send_json_to({"token": "invalido"})
        msg = await com.receive_output(timeout=2)
        self.assertEqual(msg["type"], "websocket.close")
        self.assertEqual(msg["code"], 4401)

    async def test_sem_autenticar_nao_recebe_eventos(self):
        com = await self._conectar()
        from api.realtime import avisar_painel
        await database_sync_to_async(avisar_painel)("entrega")
        self.assertTrue(await com.receive_nothing(timeout=0.3))
        await com.disconnect()

    async def test_recebe_evento_quando_entrega_muda(self):
        com = await self._conectar()
        await com.send_json_to({"token": self.chave})
        self.assertEqual((await com.receive_json_from(timeout=2))["tipo"], "conectado")

        @database_sync_to_async
        def confirmar():
            _, _, urna = montar_cenario()
            Entrega.objects.filter(urna=urna).update(status="em_transito")
            e = Entrega.objects.get(urna=urna)
            e.status = Entrega.ENTREGUE
            e.save()
        await confirmar()
        self.assertEqual((await com.receive_json_from(timeout=2))["tipo"], "entrega")
        await com.disconnect()


class AdminCoordenadasTests(TestCase):
    def dados(self, lat, lng):
        mun, _ = Municipio.objects.get_or_create(nome="Treze Tílias")
        return {"municipio": mun.id, "nome": "X", "area": "urbano", "bairro": "", "endereco": "",
                "presidente": "", "presidente_telefone": "", "latitude": lat, "longitude": lng}

    def test_admin_recusa_longitude_absurda(self):
        from .admin import LocalForm
        f = LocalForm(data=self.dados(-27.1, -5.129e16))
        self.assertFalse(f.is_valid())
        self.assertIn("Coordenada inválida", str(f.non_field_errors()))

    def test_admin_exige_as_duas_juntas(self):
        from .admin import LocalForm
        self.assertFalse(LocalForm(data=self.dados(-27.1, "")).is_valid())

    def test_admin_aceita_valida_e_vazia(self):
        from .admin import LocalForm
        self.assertTrue(LocalForm(data=self.dados(-27.1, -51.29)).is_valid())
        self.assertTrue(LocalForm(data=self.dados("", "")).is_valid())


class TwilioBackendTests(TestCase):
    ENV = {"SMS_BACKEND": "twilio", "TWILIO_ACCOUNT_SID": "ACtest", "TWILIO_AUTH_TOKEN": "segredo", "TWILIO_FROM": "+15005550006"}

    def test_envio_ok_registra_sid(self):
        import io, json as _json
        from .notificacoes import enviar_sms
        resposta = io.BytesIO(_json.dumps({"sid": "SM123"}).encode())
        resposta.__enter__ = lambda s=resposta: s
        resposta.__exit__ = lambda *a: False
        with mock.patch.dict("os.environ", self.ENV), mock.patch("urllib.request.urlopen", return_value=resposta) as uo:
            canal, ok, detalhe = enviar_sms("+5549999123456", "oi")
        self.assertEqual((canal, ok, detalhe), ("twilio", True, "sid SM123"))
        pedido = uo.call_args[0][0]
        self.assertIn("ACtest/Messages.json", pedido.full_url)
        self.assertNotIn("segredo", pedido.full_url)          # credencial vai no cabeçalho, nunca na URL

    def test_recusa_mostra_o_motivo_do_twilio(self):
        import io, json as _json, urllib.error
        from .notificacoes import enviar_sms
        corpo = _json.dumps({"code": 21608, "message": "The number is unverified. Trial accounts cannot send messages to unverified numbers"})
        erro = urllib.error.HTTPError("u", 400, "Bad Request", {}, io.BytesIO(corpo.encode()))
        with mock.patch.dict("os.environ", self.ENV), mock.patch("urllib.request.urlopen", side_effect=erro):
            canal, ok, detalhe = enviar_sms("+5549999123456", "oi")
        self.assertFalse(ok)
        self.assertIn("HTTP 400: 21608", detalhe)
        self.assertIn("unverified", detalhe)
        self.assertNotIn("segredo", detalhe)

    def test_sem_credenciais_explica(self):
        from .notificacoes import enviar_sms
        with mock.patch.dict("os.environ", {"SMS_BACKEND": "twilio"}, clear=True):
            canal, ok, detalhe = enviar_sms("+5549999123456", "oi")
        self.assertFalse(ok)
        self.assertIn("não configurados", detalhe)


class MensagemSmsTests(TestCase):
    def test_cabe_em_um_sms_e_sem_acentos(self):
        from .rastreio import _mensagem
        local = LocalVotacao(nome="ESCOLA DE EDUCAÇÃO BÁSICA ESTADUAL PROFESSOR JOÃO JORGE DE CAMPOS")
        texto = _mensagem(local, 12)
        self.assertTrue(texto.isascii())
        self.assertLessEqual(len(texto), 160)
        self.assertIn("12 min", texto)
        self.assertIn("EEB Estadual Professor Joao Jorge De Campos", texto)   # prefixo abreviado, nome distintivo preservado

    def test_nome_curto_corta_em_palavra_inteira(self):
        from .rastreio import _nome_curto
        original = "PAVILHÃO DA CAPELA DE BRACATINGA - SAGRADO CORAÇÃO DE JESUS"
        n = _nome_curto(original)
        self.assertTrue(n.endswith("..."))
        self.assertLessEqual(len(n), 48)
        palavras = _nome_curto(original, limite=999).split()
        self.assertEqual(n[:-3].split(), palavras[:len(n[:-3].split())])  # só palavras inteiras, na ordem

    def test_heriberto_hulse_fica_inteiro(self):
        from .rastreio import _nome_curto
        self.assertEqual(_nome_curto("ESCOLA DE EDUCAÇÃO BÁSICA ESTADUAL HERIBERTO HULSE"), "EEB Estadual Heriberto Hulse")


class SimularPosicaoTests(TestCase):
    def setUp(self):
        cache.clear()
        self.rota, self.local, _ = montar_cenario()

    def rodar(self, *args):
        from io import StringIO
        from django.core.management import call_command
        saida = StringIO()
        call_command("simular_posicao", *args, stdout=saida)
        return saida.getvalue()

    def test_envia_aviso_simulado_e_registra(self):
        texto = self.rodar("1", "--local", "escola", "--metros", "1000")
        self.assertIn("AVISO REGISTRADO via 'console'", texto)
        self.assertEqual(AvisoChegada.objects.count(), 1)

    def test_explica_por_que_nao_enviou(self):
        self.local.data_entrega = timezone.localdate() + timedelta(days=3)
        self.local.presidente_telefone = "(49) 3535-1000"
        self.local.save()
        texto = self.rodar("1", "--metros", "1000")
        self.assertIn("a data de entrega", texto)
        self.assertIn("sem celular válido", texto)
        self.assertEqual(AvisoChegada.objects.count(), 0)

    def test_segunda_vez_diz_que_ja_enviou(self):
        self.rodar("1", "--metros", "1000")
        self.assertIn("JÁ foi enviado", self.rodar("1", "--metros", "1000"))


class GeocodificarTests(TestCase):
    def setUp(self):
        mun, _ = Municipio.objects.get_or_create(nome="Treze Tílias")
        self.local = LocalVotacao.objects.create(municipio=mun, nome="Capela X", endereco="Rua A, 1")

    def rodar(self, respostas):
        from io import StringIO
        from django.core.management import call_command
        saida = StringIO()
        with mock.patch("api.management.commands.geocodificar_locais.buscar", side_effect=respostas), \
                mock.patch("api.management.commands.geocodificar_locais.time.sleep"):
            call_command("geocodificar_locais", stdout=saida)
        self.local.refresh_from_db()
        return saida.getvalue()

    def test_grava_quando_acha_o_endereco(self):
        self.rodar([(-27.1, -51.3)])
        self.assertEqual((self.local.latitude, self.local.longitude), (-27.1, -51.3))

    def test_nao_grava_quando_so_acha_o_centro_do_municipio(self):
        texto = self.rodar([None, None, (-27.0998, -51.2477)])   # endereço e nome falham; só o município responde
        self.assertIn("APROXIMADO", texto)
        self.assertIsNone(self.local.latitude)                    # fica vazio para ser preenchido à mão
