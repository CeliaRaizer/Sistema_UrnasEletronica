"""Preenche latitude/longitude dos locais de votação pelo endereço (Nominatim / OpenStreetMap).

Uso:  python manage.py geocodificar_locais [--simular] [--refazer] [--estado "Santa Catarina"]

Respeita a política de uso do Nominatim (máx. 1 requisição por segundo, User-Agent identificado).
Confira os resultados: endereço rural ou de capela nem sempre é encontrado; ajuste à mão no painel
(PATCH /api/locais/<id>/ com latitude e longitude) ou no /admin/.
"""
import json
import os
import time
import urllib.parse
import urllib.request

from django.core.management.base import BaseCommand

from api.models import LocalVotacao

URL = "https://nominatim.openstreetmap.org/search"


def buscar(consulta, agente):
    """Devolve (lat, lng) do primeiro resultado ou None. Isolada para facilitar teste."""
    url = URL + "?" + urllib.parse.urlencode({"q": consulta, "format": "json", "limit": 1, "countrycodes": "br"})
    req = urllib.request.Request(url, headers={"User-Agent": agente})
    with urllib.request.urlopen(req, timeout=10) as r:
        dados = json.load(r)
    return (float(dados[0]["lat"]), float(dados[0]["lon"])) if dados else None


class Command(BaseCommand):
    help = "Geocodifica os locais de votação que ainda não têm coordenadas."

    def add_arguments(self, parser):
        parser.add_argument("--simular", action="store_true", help="mostra o resultado sem gravar")
        parser.add_argument("--refazer", action="store_true", help="refaz também os que já têm coordenadas")
        parser.add_argument("--estado", default="Santa Catarina")
        parser.add_argument("--pausa", type=float, default=1.1, help="segundos entre consultas (mín. 1)")

    def handle(self, *args, simular, refazer, estado, pausa, **kw):
        agente = os.environ.get("GEOCODER_USER_AGENT", "sistema-urnas/1.0 (contato: defina GEOCODER_USER_AGENT)")
        qs = LocalVotacao.objects.select_related("municipio")
        if not refazer:
            qs = qs.filter(latitude__isnull=True)
        achados = falhas = 0
        for local in qs:
            tentativas = [f"{local.endereco}, {local.municipio.nome}, {estado}, Brasil" if local.endereco else None,
                          f"{local.nome}, {local.municipio.nome}, {estado}, Brasil",
                          f"{local.municipio.nome}, {estado}, Brasil"]
            resultado, precisao = None, ""
            for i, consulta in enumerate(t for t in tentativas if t):
                try:
                    resultado = buscar(consulta, agente)
                except OSError as e:
                    self.stderr.write(f"Falha de rede ({e}); interrompido.")
                    return
                time.sleep(max(pausa, 1.0))
                if resultado:
                    # só a última tentativa (centro do município) é imprecisa; avise
                    precisao = " [APROXIMADO: centro do município]" if consulta == tentativas[-1] else ""
                    break
            if resultado:
                achados += 1
                self.stdout.write(f"OK  {local.nome} -> {resultado[0]:.5f}, {resultado[1]:.5f}{precisao}")
                if not simular and not precisao:  # aproximados NÃO são gravados
                    local.latitude, local.longitude = resultado
                    local.save(update_fields=["latitude", "longitude"])
            else:
                falhas += 1
                self.stdout.write(f"--  {local.nome}: não encontrado")
        self.stdout.write(f"Concluído: {achados} encontrados, {falhas} sem resultado" + (" (simulação)" if simular else ""))
