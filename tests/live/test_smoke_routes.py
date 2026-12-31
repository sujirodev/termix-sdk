"""Every operation's route, checked against the running Termix release.

`operations.py` says which route each operation uses on each release; this
sends a request to every one of them and fails on any the server doesn't
have. Ids are made up and bodies are empty, so a 400, 403 or "not found" from
the handler is the expected answer: it proves the route is there.

Those empty writes can still change settings, so it needs its own opt-in,
`TERMIX_PROBE_ROUTES=1`, and an instance nobody cares about. The file name
sorts it after the other smoke tests, which need the settings intact.
"""

from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from termix_sdk import TermixClient
from termix_sdk.operations import OPERATIONS, SUPPORTED_VERSIONS, Operation

from .conftest import BASE_URL

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("TERMIX_PROBE_ROUTES") != "1",
        reason="sends writes to every route: set TERMIX_PROBE_ROUTES=1 on a throwaway instance",
    ),
]

# Would end the probe's own session, wipe the instance, or never answer.
SKIPPED = re.compile(
    r"logout|delete-account|delete-user|restore|regenerate|revoke|reset|stream"
    r"|/database/import|initialize|session-timeout"
)

# 2.8's own nginx never forwards these to the backend that has them.
UNREACHABLE_ON_2_8 = {
    "metrics.clear_connections",
    "metrics.notify_host_deleted",
    "secret_sources.create",
    "secret_sources.delete",
    "secret_sources.list",
    "secret_sources.test",
    "secret_sources.update",
}


def test_server_is_a_release_the_sdk_knows(jwt_client: TermixClient) -> None:
    expected = os.environ.get("TERMIX_EXPECT_VERSION")
    version = jwt_client.server_version()
    assert version in SUPPORTED_VERSIONS
    assert expected is None or version == expected


def test_every_route_exists(jwt_client: TermixClient) -> None:
    version = jwt_client.server_version()
    headers = {"Authorization": f"Bearer {jwt_client._options.jwt}", "X-Electron-App": "true"}
    with httpx.Client(base_url=BASE_URL, headers=headers, timeout=20) as http:

        def missing(op: Operation) -> str | None:
            name = f"{op.module}.{op.method_name}"
            route = op.route_for(version)
            if route is None or SKIPPED.search(route.path):
                return None
            if version == "2.8.0" and name in UNREACHABLE_ON_2_8:
                return None
            path = re.sub(r"\{[^}]*\}", "999999", route.path)
            body = None if route.http_method == "GET" else {}
            try:
                response = http.request(route.http_method, path, json=body)
            except httpx.TransportError as exc:
                return f"{name}: {route.http_method} {route.path}: {exc!r}"
            html = "text/html" in response.headers.get("content-type", "")
            # Express answers an unknown route in HTML, and nginx serves the
            # web app (or its own error page) for a path it doesn't forward. A
            # redirect is nginx adding a slash.
            absent = html and not response.is_redirect
            if absent or "This feature is not available" in response.text:
                return (
                    f"{name}: {route.http_method} {route.path}: "
                    f"{response.status_code} {response.text[:80]!r}"
                )
            return None

        with ThreadPoolExecutor(4) as pool:
            problems = [p for p in pool.map(missing, OPERATIONS.values()) if p]
    assert not problems, "\n".join(problems)
