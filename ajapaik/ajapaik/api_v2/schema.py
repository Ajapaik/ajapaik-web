from collections.abc import Callable
from typing import Any

Endpoint = tuple[str, str, str, Callable[..., Any]]


def only_v2_endpoints(endpoints: list[Endpoint], **kwargs: Any) -> list[Endpoint]:
    """drf-spectacular preprocessing hook: document only /api/v2/ endpoints."""
    return [endpoint for endpoint in endpoints if endpoint[0].startswith("/api/v2/")]
