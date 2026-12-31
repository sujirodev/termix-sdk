from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

import pytest

from termix_sdk import (
    AsyncTermixClient,
    NotFoundError,
    TermixClient,
    TermixError,
    UnsupportedOperationError,
)
from termix_sdk._client_options import ClientOptions
from termix_sdk._versioning import parse_version
from termix_sdk.operations import OPERATIONS, SUPPORTED_VERSIONS, Operation

from .http_client_mock import MockAsyncHTTPClient, MockHTTPClient

BASE_URL = "http://localhost:8080"


def _client(mock: MockHTTPClient, version: str | None = None) -> TermixClient:
    return TermixClient(
        base_url=BASE_URL, api_key="tmx_test", server_version=version, _http_client=mock
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("26.12.2", (26, 12, 2)),
        ("v27.1.0-beta.2", (27, 1, 0)),
        ("release-2.9.2-tag", (2, 9, 2)),
        ("2.9", (2, 9, 0)),
        ("unknown", None),
    ],
)
def test_parse_version(text: str, expected: tuple[int, int, int] | None):
    assert parse_version(text) == expected


def _required_args(method: object) -> dict[str, object]:
    args: dict[str, object] = {}
    for name, param in inspect.signature(method).parameters.items():  # type: ignore[arg-type]
        if param.kind is param.POSITIONAL_OR_KEYWORD:
            args[name] = f"<{name}>"
        elif param.kind is param.KEYWORD_ONLY and param.default is param.empty:
            args[name] = b"x"
    return args


@pytest.mark.parametrize("version", SUPPORTED_VERSIONS)
def test_every_method_uses_its_route_on_every_release(version: str):
    for (module, method_name), op in OPERATIONS.items():
        mock = MockHTTPClient()
        mock.queue_response(status_code=200, body=None)
        method = getattr(getattr(_client(mock, version), module), method_name)
        args = _required_args(method)
        route = op.route_for(version)
        if route is None:
            with pytest.raises(UnsupportedOperationError, match="not available on|needs") as error:
                result = method(**args)
                list(result)  # SSE methods only send once iterated
            assert mock.requests == []
            assert "Termix" in str(error.value)
            continue

        result = method(**args)
        if inspect.isgenerator(result):
            list(result)
        path = re.sub(r"\{(\w+)\}", lambda m: str(args[m[1]]), route.path)
        assert mock.requests[0].method == route.http_method, (module, method_name)
        assert mock.requests[0].url == BASE_URL + path, (module, method_name)


def test_newer_and_older_servers_than_the_table_get_the_closest_release():
    op = OPERATIONS["hosts", "clear_command_history"]
    assert op.route_for("99.0.0") == op.routes[-1]
    assert op.route_for(None) == op.routes[-1]
    assert op.route_for("2.7.0") == op.routes[0]


def test_version_is_asked_once_and_only_when_it_matters(mock_http_client: MockHTTPClient):
    client = _client(mock_http_client)
    mock_http_client.queue_response(body={"status": "ok"})
    client.system.health()
    assert len(mock_http_client.requests) == 1

    mock_http_client.queue_response(body={"localVersion": "2.9.2"})
    mock_http_client.queue_response(body={})
    mock_http_client.queue_response(body={})
    client.metrics.list_statuses()
    client.metrics.list_statuses()
    assert [r.url.removeprefix(BASE_URL) for r in mock_http_client.requests[1:]] == [
        "/version",
        "/host/status",
        "/host/status",
    ]
    assert mock_http_client.requests[1].params == {"checkRemote": "false"}


def test_a_server_that_hides_its_version_is_taken_for_the_newest(mock_http_client: MockHTTPClient):
    client = _client(mock_http_client)
    mock_http_client.queue_response(status_code=404, body={"error": "Local Version Not Set"})
    mock_http_client.queue_response(body={})
    client.metrics.list_statuses()
    assert mock_http_client.requests[-1].url == BASE_URL + "/host/status"


async def test_async_client_detects_the_version(mock_async_http_client: MockAsyncHTTPClient):
    client = AsyncTermixClient(
        base_url=BASE_URL, api_key="tmx_test", _http_client=mock_async_http_client
    )
    mock_async_http_client.queue_response(body={"localVersion": "26.12.2"})
    assert await client.supports("snippets", "list")
    assert not await client.supports("sync", "pull")
    with pytest.raises(UnsupportedOperationError):
        await client.sync.pull("hosts")
    assert len(mock_async_http_client.requests) == 1


def test_supports_is_false_for_a_removed_operation(mock_http_client: MockHTTPClient):
    assert _client(mock_http_client, "2.8.0").supports("sync", "pull")
    assert not _client(mock_http_client, "2.9.0").supports("sync", "pull")


