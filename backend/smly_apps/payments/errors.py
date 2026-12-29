from rest_framework import exceptions, status

from smly.constants import Constants


class NotConfigured(exceptions.APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = Constants.payments_not_set_up


class GatewayUnavailable(exceptions.APIException):
    """No usable answer: the request may or may not have been carried out."""

    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = Constants.gateway_unavailable


class GatewayRejected(exceptions.APIException):
    """Razorpay refused the request, so nothing was done."""

    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = Constants.gateway_rejected
