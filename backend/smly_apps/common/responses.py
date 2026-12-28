from rest_framework import status
from rest_framework.response import Response


def success_response(message: str, data: dict | list | None = None, status_code: int = status.HTTP_200_OK) -> Response:
    body = {"status": True, "message": message}
    if data is not None:
        body["data"] = data
    return Response(body, status=status_code)


def error_body(message: str, error: list) -> dict:
    return {"status": False, "message": message, "error": error}
