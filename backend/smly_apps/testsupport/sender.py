class MemoryOtpSender:
    """Keeps messages so tests can read the code."""

    outbox: list = []

    def send(self, identifier: str, message: str) -> None:
        self.outbox.append((identifier, message))
