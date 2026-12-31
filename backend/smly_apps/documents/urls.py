"""Mounted at `api/v1/documents/`."""
from django.urls import path

from smly_apps.documents.controllers.documents import CategoryController, DocumentController

urlpatterns = [
    path("", DocumentController.collection),
    path("categories/", CategoryController.collection),
    path("categories/<int:category_id>/", CategoryController.detail),
    path("my-documents/", DocumentController.mine),
    path("document-files/<str:token>/", DocumentController.download),
    path("<int:document_id>/", DocumentController.detail),
    path("<int:document_id>/download/", DocumentController.link),
    path("<int:document_id>/restore/", DocumentController.restore),
]
