from django.urls import path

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
]
