"""Gate and bootstrap for the live smoke suite.

Everything under `tests/live/` talks to a real Termix instance, so the
whole directory is skipped unless `TERMIX_LIVE=1` and `TERMIX_BASE_URL`
are set — `uv run pytest` keeps running only the mocked suites by
default. See CONTRIBUTING.md, "Live smoke", for how to run it.
"""

from __future__ import annotations

import os
import secrets
import time
from collections.abc import Iterator
from typing import Any

import pytest

from termix_sdk import (
    AsyncTermixClient,
    NotFoundError,
    PendingTOTP,
    TermixClient,
    TermixError,
    UnsupportedOperationError,
)
from termix_sdk._versioning import parse_version
from termix_sdk.operations import OPERATIONS

BASE_URL = os.environ.get("TERMIX_BASE_URL", "")
PASSWORD = os.environ.get("TERMIX_LIVE_PASSWORD", "")
USERNAME = os.environ.get("TERMIX_LIVE_USER", "ci")

if os.environ.get("TERMIX_LIVE") != "1" or not BASE_URL:
    pytest.skip(
        "live smoke: set TERMIX_LIVE=1 and TERMIX_BASE_URL to run this suite",
        allow_module_level=True,
    )

HEALTH_TIMEOUT_SECONDS = 60
HEALTH_INTERVAL_SECONDS = 2.0


@pytest.fixture(autouse=True)
def _no_real_sleeping() -> None:
    """Override `tests/conftest.py`'s autouse fixture of the same name.

    That one neuters `time.sleep`/`asyncio.sleep` inside `_http_client`
    so the mocked suites don't pay the retry backoff. Against a real
    server the backoff is the point — without this override the SDK would
    burn its two retries instantly on a Termix that is merely slow.
    """
    return None


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call() -> Any:
    """Skip what the Termix release under test doesn't have."""
    try:
        return (yield)
    except UnsupportedOperationError as exc:
        pytest.skip(str(exc))


@pytest.fixture(scope="session")
def base_url() -> str:
    return BASE_URL


@pytest.fixture(scope="session")
def password() -> str:
    return PASSWORD


@pytest.fixture(scope="session")
def run_prefix() -> str:
    """Name prefix for everything this run creates, so the teardown can
    find its own leftovers and two runs never delete each other's.
    """
    return f"live-smoke-{secrets.token_hex(4)}"


@pytest.fixture(scope="session")
def _termix_is_up() -> None:
    """`GET /health` is public — poll it until the container is serving."""
    probe = TermixClient(base_url=BASE_URL, api_key="tmx_health_probe")
    deadline = time.monotonic() + HEALTH_TIMEOUT_SECONDS
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            probe.system.health()
            return
        except TermixError as exc:  # not up yet, or still booting
            last_error = exc
            time.sleep(HEALTH_INTERVAL_SECONDS)
    pytest.fail(f"{BASE_URL}/health did not answer in {HEALTH_TIMEOUT_SECONDS}s: {last_error!r}")


@pytest.fixture(scope="session")
def jwt_client(_termix_is_up: None) -> TermixClient:
    """A JWT-authenticated client, registering the smoke user if needed.

    The first account created on an empty instance becomes the admin
    (verified against release-2.8.0-tag), and `api_keys.*` is admin-only,
    so on a fresh instance this user can mint the API key the rest of the
    suite runs on.
    """
    if not PASSWORD:
        pytest.fail("TERMIX_LIVE_PASSWORD is required when TERMIX_LIVE=1")

    anonymous = TermixClient(base_url=BASE_URL, api_key="tmx_bootstrap_probe")
    try:
        anonymous.users.register(username=USERNAME, password=PASSWORD)
    except TermixError as exc:
        # Already registered by an earlier run against the same instance;
        # the login below is what actually has to work.
        if exc.http_status is None or exc.http_status >= 500:
            raise

    client = TermixClient.login(base_url=BASE_URL, username=USERNAME, password=PASSWORD)
    if isinstance(client, PendingTOTP):
        pytest.fail("the smoke instance must not have TOTP enabled for the CI user")
    if os.environ.get("TERMIX_PROBE_ROUTES") == "1":
        _enable_plugins(client)
    return client


def _enable_plugins(client: TermixClient) -> None:
    """Turn on every plugin an SDK operation needs; 26.x ships most off."""
    version = client.server_version()
    routes = [op.route_for(version) for op in OPERATIONS.values()]
    needed = {r.path.split("/")[2] for r in routes if r and r.path.startswith("/plugin-api/")}
    if not needed:
        return
    listed = client.request("GET", "/plugins")
    assert listed is not None
    for plugin in listed.data:
        if plugin["id"] in needed and not plugin["enabled"]:
            client.request("PATCH", f"/plugins/{plugin['id']}/state", json_body={"enabled": True})


