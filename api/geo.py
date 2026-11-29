"""Cálculos geográficos: distância, ordem por proximidade e tempo estimado de chegada.

Sem dependências externas. O traçado real pelas ruas (OSRM) é opcional: só é consultado se
OSRM_URL estiver configurado, para não enviar coordenadas a um servidor de terceiros sem decisão explícita.
"""
import json
import os
import urllib.error
import urllib.request
from math import asin, cos, radians, sin, sqrt

RAIO_TERRA_KM = 6371.0088
VELOCIDADE_MEDIA_KMH = float(os.environ.get("ROTA_VELOCIDADE_KMH", "40"))
# A estrada é mais longa que a linha reta. Em região de serra (Meio-Oeste catarinense) medimos 1,4 a 1,7
# contra o Google Maps; 1,5 é a média. Ajuste com ROTA_FATOR_ESTRADA se a sua região for mais plana.
FATOR_ESTRADA = float(os.environ.get("ROTA_FATOR_ESTRADA", "1.5"))


def coordenadas_validas(lat, lng):
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError):
        return False
    return -90 <= lat <= 90 and -180 <= lng <= 180


def distancia_km(a, b):
    """Distância em linha reta (haversine) entre dois pontos (lat, lng), em km."""
    lat1, lng1, lat2, lng2 = map(radians, (a[0], a[1], b[0], b[1]))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * RAIO_TERRA_KM * asin(sqrt(h))


def eta_minutos(dist_reta_km):
    """Estimativa de minutos para percorrer a distância em linha reta, considerando a estrada."""
    return max(1, round(dist_reta_km * FATOR_ESTRADA / VELOCIDADE_MEDIA_KMH * 60))


def km_estrada_estimado(dist_reta_km):
    """Distância aproximada por estrada, a partir da linha reta (estimativa, não é a rota real)."""
    return round(dist_reta_km * FATOR_ESTRADA, 1)


def ordenar_por_proximidade(origem, pontos):
    """
    Ordem de visita pelo vizinho mais próximo. `pontos` = lista de (id, (lat, lng)).
    Heurística simples e rápida (boa para as 5 a 20 paradas de uma rota); não é o ótimo do caixeiro-viajante.
    """
    restantes, atual, ordem = list(pontos), origem, []
    while restantes:
        mais_perto = min(restantes, key=lambda p: distancia_km(atual, p[1]))
        restantes.remove(mais_perto)
        ordem.append(mais_perto[0])
        atual = mais_perto[1]
    return ordem


def rota_viaria(origem, destino, timeout=4):
    """Distância (km) e duração (min) pelas ruas via OSRM. Devolve None se não configurado ou se falhar."""
    base = os.environ.get("OSRM_URL", "").rstrip("/")
    if not base:
        return None
    url = (f"{base}/route/v1/driving/{origem[1]},{origem[0]};{destino[1]},{destino[0]}"
           "?overview=false")
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            rota = json.load(r)["routes"][0]
        return {"km": round(rota["distance"] / 1000, 1), "min": max(1, round(rota["duration"] / 60))}
    except (urllib.error.URLError, OSError, KeyError, IndexError, ValueError):
        return None
