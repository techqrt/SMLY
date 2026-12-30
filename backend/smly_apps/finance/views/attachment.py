"""Bill photos and PDFs: checked by content, stored privately, opened through a short-lived link."""
import uuid

from django.db import transaction
from django.http import FileResponse, Http404
from rest_framework import status
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.accounts.models import User
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.files import IMAGES, LINK_SECONDS, PDF, check_upload, download, make_token, read_token
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope, build_scope
from smly_apps.finance.access import visible_expenses
from smly_apps.finance.models import Expense, ExpenseAttachment
from smly_apps.finance.views.expense import lock_expense

MAX_FILES = 5
SALT = "expense-file"
LOCKED = (Expense.Status.APPROVED, Expense.Status.CANCELLED)


class AttachmentView:
    data_add = "File attached"
    data_remove = "File removed"
    data_link = "Link created"

    def add_extract(self, upload, scope: TenantScope, actor, expense_id: int) -> Response:
        kind, suffix, name = check_upload(upload, (PDF, *IMAGES))
        with transaction.atomic():
            expense = self._open(scope, expense_id)
            if expense.attachments.count() >= MAX_FILES:
                raise Conflict(Constants.attachment_limit)
            upload.name = f"{uuid.uuid4().hex}{suffix}"
            row = ExpenseAttachment.objects.create(
                society=expense.society, expense=expense, file=upload, name=name, content_type=kind,
                size=upload.size, uploaded_by=actor,
            )
            self._audit("expense_file_added", row, actor)
        data = {"fileId": row.pk, "name": row.name, "contentType": row.content_type, "size": row.size}
        return success_response(self.data_add, data, status.HTTP_201_CREATED)

    def remove_extract(self, scope: TenantScope, actor, expense_id: int, file_id: int) -> Response:
        with transaction.atomic():
            expense = self._open(scope, expense_id)
            if expense.status == Expense.Status.SUBMITTED:
                raise Conflict(Constants.attachment_submitted)
            row = expense.attachments.filter(pk=file_id).first()
            if row is None:
                raise Http404
            self._audit("expense_file_removed", row, actor)
            stored = row.file
            row.delete()
            # Only once the record is gone for good.
            transaction.on_commit(lambda: stored.delete(save=False))
        return success_response(self.data_remove)

    def link_extract(self, scope: TenantScope, user, expense_id: int, file_id: int) -> Response:
        row = self._visible(scope, user, file_id)
        if row.expense_id != expense_id:
            raise Http404
        token = make_token(SALT, {"file": row.pk, "user": user.pk})
        data = {"url": f"/api/v1/finance/expense-files/{token}/", "expiresIn": LINK_SECONDS}
        return success_response(self.data_link, data)

    def download_extract(self, token: str) -> FileResponse:
        claim = read_token(SALT, token)
        user = User.objects.filter(pk=claim["user"], is_active=True).first()
        if user is None:
            raise Http404
        # Asked again: access may have ended since the link was made.
        row = self._visible(build_scope(user), user, claim["file"])
        return download(row.file, row.name, row.content_type)

    @staticmethod
    def _visible(scope: TenantScope, user, file_id: int) -> ExpenseAttachment:
        row = ExpenseAttachment.objects.filter(
            pk=file_id, expense__in=visible_expenses(scope, user)
        ).first()
        if row is None:
            raise Http404
        return row

    @staticmethod
    def _open(scope: TenantScope, expense_id: int) -> Expense:
        expense = lock_expense(scope, expense_id)
        if expense.status in LOCKED:
            raise Conflict(Constants.attachment_locked)
        return expense

    @staticmethod
    def _audit(action: str, row: ExpenseAttachment, actor) -> None:
        record_audit(
            action=action, entity=row, actor=actor,
            new_values={"expense_id": row.expense_id, "name": row.name, "size": row.size},
            organization_id=row.organization_id, society_id=row.society_id,
        )
