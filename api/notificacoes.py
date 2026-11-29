"""Envio de SMS. O backend é escolhido por SMS_BACKEND: "console" (padrão, só registra no log) ou "twilio".

Para outro provedor (Zenvia, Total Voice...), basta criar uma função `_enviar_<nome>` com a mesma assinatura
e registrá-la em BACKENDS.
"""
import base64
import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("urnas.sms")


def normalizar_telefones(texto):
    """
    Extrai números válidos de um campo livre ("(49) 99999-1234 / 3535-1000") para o formato E.164 (+55...).
    Aceita celular (11 dígitos com DDD) e fixo (10); descarta o resto. Fixo não recebe SMS, mas é mantido
    aqui e filtrado por `somente_celulares`.
    """
    achados = []
    for pedaco in re.split(r"[/;,|\n]|\be\b|\bou\b", texto or ""):
        digitos = re.sub(r"\D", "", pedaco)
        if digitos.startswith("55") and len(digitos) in (12, 13):
            digitos = digitos[2:]
        if len(digitos) in (10, 11):
            numero = "+55" + digitos
            if numero not in achados:
                achados.append(numero)
    return achados


def somente_celulares(numeros):
    """Celular brasileiro: DDD + 9 + 8 dígitos (E.164 com 14 caracteres, ex.: +5549991234567 tem 14)."""
    return [n for n in numeros if len(n) == 14 and n[5] == "9"]


def _enviar_console(telefone, texto):
    log.warning("[SMS simulado] para %s: %s", telefone, texto)
    return True, "simulado (SMS_BACKEND=console)"


def _enviar_twilio(telefone, texto):
    sid, token = os.environ.get("TWILIO_ACCOUNT_SID"), os.environ.get("TWILIO_AUTH_TOKEN")
    origem = os.environ.get("TWILIO_FROM")
    if not (sid and token and origem):
        return False, "TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN e TWILIO_FROM não configurados"
    dados = urllib.parse.urlencode({"To": telefone, "From": origem, "Body": texto}).encode()
    req = urllib.request.Request(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", data=dados,
        headers={"Authorization": "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode()})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return True, "sid " + str(json.load(r).get("sid", ""))[:40]
    except urllib.error.HTTPError as e:
        # o Twilio explica o motivo no corpo da resposta (ex.: número não verificado na conta de teste)
        try:
            corpo = json.load(e)
            motivo = f"{corpo.get('code', '')} {corpo.get('message', '')}".strip()
        except (ValueError, OSError):
            motivo = ""
        return False, f"HTTP {e.code}: {motivo}"
    except (urllib.error.URLError, OSError) as e:
        return False, f"falha de rede: {type(e).__name__}"


BACKENDS = {"console": _enviar_console, "twilio": _enviar_twilio}


def enviar_sms(telefone, texto):
    """Devolve (canal, sucesso, detalhe). Nunca levanta exceção: um SMS que falha não pode derrubar o rastreio."""
    canal = os.environ.get("SMS_BACKEND", "console")
    funcao = BACKENDS.get(canal)
    if funcao is None:
        return canal, False, f"SMS_BACKEND '{canal}' desconhecido"
    try:
        sucesso, detalhe = funcao(telefone, texto)
    except Exception as e:  # noqa: BLE001 - isolamento intencional
        log.exception("Erro ao enviar SMS")
        return canal, False, f"erro: {type(e).__name__}"
    return canal, sucesso, detalhe[:200]
