#!/bin/sh
set -e

python manage.py migrate --noinput

# Cria o usuário administrador na primeira subida, se as variáveis estiverem no .env
if [ -n "$DJANGO_SUPERUSER_USERNAME" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
  python manage.py createsuperuser --noinput --email "${DJANGO_SUPERUSER_EMAIL:-admin@exemplo.com}" || echo "(usuário administrador já existe)"
fi

# ASGI (HTTP + WebSocket). Um único processo: com mais de um, defina REDIS_URL para compartilhar os eventos.
exec daphne -b 0.0.0.0 -p "${PORT:-8000}" --proxy-headers --access-log - sistema_urnas.asgi:application
