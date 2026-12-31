"""Which route an operation uses on which Termix release.

Termix moves routes between releases (2.9 turned most features into plugins
under `/plugin-api/<id>`). The generated `operations.py` records every move;
this module picks the right one for the server at hand, so a method such as
`client.metrics.get_status()` works the same on all of them.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ._error import UnsupportedOperationError

Version = tuple[int, int, int]


def parse_version(text: str) -> Version | None:
    """`"26.12.2"`, `"v27.1.0-beta.2"` and `"release-2.9.2-tag"` all work."""
    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text)
    return (int(match[1]), int(match[2]), int(match[3] or 0)) if match else None


@dataclass(frozen=True)
class Route:
    """An operation's endpoint from release `since` up to, not including,
    `until` (`None`: still current in the newest release the SDK knows).
    """

    since: str
    until: str | None
    http_method: str
    path: str
    rename: Mapping[str, str] = field(default_factory=dict)
    unsupported_params: tuple[str, ...] = ()
    # The key a later release wraps the 2.8 response in, if it does.
    unwrap: str | None = None


def route_for(routes: tuple[Route, ...], version: str | None) -> Route | None:
    """The route `version` serves, or `None` if it has none.

    A version that is missing or can't be parsed counts as the newest, and
    one older than the first known release as that first release.
    """
    parsed = parse_version(version) if version else None
    if parsed is None:
        return routes[-1] if routes[-1].until is None else None
    first = parse_version(routes[0].since)
    if first is not None and parsed < first and routes[0].since == BASELINE:
        return routes[0]
    for route in routes:
        since = parse_version(route.since)
        until = parse_version(route.until) if route.until else None
        if since is not None and since <= parsed and (until is None or parsed < until):
            return route
    return None


@dataclass(frozen=True)
class ResolvedCall:
    http_method: str
    path: str
    moved: bool
    query: Mapping[str, Any] | None
    json_body: Any | None
    unwrap: str | None


# The release spec/termix-openapi.json describes, and the oldest supported.
BASELINE = "2.8.0"


def resolve_call(
    operation: str,
    version: str | None,
    path_args: Mapping[str, str],
    query: Mapping[str, Any] | None,
    json_body: Any | None,
) -> ResolvedCall:
    from .operations import OPERATIONS

    module, method_name = operation.split(".")
    op = OPERATIONS[module, method_name]
    route = route_for(op.routes, version)
    if route is None:
        raise UnsupportedOperationError(
            _unsupported_message(operation, op.routes, version, op.hint),
            operation=operation,
            server_version=version,
        )

    sent = {*(query or {}), *(json_body if isinstance(json_body, dict) else {})}
    refused = sorted(sent.intersection(route.unsupported_params))
    if refused:
        raise UnsupportedOperationError(
            f"{operation}() can't take {', '.join(refused)} on Termix "
            f"{version or 'this release'}. {op.hint}".rstrip(),
            operation=operation,
            server_version=version,
        )

    if route.rename:
        query = _renamed(query, route.rename)
        json_body = _renamed(json_body, route.rename)
    path = route.path
    for name, value in path_args.items():
        path = path.replace("{" + name + "}", str(value))
    return ResolvedCall(
        route.http_method, path, route.since != BASELINE, query, json_body, route.unwrap
    )


def _renamed(values: Any, names: Mapping[str, str]) -> Any:
    if not isinstance(values, dict):
        return values
    return {names.get(key, key): value for key, value in values.items()}


def _unsupported_message(
    operation: str, routes: tuple[Route, ...], version: str | None, hint: str
) -> str:
    parsed = parse_version(version) if version else None
    first = parse_version(routes[0].since)
    if parsed is not None and first is not None and parsed < first:
        return (
            f"{operation}() needs Termix {routes[0].since} or newer, and this "
            f"server runs {version}. Update Termix to use it."
        )
    return (
        f"{operation}() is not available on Termix {version or 'this release'}: "
        f"Termix removed it in {routes[-1].until}. {hint}".rstrip()
    )
