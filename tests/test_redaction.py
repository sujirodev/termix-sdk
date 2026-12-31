"""Public redaction API: `to_dict(redact=True)` and `termix_sdk.redact_value`.

Fixtures follow the documented responses; every secret contains "s3cr3t".
"""

from __future__ import annotations

import pytest

from termix_sdk import TermixClient, TermixObject, redact_value

from .http_client_mock import MockHTTPClient


def test_credentials_retrieve(client: TermixClient, mock_http_client: MockHTTPClient):
    body = {
        "id": 5,
        "name": "prod",
        "authType": "key",
        "keyType": "ssh-ed25519",
        "hasPassword": True,
        "hasKey": True,
        "password": "s3cr3t-pw",
        "key": "-----BEGIN OPENSSH PRIVATE KEY-----\ns3cr3t",
        "keyPassword": "s3cr3t-kp",
    }
    mock_http_client.queue_response(status_code=200, body=body)
    cred = client.credentials.retrieve("5")
    masked = dict.fromkeys(("password", "key", "keyPassword"), "<redacted>")
    assert cred.to_dict(redact=True) == {**body, **masked}
    assert cred.to_dict() == body


def test_hosts_get_password(client: TermixClient, mock_http_client: MockHTTPClient):
    mock_http_client.queue_response(status_code=200, body={"value": "s3cr3t"})
    result = client.hosts.get_password("1")
    assert result.to_dict(redact=True) == {"value": "<redacted>"}
    assert "s3cr3t" not in repr(result)
    assert result.value == "s3cr3t"


def test_api_keys_create(client: TermixClient, mock_http_client: MockHTTPClient):
    body = {
        "id": "k1",
        "name": "ci",
        "userId": "u1",
        "username": "alice",
        "tokenPrefix": "tmx_abcd",
        "createdAt": "2026-01-01T00:00:00Z",
        "expiresAt": None,
        "token": "tmx_s3cr3t",
    }
    mock_http_client.queue_response(status_code=201, body=body)
    result = client.api_keys.create(name="ci", userId="u1")
    assert result.to_dict(redact=True) == {**body, "token": "<redacted>"}


def test_redacts_every_nesting_shape():
    obj = TermixObject.construct_from(
        {
            "nested": {"password": "s3cr3t"},
            "items": [{"token": "s3cr3t"}, [{"key": "s3cr3t"}]],
            "backup_codes": ["s3cr3t", "s3cr3t"],
        }
    )
    obj.raw = {"deep": {"secret": "s3cr3t"}}
    assert "s3cr3t" not in str(obj.to_dict(redact=True))
    assert obj.to_dict(redact=True)["backup_codes"] == ["<redacted>", "<redacted>"]
    assert "s3cr3t" not in repr(obj)


@pytest.mark.parametrize(
    "name",
    [
        *("key", "password", "passwd", "secret", "token", "totp", "KEY"),
        *("sudoPassword", "client_secret", "privateKey", "passphrase", "password_hash"),
        *("tokenHash", "totpBackupCodes", "totp_code", "resetCode", "qr_code"),
    ],
)
def test_redact_value_masks(name: str):
    assert redact_value(name, "x") == "<redacted>"


@pytest.mark.parametrize(
    "name",
    ["hasPassword", "hasKey", "has_key", "authType", "keyType", "tokenPrefix", "username", "code"],
)
def test_redact_value_keeps(name: str):
    assert redact_value(name, "x") == "x"
