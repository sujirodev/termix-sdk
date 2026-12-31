from __future__ import annotations

import dataclasses
import inspect

import pytest

from termix_sdk import AsyncTermixClient, TermixClient
from termix_sdk._service import AsyncTermixService, TermixService
from termix_sdk.operations import OPERATIONS


def _public_methods(client, base) -> set[tuple[str, str]]:
    return {
        (module, name)
        for module, service in vars(client).items()
        if isinstance(service, base)
        for name, _ in inspect.getmembers(type(service), inspect.isfunction)
        if not name.startswith("_")
    }


def test_registry_matches_sync_client(client: TermixClient):
    assert set(OPERATIONS) == _public_methods(client, TermixService)


def test_registry_matches_async_client(async_client: AsyncTermixClient):
    assert set(OPERATIONS) == _public_methods(async_client, AsyncTermixService)


def test_entry_fields():
    op = OPERATIONS["hosts", "list"]
    assert (op.module, op.method_name) == ("hosts", "list")
    assert (op.http_method, op.path) == ("GET", "/host/db/host")
    assert op.read_only
    assert op.requires_data_access
    assert not OPERATIONS["hosts", "delete"].read_only


@pytest.mark.parametrize(
    "key",
    [
        ("api_keys", "create"),  # requireAdmin middleware
        ("user_admin", "make_admin"),  # inline check, "Not authorized"
        ("user_admin", "reset_user_password"),  # inline, "Admin access required"
        ("user_admin", "delete_user"),  # only the summary says so
    ],
)
def test_requires_admin(key: tuple[str, str]):
    assert OPERATIONS[key].requires_admin


@pytest.mark.parametrize(
    "key",
    [
        ("system", "health"),
        ("users", "delete_account"),  # 403 "Cannot delete the last admin user"
        ("secret_sources", "create"),  # admin only when sharing
    ],
)
def test_does_not_require_admin(key: tuple[str, str]):
    assert not OPERATIONS[key].requires_admin


def test_registry_is_immutable():
    with pytest.raises(TypeError):
        OPERATIONS["hosts", "list"] = None  # type: ignore[index]
    with pytest.raises(dataclasses.FrozenInstanceError):
        OPERATIONS["hosts", "list"].path = "/x"  # type: ignore[misc]
