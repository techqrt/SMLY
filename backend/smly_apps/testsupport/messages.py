class MemoryMessageSender:
    sent: list = []

    def send(self, account, to: str, text: str, template_id: str) -> None:
        MemoryMessageSender.sent.append(
            {"account": account.sender, "to": to, "text": text, "template": template_id}
        )
