"""Confirmação de chegada pelo motorista em rotas com mais de um local de votação.

Fluxo: o motorista confirma a chegada no 1º local, a tela passa a mostrar o 2º, ele confirma também.
"""
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from . import manutencao, rastreio
from .models import AvisoChegada, Entrega, LocalVotacao, Municipio, Rota, Secao, Urna
from .tests_rastreio import montar_cenario

TELEFONE = "(49) 99912-3456"


class ChegadaDoisLocaisTests(TestCase):
    """Rota 1 com a Escola A (perto do motorista) e a Escola B (a uns 19 km dela)."""

    def setUp(self):
        cache.clear()
        self.cliente = APIClient()
        self.rota, self.a, _ = montar_cenario(tel="")          # Escola A em (-27.10, -51.40)
        self.token = self.rota.garantir_token()
        mun = Municipio.objects.get(nome="Treze Tílias")
        self.b = LocalVotacao.objects.create(
            municipio=mun, nome="Escola B", data_entrega=timezone.localdate(),
            latitude=-27.10, longitude=-51.20)
        secao = Secao.objects.create(rota=self.rota, local=self.b, zona=47, numero=20)
        Entrega.objects.create(urna=Urna.objects.create(patrimonio="U2", secao=secao))
        push = mock.patch("api.views_rastreio.agendar_push_chegada")
        self.push = push.start()
        self.addCleanup(push.stop)

    # --- ajudantes -------------------------------------------------------------------------------
    def posicao(self, lat=-27.10, lng=-51.39):
        r = self.cliente.post(f"/api/rastreio/{self.token}/posicao/", {"latitude": lat, "longitude": lng}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def chegada(self, local=None, token=None):
        corpo = {} if local is None else {"local_id": local.id}
        return self.cliente.post(f"/api/rastreio/{token or self.token}/chegada/", corpo, format="json")

    def chegadas_gravadas(self):
        return AvisoChegada.objects.filter(telefone=rastreio.TELEFONE_PUSH_CARTORIO).count()

    # --- o fluxo pedido --------------------------------------------------------------------------
    def test_confirmar_o_primeiro_local_faz_aparecer_o_segundo(self):
        antes = self.posicao()
        self.assertEqual(antes["proximo"]["local"], "Escola A")
        self.assertEqual((antes["restantes"], antes["confirmados"]), (2, 0))

        r = self.chegada(self.a)
        self.assertEqual(r.status_code, 200, r.content)
        corpo = r.json()
        self.assertEqual(corpo["resultado"], "confirmada")
        # a própria resposta já traz o próximo local: a tela avança sem esperar o GPS
        self.assertEqual(corpo["proximo"]["local"], "Escola B")
        self.assertEqual((corpo["restantes"], corpo["confirmados"]), (1, 1))

        # e a próxima posição do GPS continua mostrando a Escola B (não volta para a A)
        depois = self.posicao()
        self.assertEqual(depois["proximo"]["local"], "Escola B")
        self.assertEqual([p["local"] for p in depois["pendentes"]], ["Escola B"])

    def test_confirmar_o_segundo_local_encerra_a_rota(self):
        self.posicao()
        self.chegada(self.a)
        corpo = self.chegada(self.b).json()
        self.assertEqual(corpo["resultado"], "confirmada")
        self.assertIsNone(corpo["proximo"])
        self.assertEqual((corpo["restantes"], corpo["confirmados"]), (0, 2))
        self.assertEqual(self.posicao()["proximo"], None)

    def test_sem_local_id_confirma_o_mais_proximo_que_ainda_nao_foi_confirmado(self):
        self.posicao()
        self.assertEqual(self.chegada().json()["local"]["nome"], "Escola A")
        self.assertEqual(self.chegada().json()["local"]["nome"], "Escola B")
        r = self.chegada()
        self.assertEqual(r.status_code, 400)
        self.assertIn("Não há local pendente", r.json()["detail"] if "detail" in r.json() else str(r.json()))

    # --- confirmar duas vezes --------------------------------------------------------------------
    def test_confirmar_de_novo_nao_duplica_nem_manda_outro_push(self):
        self.posicao()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.chegada(self.a).json()["resultado"], "confirmada")
        self.push.assert_called_once_with(1, "Escola A", "Treze Tílias")

        with self.captureOnCommitCallbacks(execute=True):
            repetida = self.chegada(self.a).json()
        self.assertEqual(repetida["resultado"], "ja_confirmada")
        self.assertEqual(repetida["proximo"]["local"], "Escola B")   # a tela também avança neste caso
        self.assertEqual(self.chegadas_gravadas(), 1)
        self.push.assert_called_once()

    # --- a confirmação só vale no dia ------------------------------------------------------------
    def test_confirmacao_de_ontem_nao_esconde_o_local_hoje(self):
        self.posicao()
        self.chegada(self.a)
        AvisoChegada.objects.update(enviado_em=timezone.now() - timedelta(days=1))   # ensaio de ontem

        hoje = self.posicao()
        self.assertEqual(hoje["proximo"]["local"], "Escola A")
        self.assertEqual((hoje["restantes"], hoje["confirmados"]), (2, 0))

        # e dá para confirmar de novo hoje (não responde "já confirmada" por causa do registro antigo)
        self.assertEqual(self.chegada(self.a).json()["resultado"], "confirmada")
        self.assertEqual(self.chegadas_gravadas(), 1)

    def test_desfazer_confirmacoes_e_apagar_urnas_limpam_as_chegadas(self):
        for apagar in (manutencao._desfazer_confirmacoes, manutencao._apagar_urnas):
            AvisoChegada.objects.all().delete()
            self.posicao()
            self.chegada(self.a)
            self.assertEqual(self.chegadas_gravadas(), 1)
            apagar()
            self.assertEqual(self.chegadas_gravadas(), 0, apagar.__name__)

    # --- validações ------------------------------------------------------------------------------
    def test_local_de_outra_rota_e_link_invalido_sao_recusados(self):
        outra = Rota.objects.create(numero=2)
        mun = Municipio.objects.get(nome="Treze Tílias")
        c = LocalVotacao.objects.create(municipio=mun, nome="Escola C", latitude=-27.0, longitude=-51.0)
        Secao.objects.create(rota=outra, local=c, zona=47, numero=30)
        self.assertEqual(self.chegada(c).status_code, 400)
        self.assertEqual(self.chegada(token="x" * 30).status_code, 404)
        r = self.cliente.post(f"/api/rastreio/{self.token}/chegada/", {"local_id": "abc"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.chegadas_gravadas(), 0)

    def test_sem_gps_confirmar_por_local_funciona_mas_nao_devolve_proximo(self):
        corpo = self.chegada(self.a).json()          # nenhuma posição enviada ainda
        self.assertEqual(corpo["resultado"], "confirmada")
        self.assertNotIn("proximo", corpo)

    # --- efeitos colaterais ----------------------------------------------------------------------
    def test_nao_manda_sms_de_a_caminho_para_local_onde_o_motorista_ja_chegou(self):
        self.a.presidente, self.a.presidente_telefone = "Maria", TELEFONE
        self.a.save()
        self.chegada(self.a)
        self.posicao()                                # bem perto da Escola A, no dia da entrega
        self.assertFalse(AvisoChegada.objects.filter(local=self.a).exclude(
            telefone=rastreio.TELEFONE_PUSH_CARTORIO).exists())

    def test_painel_do_cartorio_tambem_passa_para_o_proximo_local(self):
        self.posicao()
        self.chegada(self.a)
        user = User.objects.create_user("cartorio", password="x")
        self.cliente.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=user).key)
        item = next(i for i in self.cliente.get("/api/rastreio/").json() if i["rota"] == 1)
        self.assertEqual(item["proximo"]["local"], "Escola B")
        por_nome = {p["local"]: p["chegada_confirmada"] for p in item["pendentes"]}
        self.assertEqual(por_nome, {"Escola A": True, "Escola B": False})

    # --- tela Rotas: horários reais e "rota finalizada" ------------------------------------------
    def entrar(self):
        user = User.objects.create_user("operador", password="x")
        self.cliente.credentials(HTTP_AUTHORIZATION="Token " + Token.objects.create(user=user).key)

    def secoes_da_rota(self):
        return {s["local"]: s for s in self.cliente.get("/api/secoes/").json() if s["rota"] == 1}

    def test_rota_so_fica_finalizada_depois_de_atender_todos_os_locais(self):
        self.entrar()
        antes = self.secoes_da_rota()
        self.assertFalse(any(s["rota_finalizada"] for s in antes.values()))
        self.assertIsNone(antes["Escola A"]["chegada_em"])

        self.chegada(self.a)
        meio = self.secoes_da_rota()
        self.assertIsNotNone(meio["Escola A"]["chegada_em"])
        self.assertTrue(meio["Escola A"]["chegada_hoje"])
        self.assertIsNone(meio["Escola B"]["chegada_em"])
        self.assertFalse(meio["Escola A"]["rota_finalizada"])

        self.chegada(self.b)
        fim = self.secoes_da_rota()
        self.assertTrue(all(s["rota_finalizada"] for s in fim.values()))
        self.assertFalse(rastreio.rota_finalizada(Rota.objects.create(numero=2)))   # rota sem urna não "finaliza"

    def test_horario_do_recebimento_da_urna_e_urna_recebida_conta_como_atendida(self):
        self.entrar()
        recebida = timezone.now()
        Entrega.objects.filter(urna__secao__local=self.a).update(
            status=Entrega.ENTREGUE, confirmado_em=recebida, recebido_por="Maria")
        s = self.secoes_da_rota()
        self.assertEqual(s["Escola A"]["recebido_por"], "Maria")
        self.assertIsNotNone(s["Escola A"]["recebido_em"])
        self.assertIsNone(s["Escola B"]["recebido_em"])
        self.assertEqual(s["Escola B"]["recebido_por"], "")
        # A foi recebida pelo presidente (sem o motorista tocar em nada); falta só a B
        self.assertFalse(s["Escola B"]["rota_finalizada"])
        self.chegada(self.b)
        self.assertTrue(all(x["rota_finalizada"] for x in self.secoes_da_rota().values()))

    def test_chegada_de_outro_dia_aparece_no_horario_mas_nao_finaliza_a_rota_hoje(self):
        self.entrar()
        self.chegada(self.a)
        self.chegada(self.b)
        AvisoChegada.objects.update(enviado_em=timezone.now() - timedelta(days=1))
        s = self.secoes_da_rota()
        self.assertIsNotNone(s["Escola A"]["chegada_em"])           # o histórico continua visível
        self.assertFalse(s["Escola A"]["chegada_hoje"])
        self.assertFalse(s["Escola A"]["rota_finalizada"])

    def test_painel_gps_marca_a_rota_finalizada(self):
        self.entrar()
        self.posicao()
        achar = lambda: next(i for i in self.cliente.get("/api/rastreio/").json() if i["rota"] == 1)
        self.assertFalse(achar()["finalizada"])
        self.chegada(self.a)
        self.assertFalse(achar()["finalizada"])
        self.chegada(self.b)
        item = achar()
        self.assertTrue(item["finalizada"])
        self.assertIsNone(item["proximo"])
