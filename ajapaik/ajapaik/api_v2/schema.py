from collections.abc import Callable
from typing import Any

from drf_spectacular.authentication import SessionScheme

Endpoint = tuple[str, str, str, Callable[..., Any]]


class V2SessionScheme(SessionScheme):
    """Documents ``V2SessionAuthentication`` as the standard cookie session scheme.

    Registered on import; settings load this module through ``PREPROCESSING_HOOKS``.
    """

    target_class = "ajapaik.ajapaik.api_v2.base.V2SessionAuthentication"


def only_v2_endpoints(endpoints: list[Endpoint], **kwargs: Any) -> list[Endpoint]:
    """drf-spectacular preprocessing hook: document only /api/v2/ endpoints."""
    return [endpoint for endpoint in endpoints if endpoint[0].startswith("/api/v2/")]
