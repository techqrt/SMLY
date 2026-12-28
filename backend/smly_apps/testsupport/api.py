"""Endpoints that exist only in tests, built the way real modules will build them."""
from django.db import IntegrityError
from django.urls import path
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly.constants import Roles
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import apply_list_params, get_all_serializer, paginate
from smly_apps.common.permissions import has_role
from smly_apps.common.responses import success_response
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.testsupport.models import Note

NoteListSerializer = get_all_serializer(
    "NoteListSerializer", sort_fields={"title": "title"}, filter_fields={"title": "title"}
)
COLUMNS = {"id": "noteId", "title": "title", "society__id": "society.id", "society__name": "society.name"}


class NoteController:
    @api_view(["GET"])
    @permission_classes([has_role(Roles.society_admin, Roles.rwp_super_admin)])
    @SerializerValidations(serializer=NoteListSerializer).validate
    def get_all(request: Request) -> Response:
        queryset = apply_list_params(Note.objects.for_scope(request.scope), request.params, search_fields=("title",))
        rows, meta = paginate(queryset.values(*COLUMNS), request.params)
        data = map_rows(rows, COLUMNS, request.params.values)
        return success_response("Data fetched successfully", {"data": data, **meta})

    @api_view(["GET"])
    @permission_classes([has_role(Roles.society_admin, Roles.rwp_super_admin)])
    def get(request: Request, note_id: int) -> Response:
        note = Note.objects.for_scope(request.scope).filter(pk=note_id).values(*COLUMNS).first()
        if note is None:
            from django.http import Http404

            raise Http404
        return success_response("Data fetched successfully", map_rows([note], COLUMNS)[0])

    @api_view(["GET"])
    def undeclared(request: Request) -> Response:
        return success_response("must never be reached")

    @api_view(["GET"])
    @permission_classes([has_role(Roles.society_admin)])
    def conflict(request: Request) -> Response:
        raise IntegrityError("duplicate key value violates constraint secret_table_name")

    @api_view(["GET"])
    @permission_classes([has_role(Roles.society_admin)])
    def crash(request: Request) -> Response:
        raise RuntimeError("internal detail that must not leak")


urlpatterns = [
    path("notes/", NoteController.get_all),
    path("notes/<int:note_id>/", NoteController.get),
    path("undeclared/", NoteController.undeclared),
    path("conflict/", NoteController.conflict),
    path("crash/", NoteController.crash),
]

handler404 = "smly_apps.common.exceptions.not_found_handler"
