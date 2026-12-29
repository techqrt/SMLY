from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Sum
from django.db.models.functions import Coalesce

from smly_apps.finance.models import Fund


class Command(BaseCommand):
    help = "Compares every fund's stored balance with the sum of its ledger entries."

    def handle(self, *args, **options) -> None:
        funds = Fund.objects.annotate(total=Coalesce(Sum("entries__amount"), Decimal("0"))).order_by("pk")
        wrong = [fund for fund in funds if fund.balance != fund.total]
        for fund in wrong:
            self.stderr.write(f"Fund {fund.pk}: stored {fund.balance}, ledger {fund.total}")
        if wrong:
            raise CommandError(f"{len(wrong)} fund balance(s) differ from the ledger")
        self.stdout.write(f"{len(funds)} fund(s) match the ledger")