@pytest.fixture(scope="session")
def me(jwt_client: TermixClient) -> dict[str, Any]:
    return jwt_client.users.get_me().to_dict()


@pytest.fixture(scope="session")
def api_key(jwt_client: TermixClient, me: dict[str, Any], run_prefix: str) -> Iterator[str]:
    """The API key the suite authenticates with — the path the README
    recommends. Skips (rather than fails) when the smoke user is not an
    admin, which happens when it was not the first account on the
    instance; `api_keys.*` is admin-only.
    """
    if not me.get("is_admin"):
        pytest.skip(f"{USERNAME} is not an admin on this instance; api_keys.* is admin-only")

    params: dict[str, Any] = {"name": run_prefix, "userId": me["userId"]}
    # Since 26.11.2 a key is read-only unless it asks for "full", which
    # 26.11.1 refuses as an unknown scope.
    if (parse_version(jwt_client.server_version() or "") or (0, 0, 0)) >= (26, 11, 2):
        params["scopes"] = ["full"]
    created = jwt_client.api_keys.create(**params)
    yield created.token
    try:
        jwt_client.api_keys.delete(created.id)
    except NotFoundError:
        pass


@pytest.fixture(scope="session")
def client(api_key: str, run_prefix: str) -> Iterator[TermixClient]:
    with TermixClient(base_url=BASE_URL, api_key=api_key) as live:
        yield live
        _cleanup(live, run_prefix)


@pytest.fixture()
async def async_client(api_key: str) -> Any:
    """Function-scoped on purpose: an `AsyncTermixClient` holds an httpx
    async transport, and pytest-asyncio gives each test its own event
    loop. Session scope here would bind the transport to a loop that is
    already closed by the second test.
    """
    async with AsyncTermixClient(base_url=BASE_URL, api_key=api_key) as live:
        yield live


def _cleanup(live: TermixClient, run_prefix: str) -> None:
    """Delete whatever this run created and did not delete itself."""
    for host in live.hosts.list():
        data = host.to_dict()
        if str(data.get("name", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.hosts.delete(str(data["id"])))
    for snippet in live.snippets.list():
        data = snippet if isinstance(snippet, dict) else snippet.to_dict()
        if str(data.get("name", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.snippets.delete(str(data["id"])))
    for workspace in live.workspaces.list():
        if str(workspace.get("name", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.workspaces.delete(str(workspace["id"])))
    for preset in live.tunnel_presets.list():
        if str(preset.get("name", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.tunnel_presets.delete(str(preset["id"])))
    for credential in live.credentials.list():
        if str(credential.get("name", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.credentials.delete(str(credential["id"])))
    for channel in live.alerts.list_channels():
        data = channel.to_dict()
        if str(data.get("name", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.alerts.delete_channel(str(data["id"])))
    for tab in live.open_tabs.list():
        data = tab.to_dict()
        if str(data.get("id", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.open_tabs.delete(str(data["id"])))
    for link in live.dashboard.list_service_links():
        if str(link.get("label", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.dashboard.delete_service_link(str(link["id"])))
    for item in live.homepage.list_items():
        if str(item.get("title", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.homepage.delete_item(str(item["id"])))
    for profile in live.vault.list_profiles():
        if str(profile.get("name", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.vault.delete_profile(str(profile["id"])))
    for role in live.rbac.list_roles().to_dict()["roles"]:
        if str(role.get("name", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.rbac.delete_role(str(role["id"])))
    for automation in live.automations.list():
        if str(automation.get("name", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.automations.delete(str(automation["id"])))
    me = live.termix_id.get_me().to_dict()
    identity = me.get("identity")
    if identity and str(identity.get("handle", "")).startswith(run_prefix):
        _ignore_missing(live.termix_id.delete)
    for provider in live.sso.list_providers_admin():
        data = provider.to_dict()
        if str(data.get("name", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.sso.delete_provider(str(data["id"])))
    for room in live.collab.list_rooms().to_dict()["rooms"]:
        if str(room.get("name", "")).startswith(run_prefix):
            _ignore_missing(lambda: live.collab.delete_room(str(room["id"])))
    for user in live.user_admin.list().to_dict()["users"]:
        username = str(user.get("username", ""))
        if username.startswith(run_prefix):
            # user_admin.delete_user() can't specify a target yet (see
            # tests/live/test_smoke.py's test_user_admin_lifecycle) — the
            # low-level escape hatch sends the real body.
            _ignore_missing(
                lambda: live.request(
                    "DELETE", "/users/delete-user", json_body={"username": username}
                )
            )


def _ignore_missing(call: Any) -> None:
    try:
        call()
    except NotFoundError:
        pass
