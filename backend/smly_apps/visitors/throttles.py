from rest_framework.throttling import SimpleRateThrottle


class VisitCodeThrottle(SimpleRateThrottle):
    """Slows guessing of invitation codes. Only requests that try a code are counted."""

    scope = "visit_code"

    def get_cache_key(self, request, view) -> str | None:
        if not request.user.is_authenticated or not hasattr(request.data, "get") or not request.data.get("code"):
            return None
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}
