# Publicar na nuvem (staging e produção)

Há **uma imagem só** (`Dockerfile.cloud`: React compilado + Django/daphne) e um `docker-compose.prod.yml` que
acrescenta HTTPS automático (Caddy), Postgres, Redis e backup diário. O mesmo arquivo serve para os dois
ambientes; o que muda é o `.env.prod` (domínio, senhas, banco).

## Requisitos
- Um servidor Linux com Docker (VPS) e um domínio apontando para o IP dele (registro A).
- Portas 80 e 443 liberadas (o Caddy emite o certificado sozinho).

## Passo a passo
```bash
git clone https://github.com/SEU_USUARIO/SEU_REPO.git && cd SEU_REPO
cp .env.prod.example .env.prod        # edite: DOMINIO, POSTGRES_PASSWORD, DJANGO_SECRET_KEY, administrador
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
docker compose -f docker-compose.prod.yml logs -f web      # acompanhe a subida
```
Acesse `https://SEU_DOMINIO`. O administrador é criado na primeira subida com as variáveis `DJANGO_SUPERUSER_*`;
depois **remova a senha do `.env.prod`**.

### Staging x produção
Use dois servidores (ou dois diretórios com `AMBIENTE=staging` / `AMBIENTE=prod` e portas/domínios distintos).
Staging recebe cada mudança primeiro; só depois dispare o deploy de produção.
O workflow `Deploy` (GitHub → Actions → Run workflow) faz isso por SSH; configure os *Environments*
`staging` e `production` (este com aprovação manual) e os segredos `SSH_HOST`, `SSH_USER`, `SSH_KEY` e a variável `APP_DIR`.

### Em PaaS (Fly.io, Render, Railway…)
`Dockerfile.cloud` roda direto: defina as variáveis do `.env.prod.example`, use o Postgres gerenciado
(`DATABASE_URL`) e, se houver mais de uma instância, um Redis (`REDIS_URL`) — **sem Redis, o WebSocket só
funciona com uma instância**. Escolha um plano que não "durma" por inatividade: o campo precisa responder na hora.
Confira preços e limites atuais no site do provedor.

## Operação
| Tarefa | Comando |
|---|---|
| Atualizar | `git pull && docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build` |
| Logs | `docker compose -f docker-compose.prod.yml logs -f web` |
| Backup manual | `docker compose -f docker-compose.prod.yml exec db pg_dump -U urnas urnas > backup.sql` |
| Restaurar | `docker compose -f docker-compose.prod.yml exec -T db psql -U urnas urnas < backup.sql` |

O serviço `backup` guarda um dump por dia (14 dias) no volume `backups`; **copie-o também para fora do servidor**.

## Antes de abrir para o público
- `DJANGO_DEBUG=0` e `DJANGO_SECRET_KEY` próprio (o sistema se recusa a subir sem ele).
- Depois de validar o HTTPS, suba `DJANGO_HSTS_SECONDS` para `31536000`.
- Teste a restauração do backup **antes** do dia da eleição.

## Não testado neste ambiente
`docker build` e `docker compose` não puderam ser executados onde isto foi desenvolvido (sem Docker). Foram testados:
suíte de testes, compilação do React, servidor ASGI real (daphne, `DEBUG=0`) servindo site + API + WebSocket, e
validação sintática dos YAML. Se o primeiro `up --build` mostrar erro, envie a mensagem.
