# Publicar com Tailscale (sistema rodando no seu computador, em Docker)

Complementa o tutorial do professor (`tutorial-tailscale-docker.pdf`) com o que é específico deste sistema.
O tutorial explica o Tailscale; aqui está **o que decidir e o que configurar neste projeto**.

## O que isso é, e o que não é
- O Tailscale Funnel dá um endereço **fixo** `https://casa.tailXXXX.ts.net` que chega ao seu computador, sem abrir
  porta no roteador. Serve muito bem para **demonstração e avaliação**.
- O computador precisa ficar **ligado e sem suspender**, com o **Docker Desktop** rodando. O Funnel tem limite de
  banda que não dá para configurar, e só escuta nas portas 443, 8443 e 10000.
- Não é a solução para a eleição real. Para isso, veja `docs/NUVEM.md` (servidor com Docker, HTTPS e backup).

## Quais telas ficam públicas?
O Tailscale decide por **endereço**, não por tela: o Funnel publica a porta inteira (a mesma porta não pode ser
pública e privada ao mesmo tempo). Veja quem usa cada parte:

| Parte do sistema | Quem usa | Login | Precisa ser pública? |
|---|---|---|---|
| Painel (Acompanhamento, Rotas, GPS, Locais, Cadastro, Importar, Link) | equipe do cartório | sim | não (poderia ser só pela tailnet) |
| `/confirmar` | presidentes de prédio e motoristas | **não**, por desenho | **sim** |
| `/rastreio/<código>` | motorista (GPS) | link secreto | **sim** |
| `/admin/` | administrador | sim (do Django) | não |

Quem confirma urna e quem dirige não vai instalar Tailscale, então ao menos as telas de campo precisam ser públicas.

**Caminho 1: tudo público (o do tutorial).** Um único `tailscale funnel`. É o mais simples e serve para a
apresentação. As telas do painel continuam protegidas por senha, mas ficam visíveis na internet, então faça o
checklist de segurança abaixo.

**Caminho 2: só o necessário público.** Exige uma segunda entrada (outro nginx) que deixe passar apenas as rotas de
campo, com o Funnel nela, e o painel completo só por `tailscale serve` em outra porta. Dá mais trabalho e **não está
implementado nem testado**.

## Passo a passo (Caminho 1)
**1. Docker no ar.** Copie `.env.example` para `.env`, edite (chave, senha do administrador) e suba:
```powershell
docker compose up -d --build
```
Teste em `http://localhost:8082`. O compose já tem `restart: unless-stopped`.

**2. Tailscale.** Siga o tutorial do professor (instalar, MagicDNS, HTTPS Certificates, nome da máquina `casa`).

**3. Informe o endereço ao Django**, no `.env`, com o **nome completo** da sua máquina (não use `.ts.net` solto, que
liberaria qualquer rede Tailscale):
```
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,casa.tailXXXX.ts.net
DJANGO_CSRF_TRUSTED_ORIGINS=http://localhost:8082,https://casa.tailXXXX.ts.net
```
e recrie o contêiner para ler o `.env`:
```powershell
docker compose up -d --force-recreate web
```
Sem isso aparece erro 400 ("Invalid Host") ou falha de CSRF no login do `/admin/`.

**4. Publicar** (terminal como administrador, sem `sudo`):
```powershell
tailscale funnel --bg 8082
tailscale funnel status
```

**5. Levar os dados do seu banco local para o Docker.** O Docker usa um banco **separado** (volume `dados`), vazio no
início. Para não digitar tudo de novo (locais, urnas, coordenadas), no computador, com o `venv` ativo:
```powershell
$env:PYTHONUTF8="1"
python manage.py dumpdata api --exclude api.pushsubscription --exclude api.avisochegada --exclude api.posicaorota --indent 2 -o dados.json
docker compose cp dados.json web:/tmp/dados.json
docker compose exec web python manage.py loaddata /tmp/dados.json
```
O `PYTHONUTF8` evita que o Windows grave os acentos em outra codificação. Ficam de fora, de propósito, as inscrições
de push, as posições e os avisos (pertencem a usuários e sessões que não existem no Docker); cada pessoa ativa as
notificações de novo. Os usuários vêm do `.env` (`DJANGO_SUPERUSER_*`). Apague o `dados.json` depois: tem nomes e
telefones.

**6. Teste de fora.** No celular, **desligue o Wi-Fi** (use dados móveis) e abra `https://casa.tailXXXX.ts.net`: login,
`/confirmar`, o link de GPS e as notificações. O primeiro acesso pode levar uns 30 segundos (emissão do certificado).
Gere o QR do "Link de confirmação" **por esse endereço**; como ele não muda, o QR e as notificações ficam valendo.

## Antes de abrir para a internet
- **Senha longa** para o administrador e uma `DJANGO_SECRET_KEY` própria.
- **O login agora limita tentativas**: 10 por minuto e 100 por dia por usuário, e 30 por minuto por endereço. Depois
  do limite, aparece "Muitas tentativas de entrada. Tente novamente em N segundos."
- **O `/admin/` do Django também fica exposto e não tem limite de tentativas.** Use senha forte e, quando não precisar
  mais dele, desligue o Funnel.
- **As telas de campo não pedem login.** `/api/urnas/consulta/` devolve seção, local e o nome de quem recebeu a urna,
  com limite de 120 consultas por minuto. Para uso real convém um **código de acesso do campo** embutido no QR (ainda
  não feito).
- Não publique dados reais de eleição em teste público.
- **Ao terminar, desligue:** `tailscale funnel reset`.

## O que não foi testado
O Tailscale e o Docker não rodaram no ambiente onde isto foi escrito. Foram testados: o limite de tentativas do login
(9 testes automáticos), a exportação e a importação dos dados (inclusive com acentos) entre dois bancos, e os
comandos de configuração conferidos contra a documentação do Tailscale. A parte do Funnel em si (certificado, acesso
de fora, WebSocket do painel ao vivo) precisa ser confirmada na sua máquina.
