from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.community.access import CanRead
from smly_apps.community.models import Post
from smly_apps.community.serializers.request import posts as request_of
from smly_apps.community.serializers.response import schema
from smly_apps.community.views.files import PostFileView
from smly_apps.community.views.polls import PollView
from smly_apps.community.views.posts import PostView
from smly_apps.community.views.replies import ReplyView

TAGS = ["community"]
CanManage = has_permission(Perm.community_manage)

SORT = {"createdAt": "created_at"}
EVENT_SORT = {**SORT, "startsAt": "starts_at"}
FILTERS = {"societyId": "society_id__exact"}
AnnouncementList = get_all_serializer(
    "AnnouncementListSerializer", SORT, {**FILTERS, "pinned": "pinned__exact"}
)
NoticeList = get_all_serializer("NoticeListSerializer", SORT, FILTERS)
EventList = get_all_serializer("CommunityEventListSerializer", EVENT_SORT, FILTERS)
ReplyList = get_all_serializer("CommunityReplyListSerializer")

PostResponse = envelope("CommunityPost", schema.CommunityPostData())
PostListResponse = envelope("CommunityPostList", page_of("CommunityPost", schema.CommunityPostData))
ReplyListResponse = envelope(
    "CommunityReplyList",
    type(
        "CommunityReplyPage",
        (type(page_of("CommunityReply", schema.EventReplyData)),),
        {"comingFlats": serializers.IntegerField(), "people": serializers.IntegerField()},
    )(),
)
FileResponseBody = envelope("CommunityFile", schema.CommunityFileData())
LinkResponse = envelope("CommunityFileLink")
MessageResponse = envelope("CommunityMessage")


KEY_HEADER = OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=False)


def _write(request, response, status_code: int = 200, method: str = "POST", parameters: tuple = ()):
    return extend_schema(
        methods=[method], request=request, parameters=list(parameters),
        responses=SwaggerPage.response(response=response, status_code=status_code), tags=TAGS,
    )


class PostController:
    """The same endpoints for each kind of post; only the fields differ."""

    def __init__(
        self, kind: str, listing: type, create: type, update: type, sort: dict, filters: dict
    ) -> None:
        name = f"community_{kind}s_list"

        @SerializerValidations(serializer=listing).validate
        def get_all(request: Request) -> Response:
            return PostView(kind).get_all_extract(request.params, request.scope, request.user)

        @SerializerValidations(serializer=create).validate
        def add(request: Request) -> Response:
            key = request.headers.get("Idempotency-Key", "")
            return PostView(kind).create_extract(request.params, key, request.scope, request.user)

        @SerializerValidations(serializer=update).validate
        def change(request: Request, post_id: int) -> Response:
            return PostView(kind).update_extract(request.params.changes, request.scope, request.user, post_id)

        @SerializerValidations(serializer=request_of.CommunityFileSerializer).validate
        def attach(request: Request, post_id: int) -> Response:
            return PostFileView().add_extract(request.params.file, request.scope, request.user, kind, post_id)

        @extend_schema(
            methods=["GET"], operation_id=name,
            parameters=SwaggerPage.get_all_parameters(tuple(sort), tuple(filters)),
            responses=PostListResponse, tags=TAGS,
        )
        @_write(create, PostResponse, 201, parameters=(KEY_HEADER,))
        @api_view(["GET", "POST"])
        @permission_classes([by_method(GET=CanRead, POST=CanManage)])
        def collection(request: Request) -> Response:
            return add(request) if request.method == "POST" else get_all(request)

        @extend_schema(methods=["GET"], responses=PostResponse, tags=TAGS)
        @_write(update, PostResponse, method="PATCH")
        @extend_schema(methods=["DELETE"], responses=PostResponse, tags=TAGS)
        @api_view(["GET", "PATCH", "DELETE"])
        @permission_classes([by_method(GET=CanRead, PATCH=CanManage, DELETE=CanManage)])
        def detail(request: Request, post_id: int) -> Response:
            if request.method == "PATCH":
                return change(request, post_id=post_id)
            if request.method == "DELETE":
                return PostView(kind).remove_extract(request.scope, request.user, post_id)
            return PostView(kind).get_extract(request.scope, request.user, post_id)

        @extend_schema(
            request={"multipart/form-data": request_of.CommunityFileSerializer},
            responses=SwaggerPage.response(response=FileResponseBody, status_code=201),
            tags=TAGS,
        )
        @api_view(["POST"])
        @parser_classes([MultiPartParser])
        @permission_classes([CanManage])
        def upload(request: Request, post_id: int) -> Response:
            return attach(request, post_id=post_id)

        @extend_schema(methods=["GET"], responses=LinkResponse, tags=TAGS)
        @extend_schema(methods=["DELETE"], responses=MessageResponse, tags=TAGS)
        @api_view(["GET", "DELETE"])
        @permission_classes([by_method(GET=CanRead, DELETE=CanManage)])
        def file(request: Request, post_id: int, file_id: int) -> Response:
            view = PostFileView()
            if request.method == "DELETE":
                return view.remove_extract(request.scope, request.user, kind, post_id, file_id)
            return view.link_extract(request.scope, request.user, kind, post_id, file_id)

        self.collection, self.detail, self.upload, self.file = collection, detail, upload, file


