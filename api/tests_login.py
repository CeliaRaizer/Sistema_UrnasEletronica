from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient


class LoginLimiteTests(TestCase):
    def setUp(self):
        cache.clear()          # o contador de tentativas fica em cache: começa cada teste do zero
        self.c = APIClient()
        User.objects.create_user("maria", password="Senha-Certa-123")
        User.objects.create_user("joao", password="Outra-Senha-456")

    def entrar(self, usuario, senha):
        return self.c.post("/api/login/", {"username": usuario, "password": senha}, format="json")

    def test_login_normal_funciona(self):
        r = self.entrar("maria", "Senha-Certa-123")
        self.assertEqual(r.status_code, 200)
        self.assertIn("token", r.json())

    def test_senha_errada_continua_401(self):
        self.assertEqual(self.entrar("maria", "errada").status_code, 401)

    def test_depois_de_10_tentativas_o_usuario_e_bloqueado_ate_com_a_senha_certa(self):
        for _ in range(10):
            self.assertEqual(self.entrar("maria", "errada").status_code, 401)
        r = self.entrar("maria", "Senha-Certa-123")
        self.assertEqual(r.status_code, 429)
        self.assertIn("Muitas tentativas", r.json()["detail"])      # em português: a tela de login mostra este texto
        self.assertIn("Retry-After", r)

    def test_o_bloqueio_de_um_usuario_nao_afeta_outro(self):
        for _ in range(11):
            self.entrar("maria", "errada")
        self.assertEqual(self.entrar("joao", "Outra-Senha-456").status_code, 200)

    def test_maiusculas_e_espacos_nao_burlam_o_limite(self):
        for variante in ["maria", "MARIA", " Maria ", "mArIa", "maria", "MARIA", " maria", "Maria", "maria ", "MaRiA"]:
            self.entrar(variante, "errada")
        self.assertEqual(self.entrar("maria", "Senha-Certa-123").status_code, 429)

    def test_testar_muitos_usuarios_de_um_endereco_tambem_e_barrado(self):
        codigos = [self.entrar(f"usuario{i}", "x").status_code for i in range(32)]
        self.assertEqual(codigos[:30], [401] * 30)
        self.assertEqual(codigos[30], 429)

    def test_corpo_que_nao_e_objeto_nao_derruba_o_servidor(self):
        r = self.c.post("/api/login/", ["a", "b"], format="json")
        self.assertEqual(r.status_code, 400)           # antes: erro 500

    def test_sem_usuario_continua_400(self):
        self.assertEqual(self.c.post("/api/login/", {"password": "x"}, format="json").status_code, 400)

    def test_as_telas_de_campo_nao_foram_afetadas(self):
        # o limite do login não pode atrapalhar quem confirma urna (sem login)
        for _ in range(12):
            self.entrar("maria", "errada")
        self.assertEqual(self.c.get("/api/locais/").status_code, 200)
