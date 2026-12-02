import hashlib
import math

from django.contrib.auth import authenticate
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import Throttled
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, SimpleRateThrottle
from rest_framework.views import APIView


class LoginPorUsuarioThrottle(SimpleRateThrottle):
    """
    Limita as tentativas por NOME DE USUÁRIO, e não por endereço IP: atrás de um proxy ou túnel (Tailscale,
    Cloudflare, nginx) o IP que o Django enxerga é o do proxy, ou pode ser forjado por quem ataca.
    """
    scope = "login_usuario"

    def get_cache_key(self, request, view):
        dados = request.data if hasattr(request.data, "get") else {}
        usuario = str(dados.get("username", "")).strip().lower()[:150]
        if not usuario:
            return None
        ident = hashlib.sha256(usuario.encode("utf-8")).hexdigest()[:32]
        return self.cache_format % {"scope": self.scope, "ident": ident}


class LoginPorUsuarioDiaThrottle(LoginPorUsuarioThrottle):
    scope = "login_usuario_dia"          # teto diário: segura quem tenta devagar para fugir do limite por minuto


class LoginPorIpThrottle(AnonRateThrottle):
    scope = "login_ip"                   # complementa: barra quem testa muitos usuários de um mesmo endereço


class LoginAPIView(APIView):
    """
    POST /api/login/
    Recebe { "username": "...", "password": "..." }
    Retorna um token de autenticacao se as credenciais forem validas.
    """
    permission_classes = [AllowAny]
    throttle_classes = [LoginPorUsuarioThrottle, LoginPorUsuarioDiaThrottle, LoginPorIpThrottle]

    def throttled(self, request, wait):
        segundos = max(1, math.ceil(wait or 1))
        raise Throttled(wait=wait, detail=f"Muitas tentativas de entrada. Tente novamente em {segundos} segundos.")

    def post(self, request):
        dados = request.data if hasattr(request.data, "get") else {}   # corpo que não é um objeto JSON não derruba a API
        username = dados.get("username")
        password = dados.get("password")

        if not username or not password:
            return Response(
                {"detail": "Informe usuario e senha."},
                status=400,
            )

        user = authenticate(username=username, password=password)

        if user is None:
            return Response(
                {"detail": "Usuario ou senha invalidos."},
                status=401,
            )

        token, _ = Token.objects.get_or_create(user=user)
        return Response({
            "token": token.key,
            "username": user.username,
        })


class LogoutAPIView(APIView):
    """POST /api/logout/ -- invalida o token atual do usuario."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        request.user.auth_token.delete()
        return Response({"detail": "Sessao encerrada."})


class MeAPIView(APIView):
    """
    GET /api/me/
    Endpoint protegido de exemplo -- so responde se o token
    enviado no header Authorization for valido.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({
            "username": request.user.username,
            "email": request.user.email,
        })
