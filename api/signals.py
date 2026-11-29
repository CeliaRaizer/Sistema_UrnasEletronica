from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Entrega, Ocorrencia, PosicaoRota
from .realtime import avisar_painel


def _depois_do_commit(tipo, **extra):
    # só avisa quando a gravação realmente foi confirmada no banco
    transaction.on_commit(lambda: avisar_painel(tipo, **extra))


@receiver(post_save, sender=Entrega)
@receiver(post_delete, sender=Entrega)
def entrega_mudou(sender, instance, **kwargs):
    _depois_do_commit("entrega")


@receiver(post_save, sender=Ocorrencia)
def ocorrencia_nova(sender, instance, created, **kwargs):
    if created:
        _depois_do_commit("ocorrencia")


@receiver(post_save, sender=PosicaoRota)
def posicao_mudou(sender, instance, **kwargs):
    _depois_do_commit("posicao", rota=instance.rota.numero)
