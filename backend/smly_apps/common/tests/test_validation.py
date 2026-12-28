from dataclasses import dataclass

from django.test import SimpleTestCase
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.test import APIRequestFactory

from smly_apps.common.responses import success_response
from smly_apps.common.serializer_validations import SerializerValidations


@dataclass
class CreateRequest:
    title: str
    user_id: int | None = None


class CreateSerializer(serializers.Serializer):
    title = serializers.CharField()
    user_id = serializers.IntegerField(required=False)

    def create(self, validated_data):
        return CreateRequest(**validated_data)


@api_view(["POST"])
@permission_classes([AllowAny])
@SerializerValidations(serializer=CreateSerializer).validate
def create(request):
    return success_response("ok", {"title": request.params.title, "userId": request.params.user_id})


class SerializerValidationTests(SimpleTestCase):
    def post(self, data, query: str = ""):
        return create(APIRequestFactory().post(f"/x/{query}", data, format="json"))

    def test_missing_field_is_400(self):
        response = self.post({})
        self.assertEqual(response.status_code, 400)
        self.assertIn("title", response.data["error"][0])

    def test_non_object_body_is_400(self):
        self.assertEqual(self.post([1, 2]).status_code, 400)

    def test_query_string_is_not_merged_into_body(self):
        self.assertEqual(self.post({}, "?title=sneaky").status_code, 400)

    def test_user_id_from_client_is_ignored(self):
        self.assertIsNone(self.post({"title": "a", "user_id": 99}).data["data"]["userId"])
