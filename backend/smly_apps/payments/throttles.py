from rest_framework.throttling import SimpleRateThrottle


class PaymentThrottle(SimpleRateThrottle):
    scope = "payment"

    def get_cache_key(self, request, view) -> str | None:
        if not request.user.is_authenticated:
            return None
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}


class WebhookThrottle(SimpleRateThrottle):
    scope = "webhook"

    def get_cache_key(self, request, view) -> str:
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}
