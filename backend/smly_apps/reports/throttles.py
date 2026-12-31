from rest_framework.throttling import SimpleRateThrottle


class ReportExportThrottle(SimpleRateThrottle):
    """A file is built while the caller waits and uses much memory. One limit for all three formats.

    Requests are counted with `incr`, which is atomic. DRF's own throttle reads its history and
    writes it back, so requests sent together all get through. The window starts at the first one.
    """

    scope = "report_export"

    def get_cache_key(self, request, view) -> str:
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}

    def allow_request(self, request, view) -> bool:
        key = self.get_cache_key(request, view)
        self.cache.add(key, 0, self.duration)
        try:
            return self.cache.incr(key) <= self.num_requests
        except ValueError:  # The window ended between the two calls.
            self.cache.add(key, 1, self.duration)
            return True

    def wait(self) -> float:
        """The most the caller can have to wait."""
        return self.duration
