from django.urls import path

from smly_apps.units.controllers import unit
from smly_apps.units.controllers.bulk_import import BulkImportController

urlpatterns = [path("bulk-import/", BulkImportController.bulk_import)]
for plural, (collection, detail) in (
    ("buildings", unit.buildings),
    ("wings", unit.wings),
    ("floors", unit.floors),
    ("flats", unit.flats),
):
    urlpatterns += [path(f"{plural}/", collection), path(f"{plural}/<int:unit_id>/", detail)]
