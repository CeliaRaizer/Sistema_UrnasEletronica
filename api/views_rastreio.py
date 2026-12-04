"""GPS das rotas: link do motorista, recebimento de posição e avaliação do local mais próximo."""
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import geo, rastreio
from .models import AvisoChegada, LocalVotacao, Rota
from .push import agendar_push_chegada
from .rastreio import TELEFONE_PUSH_CARTORIO, inicio_do_dia
from .realtime import avisar_painel
from .views_urnas import PublicoView, erro


class LinkRastreioView(APIView):
    """POST /api/rotas/<n>/rastreio/ { renovar? } -- gera (ou renova) o link que o motorista abre no celular."""
    permission_classes = [IsAuthenticated]

    def post(self, request, numero):
        rota = get_object_or_404(Rota, numero=numero)
        renovar = str(request.data.get("renovar")).lower() in ("true", "1")
        token = rota.garantir_token(renovar=renovar)
        return Response({"rota": rota.numero, "token": token, "caminho": f"/rastreio/{token}"})


class PosicaoView(PublicoView):
    """
    POST /api/rastreio/<token>/posicao/ { latitude, longitude, precisao? }
    Chamado pelo celular do motorista (sem login: o token do link é a credencial).
    Responde com o próximo local e o tempo estimado, para o motorista ver na própria tela.
    """
    def post(self, request, token):
        rota = Rota.objects.filter(token_rastreio=token).first() if len(token) >= 20 else None
        if rota is None:
            return erro("Link de rastreio inválido ou expirado.", 404)
        lat, lng = request.data.get("latitude"), request.data.get("longitude")
        if not geo.coordenadas_validas(lat, lng):
            return erro("Posição inválida.")
        try:
            precisao = float(request.data.get("precisao")) if request.data.get("precisao") is not None else None
        except (TypeError, ValueError):
            precisao = None
        resumo = rastreio.registrar_posicao(rota, float(lat), float(lng), precisao)
        return Response({"rota": rota.numero, **resumo})


class ChegadaView(PublicoView):
    """
    POST /api/rastreio/<token>/chegada/ { local_id? }
    Motorista confirma que chegou ao local de entrega das urnas.
    Envia notificação Web Push aos dispositivos do cartório (service worker).
    local_id é opcional: se omitido, usa o local pendente mais próximo da última posição.
    A confirmação vale só no dia: o local sai da lista do motorista e a resposta já traz o PRÓXIMO local,
    para a tela avançar sem esperar a próxima posição de GPS (rota com 2 ou mais locais de votação).
    """
    def post(self, request, token):
        rota = Rota.objects.filter(token_rastreio=token).select_related("posicao").first() if len(token) >= 20 else None
        if rota is None:
            return erro("Link de rastreio inválido ou expirado.", 404)

        local = None
        local_id = request.data.get("local_id")
        if local_id is not None:
            try:
                local = LocalVotacao.objects.select_related("municipio").get(pk=int(local_id))
            except (TypeError, ValueError, LocalVotacao.DoesNotExist):
                return erro("Local inválido.")
            # garante que o local pertence à rota
            if not local.secoes.filter(rota=rota).exists():
                return erro("Este local não faz parte desta rota.")
        else:
            pos = getattr(rota, "posicao", None)
            if pos is None:
                return erro("Aguarde o GPS registrar a posição antes de confirmar a chegada.")
            proximo = rastreio.proximo_local(rota, pos.latitude, pos.longitude, com_ruas=False,
                                             itens=rastreio.avaliar(rota, pos.latitude, pos.longitude, sem_chegada=True))
            if proximo is None:
                return erro("Não há local pendente nesta rota para confirmar chegada.")
            local = LocalVotacao.objects.select_related("municipio").get(pk=proximo["local_id"])

        mensagem = f"Motorista da rota {rota.numero} confirmou chegada em {local.nome}."
        try:
            with transaction.atomic():
                # confirmação de um dia anterior (ensaio/teste) não vale hoje: renova em vez de dizer "já confirmada"
                AvisoChegada.objects.filter(rota=rota, local=local, telefone=TELEFONE_PUSH_CARTORIO,
                                            enviado_em__lt=inicio_do_dia()).delete()
                aviso = AvisoChegada.objects.create(
                    rota=rota,
                    local=local,
                    telefone=TELEFONE_PUSH_CARTORIO,
                    mensagem=mensagem[:300],
                    canal="webpush",
                    sucesso=True,
                    detalhe="notificação push ao cartório",
                )
        except IntegrityError:
            # já confirmou chegada neste local nesta rota
            return Response({
                "resultado": "ja_confirmada",
                "rota": rota.numero,
                "local": {"id": local.id, "nome": local.nome, "municipio": local.municipio.nome},
                "detail": "Chegada neste local já foi confirmada anteriormente.",
                **self._resumo(rota),
            })

        municipio = local.municipio.nome if local.municipio_id else ""
        transaction.on_commit(
            lambda: agendar_push_chegada(rota.numero, local.nome, municipio),
            robust=True,
        )
        transaction.on_commit(
            lambda: avisar_painel("chegada", rota=rota.numero, local_id=local.id),
            robust=True,
        )

        return Response({
            "resultado": "confirmada",
            "rota": rota.numero,
            "local": {"id": local.id, "nome": local.nome, "municipio": municipio},
            "aviso_id": aviso.id,
            **self._resumo(rota),
        })

    @staticmethod
    def _resumo(rota):
        """Próximo local (sem os já confirmados), calculado da última posição conhecida. Sem GPS ainda: vazio."""
        pos = getattr(rota, "posicao", None)
        if pos is None:
            return {}
        return rastreio.resumo_motorista(rota, pos.latitude, pos.longitude, com_ruas=False)


