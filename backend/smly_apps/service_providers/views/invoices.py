"""Providers' invoices to the society. One invoice makes one expense; money moves when it is approved."""
import unicodedata
import uuid

from django.core.files.base import ContentFile
from django.db import transaction
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied

from smly.constants import Constants
from smly_apps.access.permission_registry import Perm
from smly_apps.accounts.models import User
from smly_apps.common.exceptions import Conflict
from smly_apps.common.files import (
    IMAGES,
    LINK_SECONDS,
    PDF,
    PNG,
    check_upload,
    download,
    make_token,
    read_token,
)
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope, build_scope
from smly_apps.finance.models import Expense, ExpenseAttachment
from smly_apps.finance.views.common import money_rows
from smly_apps.finance.views.expense import ExpenseView
from smly_apps.organizations.dates import past_date
from smly_apps.service_providers.models import ProviderInvoice, ServiceBooking
from smly_apps.service_providers.views.common import audit
from smly_apps.service_providers.views.providers import ProviderView
from smly_apps.units.views.common import lock_society

Status = ProviderInvoice.Status
SALT = "invoice-file"

COLUMNS = {
    "id": "invoiceId",
    "society_id": "societyId",
    "provider_id": "providerId",
    "provider__business_name": "businessName",
    "booking_id": "bookingId",
    "number": "number",
    "invoice_date": "invoiceDate",
    "amount": "amount",
    "description": "description",
    "status": "status",
    "expense_id": "expenseId",
    "expense__status": "expenseStatus",
    "created_at": "createdAt",
}


def _number_key(number: str) -> str:
    """So `INV 9`, `inv-9` and `INV9` are one number. Spaces, dashes and unseen characters do not count."""
    text = unicodedata.normalize("NFKC", number).casefold()
    return "".join(c for c in text if not (c.isspace() or c == "_" or unicodedata.category(c) in ("Pd", "Cf", "Cc")))


def _rows(ids: list, values: str = "") -> list:
    found = {r["id"]: r for r in ProviderInvoice.objects.filter(pk__in=ids).values(*COLUMNS, "file")}
    result = []
    for pk in ids:
        data = money_rows([{name: found[pk][name] for name in COLUMNS}], COLUMNS, values)[0]
        if not values:
            data["hasFile"] = bool(found[pk]["file"])
        result.append(data)
    return result


