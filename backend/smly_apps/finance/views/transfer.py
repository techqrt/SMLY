import hashlib
import json

from django.db import transaction
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.dataclasses.request import TransferRequest
from smly_apps.finance.ledger import lock_funds, post, require_held
from smly_apps.finance.models import FundTransfer, LedgerEntry
from smly_apps.finance.views.common import entry_rows, money_rows
from smly_apps.organizations.dates import past_date

TRANSFER_COLUMNS = {
    "id": "transferId",
    "society_id": "societyId",
    "from_fund_id": "fromFundId",
    "to_fund_id": "toFundId",
    "amount": "amount",
    "transfer_date": "transferDate",
    "reason": "reason",
    "created_at": "createdAt",
}


class TransferView:
    data_create = "Funds transferred successfully"
    data_repeat = "This transfer was already made"

    def create_extract(self, params: TransferRequest, key: str, scope: TenantScope, actor) -> Response:
        if not key or len(key) > 80:
            raise ValidationError({"Idempotency-Key": "Send this header, at most 80 characters"})
        digest = self._digest(params)
        with transaction.atomic():
            funds = lock_funds(scope, [params.from_fund_id, params.to_fund_id])
            source, target = funds[params.from_fund_id], funds[params.to_fund_id]
            if source.society_id != target.society_id:
                raise Http404
            earlier = FundTransfer.objects.filter(society_id=source.society_id, idempotency_key=key).first()
            if earlier:
                if earlier.request_hash != digest:
                    raise Conflict(Constants.key_reused)
                return success_response(self.data_repeat, self._data(earlier))
            on = past_date(source.society, params.transfer_date, "transfer_date")
            require_held(source, params.amount, on)
            transfer = FundTransfer.objects.create(
                society=source.society,
                from_fund=source,
                to_fund=target,
                amount=params.amount,
                transfer_date=on,
                reason=params.reason,
                idempotency_key=key,
                request_hash=digest,
                created_by=actor,
            )
            for fund, amount in ((source, -params.amount), (target, params.amount)):
                post(fund, amount, LedgerEntry.Type.TRANSFER, on, actor, params.reason, transfer=transfer)
            record_audit(
                action="funds_transferred",
                entity=transfer,
                actor=actor,
                organization_id=transfer.organization_id,
                society_id=transfer.society_id,
                new_values={"from_fund_id": source.pk, "to_fund_id": target.pk, "amount": params.amount},
            )
        return success_response(self.data_create, self._data(transfer), status.HTTP_201_CREATED)

    @staticmethod
    def _digest(params: TransferRequest) -> str:
        """Of what the client sent, so a retry the next day still matches."""
        sent = [
            params.from_fund_id,
            params.to_fund_id,
            f"{params.amount:.2f}",
            params.reason,
            str(params.transfer_date),
        ]
        return hashlib.sha256(json.dumps(sent).encode()).hexdigest()

    @staticmethod
    def _data(transfer: FundTransfer) -> dict:
        rows = list(FundTransfer.objects.filter(pk=transfer.pk).values(*TRANSFER_COLUMNS))
        data = money_rows(rows, TRANSFER_COLUMNS)[0]
        # The two original entries; reversals are separate ledger entries.
        data["entries"] = entry_rows(transfer.entries.filter(reverses__isnull=True).order_by("pk"))
        return data