announcements = PostController(
    Post.Kind.ANNOUNCEMENT.value, AnnouncementList, request_of.CreateAnnouncementSerializer,
    request_of.UpdateAnnouncementSerializer, SORT, {**FILTERS, "pinned": "pinned__exact"},
)
notices = PostController(
    Post.Kind.NOTICE.value, NoticeList, request_of.CreateNoticeSerializer,
    request_of.UpdateNoticeSerializer, SORT, FILTERS,
)
events = PostController(
    Post.Kind.EVENT.value, EventList, request_of.CreateEventSerializer,
    request_of.UpdateEventSerializer, EVENT_SORT, FILTERS,
)


@SerializerValidations(serializer=request_of.EventReplySerializer).validate
def _reply(request: Request, post_id: int) -> Response:
    return ReplyView().reply_extract(request.params, request.scope, request.user, post_id)


@SerializerValidations(serializer=ReplyList).validate
def _replies(request: Request, post_id: int) -> Response:
    return ReplyView().get_all_extract(request.params, request.scope, post_id)


class ReplyController:
    @_write(request_of.EventReplySerializer, PostResponse)
    @api_view(["POST"])
    @permission_classes([CanRead])
    def reply(request: Request, post_id: int) -> Response:
        return _reply(request, post_id=post_id)

    @extend_schema(
        methods=["GET"], operation_id="community_event_replies_list",
        parameters=SwaggerPage.get_all_parameters(), responses=ReplyListResponse, tags=TAGS,
    )
    @api_view(["GET"])
    @permission_classes([CanManage])
    def replies(request: Request, post_id: int) -> Response:
        return _replies(request, post_id=post_id)


PollList = get_all_serializer("PollListSerializer", {**SORT, "closesAt": "closes_at"}, FILTERS)
PollResponse = envelope("CommunityPoll", schema.PollData())
PollListResponse = envelope("CommunityPollList", page_of("CommunityPoll", schema.PollData))
PollResultsResponse = envelope("CommunityPollResults", schema.PollResultsData())


@SerializerValidations(serializer=PollList).validate
def _polls(request: Request) -> Response:
    return PollView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.CreatePollSerializer).validate
def _create_poll(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return PollView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=request_of.PollVoteSerializer).validate
def _vote(request: Request, poll_id: int) -> Response:
    return PollView().vote_extract(request.params, request.scope, request.user, poll_id)


@SerializerValidations(serializer=request_of.PollReasonSerializer).validate
def _close(request: Request, poll_id: int) -> Response:
    return PollView().close_extract(request.params, request.scope, request.user, poll_id)


@SerializerValidations(serializer=request_of.PollReasonSerializer).validate
def _withdraw(request: Request, poll_id: int) -> Response:
    return PollView().withdraw_extract(request.params, request.scope, request.user, poll_id)


class PollController:
    @extend_schema(
        methods=["GET"], operation_id="community_polls_list",
        parameters=SwaggerPage.get_all_parameters(("createdAt", "closesAt"), tuple(FILTERS)),
        responses=PollListResponse, tags=TAGS,
    )
    @_write(request_of.CreatePollSerializer, PollResponse, 201, parameters=(KEY_HEADER,))
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanRead, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_poll(request) if request.method == "POST" else _polls(request)

    @extend_schema(methods=["GET"], responses=PollResponse, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([CanRead])
    def detail(request: Request, poll_id: int) -> Response:
        return PollView().get_extract(request.scope, request.user, poll_id)

    @extend_schema(methods=["GET"], responses=PollResultsResponse, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([CanRead])
    def results(request: Request, poll_id: int) -> Response:
        return PollView().results_extract(request.scope, request.user, poll_id)

    @_write(request_of.PollVoteSerializer, PollResponse)
    @api_view(["POST"])
    @permission_classes([CanRead])
    def vote(request: Request, poll_id: int) -> Response:
        return _vote(request, poll_id=poll_id)

    @_write(request_of.PollReasonSerializer, PollResponse)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def close(request: Request, poll_id: int) -> Response:
        return _close(request, poll_id=poll_id)

    @_write(request_of.PollReasonSerializer, PollResponse)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def withdraw(request: Request, poll_id: int) -> Response:
        return _withdraw(request, poll_id=poll_id)


class FileController:
    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY}, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([AllowAny])
    def download(request: Request, token: str):
        return PostFileView().download_extract(token)