class InvoiceView:
    """`scope` is always narrowed to `provider.manage`."""

    data_get = "Data fetched successfully"
    data_create = "Invoice recorded"
    data_file = "File saved"
    data_link = "Link created"
    data_cancel = "Invoice cancelled"
    data_expense = "Draft expense created"

    def get_all_extract(self, params: GetAll, scope: TenantScope):
        queryset = apply_list_params(
            ProviderInvoice.objects.for_scope(scope).order_by("-invoice_date", "-pk"), params,
            search_fields=("number", "provider__business_name", "description"), date_field="invoice_date",
        )
        ids, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": _rows(ids, params.values), **meta})

    def get_extract(self, scope: TenantScope, invoice_id: int):
        self._find(scope, invoice_id)
        return success_response(self.data_get, _rows([invoice_id])[0])

    def create_extract(self, params, scope: TenantScope, actor):
        with transaction.atomic():
            provider = ProviderView.locked(scope, params.provider_id)
            if params.booking_id:
                booking = ServiceBooking.objects.filter(pk=params.booking_id, provider=provider).first()
                if booking is None:
                    raise Http404
                dropped = (ServiceBooking.Status.CANCELLED, ServiceBooking.Status.DECLINED)
                if booking.flat_id or booking.status in dropped:
                    raise Conflict(Constants.invoice_booking_refused)
            used = ProviderInvoice.objects.filter(provider=provider).exclude(status=Status.CANCELLED)
            if _number_key(params.number) in {_number_key(n) for n in used.values_list("number", flat=True)}:
                raise Conflict(Constants.invoice_number_used)
            values = vars(params).copy()
            del values["provider_id"]
            values["invoice_date"] = past_date(provider.society, params.invoice_date, "invoice_date")
            row = ProviderInvoice.objects.create(
                society=provider.society, provider=provider, created_by=actor, **values
            )
            audit("invoice_recorded", row, actor, {"number": row.number, "amount": row.amount})
        return success_response(self.data_create, _rows([row.pk])[0], status.HTTP_201_CREATED)

    def add_file_extract(self, upload, scope: TenantScope, actor, invoice_id: int):
        _, suffix, _ = check_upload(upload, (PDF, *IMAGES))
        with transaction.atomic():
            row = self._locked(scope, invoice_id)
            if row.file or row.status != Status.OPEN:
                raise Conflict(Constants.invoice_wrong_state)
            upload.name = f"{uuid.uuid4().hex}{suffix}"
            row.file = upload
            row.save()
            audit("invoice_file_added", row, actor, {"size": upload.size})
        return success_response(self.data_file, {"hasFile": True}, status.HTTP_201_CREATED)

    def link_extract(self, scope: TenantScope, user, invoice_id: int):
        row = self._find(scope, invoice_id)
        if not row.file:
            raise Http404
        token = make_token(SALT, {"invoice": row.pk, "user": user.pk})
        data = {"url": f"/api/v1/service-providers/invoice-files/{token}/", "expiresIn": LINK_SECONDS}
        return success_response(self.data_link, data)

    def download_extract(self, token: str):
        claim = read_token(SALT, token)
        user = User.objects.filter(pk=claim["user"], is_active=True).first()
        if user is None:
            raise Http404
        # Asked again: access may have ended since the link was made.
        scope = build_scope(user).restrict_to_permissions((Perm.provider_manage,))
        row = self._find(scope, claim["invoice"])
        suffix, kind = self._file_type(row)
        return download(row.file, f"invoice-{row.pk}.{suffix}", kind)

    def cancel_extract(self, scope: TenantScope, actor, invoice_id: int):
        with transaction.atomic():
            row = self._locked(scope, invoice_id)
            if row.status == Status.CANCELLED or self._live_expense(row):
                raise Conflict(Constants.invoice_wrong_state)
            row.status = Status.CANCELLED
            row.save()
            audit("invoice_cancelled", row, actor, {"number": row.number})
        return success_response(self.data_cancel, _rows([row.pk])[0])

    def expense_extract(self, params, scope: TenantScope, actor, invoice_id: int):
        society_id = self._find(scope, invoice_id).society_id
        finance = build_scope(actor).restrict_to_permissions((Perm.expense_create,))
        if society_id not in finance.society_ids:
            raise PermissionDenied(Constants.forbidden)
        with transaction.atomic():
            lock_society(scope, society_id)
            row = self._locked(scope, invoice_id)
            if row.status == Status.CANCELLED or self._live_expense(row):
                raise Conflict(Constants.invoice_wrong_state)
            expense = ExpenseView.add(finance, actor, society_id, {
                "category_id": params.category_id,
                "fund_id": params.fund_id,
                "amount": row.amount,
                "description": row.description,
                "expense_date": params.expense_date or row.invoice_date,
                "vendor": row.provider.business_name,
                "reference": row.number,
            })
            if row.file:
                self._attach(row, expense, actor)
            row.expense, row.status = expense, Status.EXPENSED
            row.save()
            audit("invoice_expensed", row, actor, {"expense_id": expense.pk})
        return success_response(self.data_expense, _rows([row.pk])[0], status.HTTP_201_CREATED)

    @staticmethod
    def _live_expense(row: ProviderInvoice) -> bool:
        """A rejected expense can be corrected and sent again, so only a cancelled one frees the invoice."""
        return row.expense_id is not None and row.expense.status != Expense.Status.CANCELLED

    @staticmethod
    def _file_type(row: ProviderInvoice) -> tuple:
        suffix = row.file.name.rsplit(".", 1)[-1]
        return suffix, {"pdf": PDF, "png": PNG}.get(suffix, "image/jpeg")

    def _attach(self, row: ProviderInvoice, expense: Expense, actor) -> None:
        """The approver sees the invoice on the expense itself."""
        suffix, kind = self._file_type(row)
        with row.file.open("rb") as stored:
            content = stored.read()
        ExpenseAttachment.objects.create(
            society=expense.society, expense=expense,
            file=ContentFile(content, name=f"{uuid.uuid4().hex}.{suffix}"),
            name=f"invoice-{row.pk}.{suffix}", content_type=kind, size=len(content), uploaded_by=actor,
        )

    @staticmethod
    def _find(scope: TenantScope, invoice_id: int) -> ProviderInvoice:
        row = ProviderInvoice.objects.for_scope(scope).filter(pk=invoice_id).first()
        if row is None:
            raise Http404
        return row

    def _locked(self, scope: TenantScope, invoice_id: int) -> ProviderInvoice:
        row = (
            ProviderInvoice.objects.for_scope(scope).select_for_update(of=("self",), no_key=True)
            .select_related("provider", "society__organization").filter(pk=invoice_id).first()
        )
        if row is None:
            raise Http404
        return row
