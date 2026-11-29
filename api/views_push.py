from urllib.parse import urlsplit

from rest_framework.response import Response
from rest_framework.views import APIView

from .models import PushSubscription
from .push import configuracao_push

_HOSTS_PUSH_PERMITIDOS = (
    "fcm.googleapis.com",
    "push.services.mozilla.com",
    "updates.push.services.mozilla.com",
    "notify.windows.com",
    "push.apple.com",
)


def _endpoint_push_valido(endpoint):
    try:
        url = urlsplit(endpoint)
        hostname = (url.hostname or "").lower()
        return (
            url.scheme == "https"
            and url.username is None
            and url.password is None
            and url.port in (None, 443)
            and any(hostname == host or hostname.endswith("." + host) for host in _HOSTS_PUSH_PERMITIDOS)
        )
    except ValueError:
        return False


class PushConfigView(APIView):
    def get(self, request):
        config = configuracao_push()
        return Response({
            "enabled": bool(config["public_key"] and config["private_key"] and config["subject"]),
            "public_key": config["public_key"],
        })


class PushSubscriptionView(APIView):
    def post(self, request):
        subscription = request.data
        if not isinstance(subscription, dict):
            return Response({"detail": "Inscrição inválida."}, status=400)

        endpoint = subscription.get("endpoint")
        keys = subscription.get("keys")
        if (not isinstance(endpoint, str) or len(endpoint) > 2048
                or not _endpoint_push_valido(endpoint)
                or not isinstance(keys, dict)
                or not all(isinstance(keys.get(key), str) and keys[key] for key in ("p256dh", "auth"))):
            return Response({"detail": "Inscrição push inválida."}, status=400)

        PushSubscription.objects.update_or_create(
            endpoint=endpoint,
            defaults={"user": request.user, "subscription": subscription},
        )
        return Response({"detail": "Notificações ativadas."}, status=201)

    def delete(self, request):
        data = request.data
        if not isinstance(data, dict):
            return Response({"detail": "Informe a inscrição a remover."}, status=400)
        endpoint = data.get("endpoint")
        if not isinstance(endpoint, str) or not endpoint:
            return Response({"detail": "Informe a inscrição a remover."}, status=400)
        PushSubscription.objects.filter(user=request.user, endpoint=endpoint).delete()
        return Response({"detail": "Notificações desativadas."})
