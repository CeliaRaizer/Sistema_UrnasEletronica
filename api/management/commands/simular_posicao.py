"""Simula o GPS de uma rota perto de um local de votação, para testar o aviso por SMS sem sair de casa.

Uso:  python manage.py simular_posicao 6 --local HERIBERTO [--metros 1500]

ATENÇÃO: roda a mesma lógica do GPS de verdade. Com SMS_BACKEND=console (padrão) nada é enviado, só registrado.
Com SMS_BACKEND=twilio, o SMS SAI de verdade para o telefone do presidente cadastrado no local.
"""
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from api import geo, rastreio
from api.models import AvisoChegada, Rota
from api.notificacoes import normalizar_telefones, somente_celulares


class Command(BaseCommand):
    help = "Simula a posição GPS de uma rota perto de um local (testa o aviso por SMS)."

    def add_arguments(self, parser):
        parser.add_argument("rota", type=int)
        parser.add_argument("--local", default="", help="parte do nome do local (padrão: o primeiro pendente)")
        parser.add_argument("--metros", type=int, default=1500, help="distância ao local, em metros")

    def handle(self, *args, rota, local, metros, **kw):
        try:
            r = Rota.objects.get(numero=rota)
        except Rota.DoesNotExist:
            raise CommandError(f"Rota {rota} não existe.")
        candidatos = [l for l in rastreio.locais_pendentes(r)
                      if geo.coordenadas_validas(l.latitude, l.longitude) and local.lower() in l.nome.lower()]
        if not candidatos:
            raise CommandError("Nenhum local pendente com coordenada válida (e esse nome) nesta rota.")
        alvo = candidatos[0]
        lat, lng = alvo.latitude + metros / 111320, alvo.longitude   # ao norte do local, a ~X metros
        self.stdout.write(f"Rota {rota} simulada a ~{metros} m de: {alvo.nome}")

        antes = AvisoChegada.objects.filter(rota=r, local=alvo).count()
        resumo = rastreio.registrar_posicao(r, lat, lng, 20)
        enviados = AvisoChegada.objects.filter(rota=r, local=alvo).count() - antes
        self.stdout.write(f"Próximo local segundo o sistema: {resumo['proximo']['local']} "
                          f"(≈{resumo['proximo']['km_estrada']} km, ~{resumo['proximo']['eta_min']} min)")

        if enviados:
            for a in AvisoChegada.objects.filter(rota=r, local=alvo)[:enviados]:
                if a.sucesso:
                    self.stdout.write(self.style.SUCCESS(f"AVISO REGISTRADO via '{a.canal}': {a.detalhe}"))
                else:
                    self.stdout.write(self.style.ERROR(f"FALHOU o envio via '{a.canal}': {a.detalhe}"))
                    self.stdout.write("Corrija e, para tentar de novo, apague este registro em Admin -> Avisos de chegada.")
            return

        # nenhum aviso saiu: explica o motivo (o que mais confunde na hora do teste)
        self.stdout.write(self.style.WARNING("Nenhum aviso foi enviado. Motivos possíveis:"))
        item = next((i for i in rastreio.avaliar(r, lat, lng) if i["local_id"] == alvo.id), None)
        if item and not (item["eta_min"] <= rastreio.AVISO_ETA_MIN or item["distancia_km"] <= rastreio.AVISO_RAIO_KM):
            self.stdout.write(f" - longe demais ({item['eta_min']} min; avisa a partir de {rastreio.AVISO_ETA_MIN} min). Use --metros menor.")
        if alvo.data_entrega != timezone.localdate():
            self.stdout.write(f" - a data de entrega do local é {alvo.data_entrega or 'vazia'}, e o aviso só sai se for HOJE ({timezone.localdate()}).")
        numeros = normalizar_telefones(alvo.presidente_telefone)
        if not somente_celulares(numeros):
            self.stdout.write(f" - sem celular válido no telefone do presidente ('{alvo.presidente_telefone}'). "
                              "Use o formato (49) 99999-1234; fixo não recebe SMS.")
        elif AvisoChegada.objects.filter(rota=r, local=alvo).exists():
            self.stdout.write(" - esse aviso JÁ foi enviado antes (só sai uma vez). Para repetir o teste, apague o registro em "
                              "Admin → Avisos de chegada.")