class RastreioPainelView(APIView):
    """GET /api/rastreio/ -- onde cada rota está agora e qual o próximo local (para o painel do cartório)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        resposta = []
        for rota in Rota.objects.select_related("posicao"):
            pos = getattr(rota, "posicao", None)
            item = {"rota": rota.numero, "responsavel": rota.responsavel, "placa": rota.placa,
                    "rastreando": bool(rota.token_rastreio), "posicao": None, "proximo": None, "pendentes": [],
                    "finalizada": rastreio.rota_finalizada(rota)}
            if pos:
                item["posicao"] = {"latitude": pos.latitude, "longitude": pos.longitude,
                                   "precisao_m": pos.precisao_m, "atualizado_em": pos.atualizado_em}
                # todos os locais pendentes com coordenada (do mais perto ao mais longe): alimentam o mapa
                item["pendentes"] = rastreio.avaliar(rota, pos.latitude, pos.longitude)
                # o "próximo" pula os locais em que o motorista já confirmou a chegada (igual à tela dele)
                ja_chegou = rastreio.locais_com_chegada(rota)
                for i in item["pendentes"]:
                    i["chegada_confirmada"] = i["local_id"] in ja_chegou
                faltam = [i for i in item["pendentes"] if not i["chegada_confirmada"]]
                item["proximo"] = rastreio.proximo_local(rota, pos.latitude, pos.longitude, itens=faltam)
            resposta.append(item)
        return Response(resposta)


class AvaliarRotaView(APIView):
    """
    GET /api/rotas/<n>/avaliar/?lat=&lng= -- avalia a rota a partir de um ponto (ou da última posição GPS):
    locais pendentes por proximidade, com distância e tempo estimado, e a ordem sugerida de visita.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, numero):
        rota = get_object_or_404(Rota.objects.select_related("posicao"), numero=numero)
        lat, lng = request.query_params.get("lat"), request.query_params.get("lng")
        if lat is None and lng is None and hasattr(rota, "posicao"):
            lat, lng = rota.posicao.latitude, rota.posicao.longitude
        if not geo.coordenadas_validas(lat, lng):
            return erro("Informe lat e lng (ou aguarde a primeira posição GPS da rota).")
        lat, lng = float(lat), float(lng)
        itens = rastreio.avaliar(rota, lat, lng)
        pendentes = rastreio.locais_pendentes(rota)
        sem_coord = [l.nome for l in pendentes if not geo.coordenadas_validas(l.latitude, l.longitude)]
        ordem = geo.ordenar_por_proximidade((lat, lng), [(i["local_id"], (i["latitude"], i["longitude"])) for i in itens])
        por_id = {i["local_id"]: i for i in itens}
        return Response({
            "rota": rota.numero,
            "origem": {"latitude": lat, "longitude": lng},
            "proximo": itens[0] if itens else None,
            "por_proximidade": itens,
            "ordem_sugerida": [por_id[i]["local"] for i in ordem],
            "sem_coordenadas": sem_coord,
            "aviso": ("Alguns locais não têm coordenadas; rode 'manage.py geocodificar_locais'." if sem_coord else ""),
        })
