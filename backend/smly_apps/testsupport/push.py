class MemoryPushSender:
    sent: list = []
    result = "sent"

    def send(self, token: str, title: str, body: str, data: dict) -> str:
        MemoryPushSender.sent.append({"token": token, "title": title, "body": body, "data": data})
        return MemoryPushSender.result
