from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from smly_apps.common.health import HealthController

urlpatterns = [
    path("health/", HealthController.get, name="health"),
    path("api/v1/auth/", include("smly_apps.accounts.urls")),
    path("api/v1/super-admin/", include("smly_apps.organizations.urls.super_admin")),
    path("api/v1/societies/", include("smly_apps.organizations.urls.societies")),
    path("api/v1/system/", include("smly_apps.access.urls")),
    path("api/v1/system/", include("smly_apps.system.urls")),
    path("api/v1/super-admin/", include("smly_apps.system.super_admin_urls")),
    path("api/v1/units/", include("smly_apps.units.urls")),
    path("api/v1/units/", include("smly_apps.residents.unit_urls")),
    path("api/v1/users/", include("smly_apps.residents.urls")),
    path("api/v1/users/", include("smly_apps.staff.urls")),
    path("api/v1/users/", include("smly_apps.accounts.users_urls")),
    path("api/v1/societies/", include("smly_apps.staff.society_urls")),
    path("api/v1/finance/", include("smly_apps.finance.urls")),
    path("api/v1/maintenance/", include("smly_apps.maintenance.urls")),
    path("api/v1/payments/", include("smly_apps.payments.urls")),
    path("api/v1/finance/reconciliation/", include("smly_apps.payments.reconciliation_urls")),
    path("api/v1/security/", include("smly_apps.security.urls")),
    path("api/v1/visitors/", include("smly_apps.visitors.urls")),
    path("api/v1/service-providers/", include("smly_apps.service_providers.urls")),
    path("api/v1/complaints/", include("smly_apps.complaints.urls")),
    path("api/v1/work-orders/", include("smly_apps.work_orders.urls")),
    path("api/v1/community/", include("smly_apps.community.urls")),
    path("api/v1/documents/", include("smly_apps.documents.urls")),
    path("api/v1/amenities/", include("smly_apps.amenities.urls")),
    path("api/v1/parking/", include("smly_apps.parking.urls")),
    path("api/v1/assets/", include("smly_apps.assets.urls")),
    path("api/v1/directory/", include("smly_apps.directory.urls")),
    path("api/v1/attendance/", include("smly_apps.attendance.urls")),
    path("api/v1/meetings/", include("smly_apps.meetings.urls")),
    path("api/v1/chat/", include("smly_apps.chat.urls")),
    path("api/v1/reports/", include("smly_apps.reports.urls")),
    path("api/v1/societies/", include("smly_apps.reports.society_urls")),
    path("api/v1/super-admin/", include("smly_apps.reports.super_admin_urls")),
    path("api/v1/notifications/", include("smly_apps.notifications.urls")),
    path("api/v1/gate-operations/", include("smly_apps.gate_operations.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/schema/swagger-ui/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]

if settings.ADMIN_ENABLED:
    urlpatterns.append(path("admin/", admin.site.urls))

handler404 = "smly_apps.common.exceptions.not_found_handler"
handler500 = "smly_apps.common.exceptions.server_error_handler"
