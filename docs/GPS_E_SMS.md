# GPS das rotas, local mais próximo e aviso por SMS

## Notificação push de entrega e de chegada
No painel do cartório, escolha **Ativar notificações** e permita os avisos do navegador. Os dispositivos
inscritos recebem notificação (mesmo com o painel fechado) em dois momentos:

1. **Chegada ao local** — na tela do motorista (`/rastreio/...`), ao tocar em **Confirmar chegada neste local**,
   o cartório é avisado via service worker (Web Push). Só uma vez por rota/local.
2. **Urna entregue** — quando o campo confirma a entrega de uma urna no fluxo de confirmação.

Cada navegador/dispositivo precisa ser ativado separadamente; HTTPS é necessário (localhost funciona).

Configure `WEBPUSH_VAPID_PUBLIC_KEY`, `WEBPUSH_VAPID_PRIVATE_KEY` e `WEBPUSH_VAPID_SUBJECT` no ambiente do
Django. Gere o par uma única vez no ambiente Python do projeto com:

```powershell
@'
from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid, b64urlencode

vapid = Vapid()
vapid.generate_keys()
public_key = vapid.public_key.public_bytes(
    serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
)
private_key = vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
print("WEBPUSH_VAPID_PUBLIC_KEY=" + b64urlencode(public_key))
print("WEBPUSH_VAPID_PRIVATE_KEY=" + b64urlencode(private_key))
'@ | .\venv\Scripts\python.exe -
```

Copie os dois valores para as variáveis de ambiente do servidor, defina `WEBPUSH_VAPID_SUBJECT` como um contato
`mailto:` e mantenha `WEBPUSH_VAPID_PRIVATE_KEY` em segredo. Não gere chaves novas a cada deploy: dispositivos já
inscritos dependem da mesma chave pública. Se as chaves não estiverem configuradas, o painel informa que o push
está indisponível. Entregas divergentes e confirmações repetidas não geram uma segunda notificação.

## Como funciona
1. **Coordenadas dos locais:** `python manage.py geocodificar_locais` (OpenStreetMap/Nominatim, 1 consulta/s).
   Confira o resultado; locais rurais podem sair "APROXIMADO". Corrija pelo `/admin/` ou pela API (`PATCH /api/locais/<id>/`).
2. **Link do motorista:** no painel, aba *Rotas em campo (GPS)* → *Gerar link*. O motorista abre no celular, toca
   em *Iniciar compartilhamento* e mantém a tela ligada.
3. **Avaliação:** a cada ~15 s o sistema calcula o local pendente mais próximo, a distância e o tempo estimado
   (linha reta × fator de estrada; com `OSRM_URL` configurado, usa o traçado pelas ruas).
   *Avaliar rota* mostra todos os pendentes por proximidade e uma ordem sugerida (vizinho mais próximo).
4. **Aviso:** quando faltar `AVISO_ETA_MIN` minutos (padrão 15) ou `AVISO_RAIO_KM` km (padrão 3), o presidente
   de prédio recebe um SMS. **Uma vez só** por rota/local/telefone, **só se `data_entrega` for hoje**, só para celular.
   Cada envio fica registrado em *Avisos de chegada* no `/admin/`.

## Distância e tempo: o que é estimativa e o que é real
- Por padrão o sistema mostra **≈ km por estrada (estimativa)**: a distância em linha reta multiplicada por um
  fator (`ROTA_FATOR_ESTRADA`, padrão 1,5, calibrado contra o Google Maps na região de serra: 1,4 a 1,7).
  Pode errar uns 15 a 25%. A linha reta também é exibida, para não haver dúvida.
- Para o **trajeto real pelas ruas**, aponte `OSRM_URL` para um servidor OSRM. O servidor público de demonstração
  (`https://router.project-osrm.org`) serve para testar, mas não tem garantia de disponibilidade nem é para uso
  pesado, e **envia as coordenadas do caminhão a um terceiro**. Em produção use um OSRM próprio ou um provedor
  de rotas contratado. Quando ativo, a tela passa a dizer "pelas ruas". Falhas caem na estimativa sem travar.
- A **tela do motorista** tem mapa e o botão **Navegar até este local**, que abre o Google Maps com o destino e a
  rota exata (esse é o número que vale para o motorista).

## SMS de verdade
Padrão é `SMS_BACKEND=console` (apenas registra no log; use isto em testes). Para enviar:
`SMS_BACKEND=twilio` + `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM`. Outro provedor (Zenvia, Total Voice):
acrescente uma função em `api/notificacoes.py` e registre em `BACKENDS`. **Teste primeiro com seu próprio número.**

## Limitações (leia)
- Navegadores **pausam o GPS com a tela apagada ou o navegador em segundo plano**. A página pede para manter a
  tela ligada (Wake Lock), mas se o motorista bloquear o celular o rastreio para. Para rastreio contínuo de verdade
  é preciso um app nativo.
- Precisa de **HTTPS** (o navegador só libera GPS em página segura) e de internet no veículo; em área rural sem
  sinal as posições atrasam e chegam depois.
- Distância/tempo são **estimativas**, não navegação por voz.

## Privacidade (LGPD) — decisões a tomar antes de usar de verdade
- A posição do motorista e o telefone do presidente de prédio são **dados pessoais**. Defina a base legal e quem
  responde por eles (o controlador é o órgão), informe os motoristas e registre o consentimento/ciência.
- O sistema guarda **apenas a última posição** de cada rota (sem histórico) e a resposta pública ao motorista não traz
  nome nem telefone de ninguém. Apague `PosicaoRota` e `AvisoChegada` após a eleição (`/admin/` ou *Apagar dados*).
- O link de rastreio é uma credencial: quem o tem envia posições da rota. *Renovar* invalida o anterior.