def test_the_error_names_the_release_and_the_alternative(mock_http_client: MockHTTPClient):
    with pytest.raises(UnsupportedOperationError) as caught:
        _client(mock_http_client, "26.12.2").user_admin.disable_user_totp()
    assert caught.value.operation == "user_admin.disable_user_totp"
    assert caught.value.server_version == "26.12.2"
    assert "removed it in 2.9.0" in str(caught.value)
    assert "client.users.reset_user_second_factors()" in str(caught.value)


def test_an_operation_newer_than_the_server_asks_for_an_update(
    mock_http_client: MockHTTPClient, monkeypatch: pytest.MonkeyPatch
):
    from termix_sdk import operations
    from termix_sdk._versioning import Route, resolve_call

    op = Operation(
        "x", "y", "GET", "/y", False, False, True, (Route("26.10.0", None, "GET", "/y"),)
    )
    monkeypatch.setattr(operations, "OPERATIONS", {("x", "y"): op})
    with pytest.raises(UnsupportedOperationError, match=r"needs Termix 26\.10\.0 or newer.*Update"):
        resolve_call("x.y", "2.9.2", {}, None, None)


def test_renamed_field(mock_http_client: MockHTTPClient):
    mock_http_client.queue_response(body={})
    _client(mock_http_client, "26.12.2").users.link_oidc_to_password(
        oidcUserId="a", targetUsername="b"
    )
    assert mock_http_client.requests[0].json == {"externalUserId": "a", "targetUsername": "b"}


def test_a_field_the_new_route_would_ignore_is_refused(mock_http_client: MockHTTPClient):
    client = _client(mock_http_client, "26.12.2")
    with pytest.raises(UnsupportedOperationError, match="durationHours"):
        client.rbac.share_snippet("1", targetType="user", targetUserId="u", durationHours=1)
    assert mock_http_client.requests == []


def test_wrapped_response_is_unwrapped(mock_http_client: MockHTTPClient):
    mock_http_client.queue_response(body={"providers": [{"id": 1, "name": "x"}]})
    providers = _client(mock_http_client, "26.12.2").sso.list_providers_admin()
    assert [p.to_dict()["name"] for p in providers] == ["x"]


def test_absent_plugin_is_explained(mock_http_client: MockHTTPClient):
    mock_http_client.queue_response(
        status_code=404, body={"error": "This feature is not available"}
    )
    with pytest.raises(NotFoundError, match="plugin that serves it is not installed"):
        _client(mock_http_client, "26.12.2").fleets.list()


def test_server_version_must_be_a_version():
    with pytest.raises(ValueError, match="server_version"):
        ClientOptions(base_url=BASE_URL, api_key="x", server_version="latest")


def test_new_operations_mask_secrets_with_ordinary_names():
    mock = MockHTTPClient()
    mock.queue_response(status_code=200, body={"name": "phone", "config": "PrivateKey = abc"})
    result = _client(mock, SUPPORTED_VERSIONS[-1]).wireguard.get_client_config("1", "wg0", "phone")
    assert result.config == "PrivateKey = abc"
    assert result.to_dict(redact=True) == {"name": "phone", "config": "<redacted>"}
    assert "abc" not in repr(result)


# "client.sync.get_info(), list_changes() and push_changes()"
HINT_CALL_RE = r"client\.(\w+)((?:\.\w+\(\))?(?:(?:,| and) \w+\(\))*)"


def test_hints_only_name_methods_that_exist_on_that_release():
    config = Path(__file__).parents[1] / "tools" / "sdk-gen" / "config" / "route-moves.json"
    hints = json.loads(config.read_text(encoding="utf-8"))["hints"]
    client = _client(MockHTTPClient(), SUPPORTED_VERSIONS[-1])
    for name, text in hints.items():
        for module, methods in re.findall(HINT_CALL_RE, text):
            if module == "request":
                continue
            assert hasattr(client, module), (name, module)
            for method in re.findall(r"(\w+)\(\)", methods):
                assert client.supports(module, method), (name, module, method)


def test_error_text_can_come_from_message(mock_http_client: MockHTTPClient):
    mock_http_client.queue_response(
        status_code=409,
        body={"status": "host_key_changed", "message": "This host's key is not trusted yet."},
    )
    with pytest.raises(TermixError, match="key is not trusted yet"):
        _client(mock_http_client, "26.12.2").file_manager.connect(hostId=1)


def test_raw_upload_sends_the_bytes_as_the_body(mock_http_client: MockHTTPClient):
    mock_http_client.queue_response(body={"token": "t"})
    _client(mock_http_client, "26.12.2").plugins.upload(content=b"tmxplug")
    sent = mock_http_client.requests[0]
    assert sent.raw_body == b"tmxplug"
    assert sent.headers["Content-Type"] == "application/octet-stream"
    assert sent.json is None
