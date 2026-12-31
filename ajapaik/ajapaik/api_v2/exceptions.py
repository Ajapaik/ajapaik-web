from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.exceptions import APIException


class Conflict(APIException):
    """The request conflicts with existing data, for example a duplicate submission."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = _("This conflicts with existing data.")
    default_code = "conflict"


class ExternalServiceUnavailable(APIException):
    """A service the request depends on, such as Wikidata, did not respond."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = _("An external service is not available. Please try again later.")
    default_code = "external_service_unavailable"
