from django import forms
from django.contrib import admin

from .geo import coordenadas_validas
from .models import (AvisoChegada, Entrega, LocalVotacao, Municipio, Ocorrencia, PosicaoRota, Rota,
                     Secao, Urna)


class LocalForm(forms.ModelForm):
    """Recusa coordenadas impossíveis (o admin aceitaria qualquer número)."""
    class Meta:
        model = LocalVotacao
        fields = "__all__"

    def clean(self):
        dados = super().clean()
        lat, lng = dados.get("latitude"), dados.get("longitude")
        if (lat is None) != (lng is None):
            raise forms.ValidationError("Preencha latitude e longitude juntas (ou deixe as duas vazias).")
        if lat is not None and not coordenadas_validas(lat, lng):
            raise forms.ValidationError(
                "Coordenada inválida: latitude vai de -90 a 90 e longitude de -180 a 180 "
                "(confira o ponto decimal, ex.: -51.2941 e não -512941).")
        return dados


@admin.register(LocalVotacao)
class LocalAdmin(admin.ModelAdmin):
    form = LocalForm
    list_display = ("nome", "municipio", "area", "presidente", "data_entrega", "hora_saida", "hora_prevista",
                    "latitude", "longitude")
    list_filter = ("municipio", "area")
    search_fields = ("nome",)


@admin.register(Secao)
class SecaoAdmin(admin.ModelAdmin):
    list_display = ("numero", "zona", "local", "rota")
    list_filter = ("local__municipio", "rota")


@admin.register(Urna)
class UrnaAdmin(admin.ModelAdmin):
    list_display = ("patrimonio", "secao", "contingencia", "municipio")
    list_filter = ("contingencia",)
    search_fields = ("patrimonio",)


@admin.register(Entrega)
class EntregaAdmin(admin.ModelAdmin):
    list_display = ("urna", "status", "responsavel_distribuicao", "recebido_por", "confirmado_em")
    list_filter = ("status",)


admin.site.register(Municipio)
@admin.register(Rota)
class RotaAdmin(admin.ModelAdmin):
    list_display = ("numero", "responsavel", "placa", "celular")

admin.site.register(Ocorrencia)


@admin.register(PosicaoRota)
class PosicaoAdmin(admin.ModelAdmin):
    list_display = ("rota", "latitude", "longitude", "atualizado_em")


@admin.register(AvisoChegada)
class AvisoAdmin(admin.ModelAdmin):
    list_display = ("enviado_em", "rota", "local", "canal", "sucesso", "detalhe")
    list_filter = ("canal", "sucesso", "rota")
    readonly_fields = [f.name for f in AvisoChegada._meta.fields]
