from django.urls import path

from smly_apps.finance.controllers.books import (
    AttachmentController,
    ExpenseCategoryController,
    ExpenseController,
    IncomeController,
    ReportController,
)
from smly_apps.finance.controllers.finance import FundController, LedgerController

urlpatterns = [
    path("funds/", FundController.collection),
    path("funds/<int:fund_id>/", FundController.detail),
    path("funds/<int:fund_id>/transactions/", FundController.transactions),
    path("funds/<int:fund_id>/opening-balance/", FundController.opening_balance),
    path("fund-transfers/", LedgerController.transfer),
    path("ledger/", LedgerController.collection),
    path("ledger/<int:entry_id>/", LedgerController.detail),
    path("ledger/<int:entry_id>/reverse/", LedgerController.reverse),
    path("income/", IncomeController.collection),
    path("income/<int:income_id>/", IncomeController.detail),
    path("income/<int:income_id>/cancel/", IncomeController.cancel),
    path("expense-categories/", ExpenseCategoryController.collection),
    path("expense-categories/<int:category_id>/", ExpenseCategoryController.detail),
    path("expenses/", ExpenseController.collection),
    path("expenses/<int:expense_id>/", ExpenseController.detail),
    path("expenses/<int:expense_id>/submit/", ExpenseController.submit),
    path("expenses/<int:expense_id>/approve/", ExpenseController.approve),
    path("expenses/<int:expense_id>/reject/", ExpenseController.reject),
    path("expenses/<int:expense_id>/attachments/", AttachmentController.add),
    path("expenses/<int:expense_id>/attachments/<int:file_id>/", AttachmentController.detail),
    path("expense-files/<str:token>/", AttachmentController.download),
    path("dashboard/", ReportController.dashboard),
    path("cash-flow/", ReportController.cash_flow),
    path("balance-sheet/", ReportController.balance_sheet),
]
