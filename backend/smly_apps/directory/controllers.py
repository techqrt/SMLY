from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.common.permissions import IsMember
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.directory import serializers as shapes
from smly_apps.directory.access import CanManageContacts
from smly_apps.directory.views import ContactView, DirectoryView

TAGS = ["directory"]
Directory = envelope("Directory", shapes.DirectoryData())
One = envelope("EmergencyContact", shapes.ContactData())


@SerializerValidations(serializer=shapes.DirectoryQuerySerializer).validate
def _directory(request: Request) -> Response:
    return DirectoryView().get_extract(request.scope, request.user, request.params["society_id"])


@SerializerValidations(serializer=shapes.ContactList).validate
def _list(request: Request) -> Response:
    return ContactView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.CreateContactSerializer).validate
def _create(request: Request) -> Response:
    return ContactView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.UpdateContactSerializer).validate
def _update(request: Request, contact_id: int) -> Response:
    return ContactView().update_extract(request.params.changes, request.scope, request.user, contact_id)


class DirectoryController:
    @extend_schema(parameters=[shapes.DirectoryQuerySerializer], responses=Directory, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([IsMember])
    def directory(request: Request) -> Response:
        return _directory(request)


class ContactController:
    @extend_schema(
        methods=["GET"], operation_id="directory_contacts_list",
        parameters=SwaggerPage.get_all_parameters(tuple(shapes.SORT), tuple(shapes.FILTERS)),
        responses=envelope("EmergencyContactList", page_of("EmergencyContact", shapes.ContactData)), tags=TAGS,
    )
    @extend_schema(methods=["POST"], request=shapes.CreateContactSerializer, responses=One, tags=TAGS)
    @api_view(["GET", "POST"])
    @permission_classes([CanManageContacts])
    def collection(request: Request) -> Response:
        return _create(request) if request.method == "POST" else _list(request)

    @extend_schema(methods=["PATCH"], request=shapes.UpdateContactSerializer, responses=One, tags=TAGS)
    @extend_schema(methods=["DELETE"], responses=One, tags=TAGS)
    @api_view(["PATCH", "DELETE"])
    @permission_classes([CanManageContacts])
    def detail(request: Request, contact_id: int) -> Response:
        if request.method == "DELETE":
            view = ContactView()
            return view.update_extract(
                {"is_active": False}, request.scope, request.user, contact_id, view.data_delete
            )
        return _update(request, contact_id=contact_id)
