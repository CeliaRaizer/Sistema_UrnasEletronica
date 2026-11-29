"""Rastreio das rotas: próximo local, tempo estimado e aviso automático ao presidente de prédio."""
import os
import unicodedata

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import geo
from .models import AvisoChegada, Entrega, LocalVotacao, PosicaoRota
from .notificacoes import enviar_sms, normalizar_telefones, somente_celulares

AVISO_ETA_MIN = int(os.environ.get("AVISO_ETA_MIN", "15"))    # avisa quando faltar até X min
AVISO_RAIO_KM = float(os.environ.get("AVISO_RAIO_KM", "3"))   # ...ou quando estiver a até X km (linha reta)


def locais_pendentes(rota):
    """Locais da rota (com coordenadas) que ainda têm alguma urna não entregue."""
    locais = (LocalVotacao.objects.filter(secoes__rota=rota).distinct()
              .prefetch_related("secoes__urnas__entrega"))
    pendentes = []
    for local in locais:
        urnas = [u for s in local.secoes.all() if s.rota_id == rota.id for u in s.urnas.all()]
        if urnas and any(getattr(u, "entrega", None) is None or u.entrega.status != Entrega.ENTREGUE
                         for u in urnas):
            pendentes.append(local)
    return pendentes


def avaliar(rota, lat, lng):
    """
    Para a posição dada, devolve os locais pendentes com coordenadas, do mais próximo ao mais distante,
    cada um com distância e ETA. A lista vazia significa: nada pendente ou nenhum local geocodificado.
    """
    origem = (lat, lng)
    itens = []
    for local in locais_pendentes(rota):
        if not geo.coordenadas_validas(local.latitude, local.longitude):
            continue  # vazia ou impossível (ex.: longitude fora de -180..180): fica de fora do cálculo
        d = geo.distancia_km(origem, (local.latitude, local.longitude))
        itens.append({"local_id": local.id, "local": local.nome, "municipio": local.municipio.nome,
                      "distancia_km": round(d, 2),                 # linha reta
                      "km_estrada": geo.km_estrada_estimado(d),    # estimativa por estrada
                      "fonte": "estimativa",                       # vira "ruas" quando há rota real (OSRM)
                      "eta_min": geo.eta_minutos(d),
                      "latitude": local.latitude, "longitude": local.longitude})
    itens.sort(key=lambda x: x["distancia_km"])
    return itens


def _via_ruas(origem, destino):
    """Rota real pelas ruas (OSRM), com cache de 60 s por ~100 m: o painel e o motorista pedem a toda hora,
    e uma falha do servidor de rotas não pode atrasar cada requisição (a falha também fica em cache)."""
    chave = f"via:{round(destino[0], 5)}:{round(destino[1], 5)}:{round(origem[0], 3)}:{round(origem[1], 3)}"
    achado = cache.get(chave, "vazio")
    if achado != "vazio":
        return achado
    via = geo.rota_viaria(origem, destino)
    cache.set(chave, via, 60)
    return via


def proximo_local(rota, lat, lng, com_ruas=True, itens=None):
    """O local pendente mais próximo. Se OSRM_URL estiver configurado, troca a estimativa pela rota real."""
    itens = itens if itens is not None else avaliar(rota, lat, lng)
    if not itens:
        return None
    alvo = dict(itens[0])
    if com_ruas:
        via = _via_ruas((lat, lng), (alvo["latitude"], alvo["longitude"]))
        if via:
            alvo["km_estrada"], alvo["eta_min"], alvo["fonte"] = via["km"], via["min"], "ruas"
    alvo["restantes"] = len(itens)
    return alvo


def _sem_acentos(texto):
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()


def _nome_curto(nome, limite=45):
    """Nome do local sem acentos e cortado em palavra inteira: mantém o SMS em 1 mensagem."""
    # "Escola de Educação Básica" é o início genérico de quase todos os nomes e gasta 25 dos 45 caracteres;
    # a parte que identifica o local vem DEPOIS, então abrevia o prefixo em vez de cortar o fim.
    n = _sem_acentos(nome).title().replace("Escola De Educacao Basica", "EEB")
    if len(n) <= limite:
        return n
    return n[:limite].rsplit(" ", 1)[0] + "..."


def _mensagem(local, eta):
    """Só caracteres ASCII e menos de 160: uma acentuação ou um texto longo fazem o SMS ser cobrado em 2 a 3 partes
    (com acento, o limite cai de 160 para 70 caracteres por mensagem)."""
    return (f"Cartorio Eleitoral: urnas a caminho de {_nome_curto(local.nome)} "
            f"(chegada em ~{eta} min). Msg automatica, nao responda.")


def disparar_avisos(rota, itens, hoje=None):
    """
    Envia o aviso (uma única vez por rota/local/telefone) para os locais próximos o bastante.
    Só avisa se a entrega do local está marcada para HOJE, o que evita SMS fora de hora por teste ou erro.
    """
    hoje = hoje or timezone.localdate()
    enviados = []
    for item in itens:
        if not (item["eta_min"] <= AVISO_ETA_MIN or item["distancia_km"] <= AVISO_RAIO_KM):
            continue
        local = LocalVotacao.objects.get(pk=item["local_id"])
        if local.data_entrega != hoje:
            continue
        for tel in somente_celulares(normalizar_telefones(local.presidente_telefone)):
            texto = _mensagem(local, item["eta_min"])
            try:
                with transaction.atomic():
                    # reserva o aviso ANTES de enviar: duas posições simultâneas não duplicam o SMS
                    aviso = AvisoChegada.objects.create(rota=rota, local=local, telefone=tel,
                                                        mensagem=texto, canal="reservando")
            except IntegrityError:
                continue
            canal, ok, detalhe = enviar_sms(tel, texto)
            aviso.canal, aviso.sucesso, aviso.detalhe = canal, ok, detalhe
            aviso.save(update_fields=["canal", "sucesso", "detalhe"])
            enviados.append({"local": local.nome, "telefone": "*" * (len(tel) - 4) + tel[-4:], "sucesso": ok})
    return enviados


def registrar_posicao(rota, lat, lng, precisao=None):
    """Guarda a última posição, avalia o próximo local e dispara os avisos. Devolve o resumo."""
    PosicaoRota.objects.update_or_create(
        rota=rota, defaults={"latitude": lat, "longitude": lng, "precisao_m": precisao})
    itens = avaliar(rota, lat, lng)
    avisos = disparar_avisos(rota, itens)
    # lista pública (tela do motorista): só nome do local e coordenadas, nada do presidente
    publicos = [{k: i[k] for k in ("local", "municipio", "latitude", "longitude", "distancia_km", "km_estrada", "eta_min")}
                for i in itens[:30]]
    return {"proximo": proximo_local(rota, lat, lng, itens=itens), "restantes": len(itens),
            "pendentes": publicos, "avisos_enviados": len(avisos)}
