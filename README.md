# termix-sdk

Unofficial Python client SDK for the [Termix](https://github.com/Termix-SSH/Termix) REST API.

Generated from a spec this repo derives directly from the Termix backend
source, not from Termix's own hand-written `openapi.json` — see
[Generating our own Termix API spec](tools/spec-gen/docs/spec-generation-strategy.md)
for why. Routes that came after 2.8.0 are generated from the documentation in
each release's own source and plugins. Left out are the routes only a browser,
the desktop app or another system calls; `excluded` in [`resource-map.json`](tools/sdk-gen/config/resource-map.json)
lists the newer ones, with the reason for each.

## Install

```bash
pip install termix-sdk
```

Requires Python 3.10+. The only runtime dependencies are `httpx` and
`typing-extensions`.

## Quickstart

An API key (`tmx_...`, created in Termix under Settings → API Keys) is the
recommended way to authenticate — it skips the login/TOTP dance entirely:

```python
from termix_sdk import TermixClient

client = TermixClient(base_url="https://termix.example.com", api_key="tmx_...")

for host in client.hosts.list():
    print(host.name, host.ip)

client.close()
```

`TermixClient` is also a context manager:

```python
with TermixClient(base_url="https://termix.example.com", api_key="tmx_...") as client:
    host = client.hosts.retrieve("42")
```

### Username/password login

`TermixClient.login()` handles Termix's login quirk for you: the backend
only puts the JWT in the response body (rather than only in a cookie a
Python client can't use) when the request looks like it came from a
native app, so this always sends that header.

```python
from termix_sdk import TermixClient, PendingTOTP

result = TermixClient.login(
    base_url="https://termix.example.com",
    username="alice",
    password="...",
)

if isinstance(result, PendingTOTP):
    # The account has TOTP enabled and this device isn't trusted yet.
    client = result.verify(input("6-digit code: "))
else:
    client = result
```

### Async

Every resource has an async twin, via a separate client rather than
`_async` suffixed methods:

```python
import asyncio
from termix_sdk import AsyncTermixClient


async def main():
    async with AsyncTermixClient(
        base_url="https://termix.example.com", api_key="tmx_..."
    ) as client:
        hosts = await client.hosts.list()
        print([h.name for h in hosts])


asyncio.run(main())
```

### SSH-backed sessions (file manager, Docker)

`file_manager` and `docker` open an SSH-backed session server-side
before you can call anything else on them. `ssh_session()` (and its
async twin `async_ssh_session()`) manage that lifecycle — connect,
optional keepalive, disconnect on exit, even on error:

```python
from termix_sdk import ssh_session

with ssh_session(client.file_manager, host_id=42) as fm:
    for entry in fm.list_files(path="/"):
        print(entry)
# disconnected automatically here
```

Every method is still callable directly with an explicit `session_id` if
you'd rather manage the lifecycle yourself — `ssh_session()` is a
convenience layer on top, not a requirement.

### Errors

Every non-2xx response raises a typed subclass of `TermixError`:

```python
from termix_sdk import AuthenticationError, NotFoundError, RateLimitError, TermixError

try:
    client.hosts.retrieve("does-not-exist")
except NotFoundError as e:
    print(e.code, e.details)
except RateLimitError as e:
    print("retry after", e.remaining_time, "seconds")
except TermixError as e:
    print(e.http_status, e)
```

A 2xx HTML page where JSON was expected raises `UnexpectedResponseError`: Termix
serves its web app for unknown routes, so it usually means the server's release
doesn't have the route.

### Termix versions

The SDK works with every stable Termix release from 2.8.0 to 26.12.2. Termix
moved many routes along the way (most features became plugins in 2.9), and the
client picks the one your server has, so the same call works on all of them:

```python
client.server_version()  # "26.12.2", asked once, on the first call that needs it
client.metrics.list_statuses()  # GET /status on 2.8, GET /host/status since 2.9
```

Pass `server_version="26.12.2"` to `TermixClient(...)` or `login(...)` to skip
the question. If the server won't say, the newest release is assumed.

A release that doesn't have an operation raises `UnsupportedOperationError`
before anything is sent. The message says when Termix added or removed it and,
where there is one, what to use instead. To hide such calls up front:

```python
client.supports("sync", "pull")  # False since Termix 2.9
```

Some differences are the server's and the SDK doesn't hide them:

- From 26.10.5 the plain Docker image leaves out some plugins, and many
  start turned off. Their calls raise the server's 404 or 503, saying the
  plugin is missing.
- From 26.11.2 a new API key is read-only and lasts 90 days unless you ask
  otherwise: `client.api_keys.create(name=..., userId=..., scopes=["full"])`.
- A response may lose a field, such as `is_oidc` in `users.get_me()`.
- Termix rarely documents the responses of its newer routes, so those methods
  return a generic `TermixObject` (or a list of them), and one whose request
  body isn't documented takes any keyword and lets the server check it.
- A field called `from` is a Python keyword. Pass it as
  `client.log_search.search(query="oom", **{"from": 1767139200000})`.

### Redacting secrets

`str()`/`repr()` of a response already mask secrets. For a dict that is safe
to serialize or log:

```python
from termix_sdk import redact_value

client.credentials.retrieve("5").to_dict(redact=True)  # {"key": "<redacted>", ...}
redact_value("password", "hunter2")  # "<redacted>"
```

Detection goes by field name, so a secret inside free text is not caught.

### Operation metadata

`termix_sdk.operations` describes every generated method, for building a
policy layer on top of the SDK:

```python
from termix_sdk.operations import OPERATIONS

op = OPERATIONS["hosts", "list"]
op.http_method, op.path, op.read_only  # ("GET", "/host/db/host", True)
op.requires_admin, op.requires_data_access
op.route_for("26.12.2")  # the route on that release, None if it has none
```

The two `requires_*` flags are inferred from the Termix source; `False` means
no check was found, not a guarantee that there is none.

## Routes covered

<!-- routes-table start -->

**1539** operations, **1023** of them for routes newer than Termix 2.8, have a generated SDK call below, grouped by resource module (`client.<module>`). Every one also exists on `AsyncTermixClient` as an async twin — see [Async](#async). **151** are additionally exercised against a real Termix instance by the [live smoke suite](CONTRIBUTING.md#live-smoke) (marked ✅ below) — every other row is verified only against a synthetic contract test in `tests/contract/`, not a live instance. Rebuilt automatically by `python tools/sdk-gen/generate.py` (see [Development](#development)); don't edit this section by hand.

<details>
<summary><code>client.ai</code> (69 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/ai/chat/stream` | `client.ai.chat_stream(**params)` | 2.8.0 |  |  |
| GET | `/ai/conversations` | `client.ai.list_conversations()` | 2.8.0 |  |  |
| DELETE | `/ai/conversations/{id}` | `client.ai.delete_conversation(id)` | 2.8.0 |  |  |
| GET | `/ai/conversations/{id}` | `client.ai.get_conversation(id)` | 2.8.0 |  |  |
| POST | `/ai/probe-models` | `client.ai.probe_models(**params)` | 2.8.0 |  |  |
| POST | `/ai/proposals/{id}/apply` | `client.ai.apply_proposal(id)` | 2.8.0 |  |  |
| POST | `/ai/proposals/{id}/mark-run-in-terminal` | `client.ai.mark_proposal_run_in_terminal(id, **params)` | 2.8.0 |  |  |
| POST | `/ai/proposals/{id}/reject` | `client.ai.reject_proposal(id)` | 2.8.0 |  |  |
| GET | `/ai/providers` | `client.ai.list_providers()` | 2.8.0 |  |  |
| POST | `/ai/providers` | `client.ai.create_provider(**params)` | 2.8.0 |  |  |
| DELETE | `/ai/providers/{id}` | `client.ai.delete_provider(id)` | 2.8.0 |  |  |
| PATCH | `/ai/providers/{id}` | `client.ai.update_provider(id, **params)` | 2.8.0 |  |  |
| GET | `/ai/providers/{id}/models` | `client.ai.list_provider_models(id)` | 2.8.0 |  |  |
| GET | `/ai/status` | `client.ai.get_status()` | 2.8.0 |  |  |
| GET | `/plugin-api/ai/agents` | `client.ai.list_agents()` | 26.10.0 |  |  |
| POST | `/plugin-api/ai/agents` | `client.ai.create_agent(**params)` | 26.10.0 |  |  |
| POST | `/plugin-api/ai/agents/forwarding` | `client.ai.set_up_agent_forwarding(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/ai/agents/install` | `client.ai.install_agent(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/ai/agents/{id}` | `client.ai.delete_agent(id)` | 26.10.0 |  |  |
| GET | `/plugin-api/ai/agents/{id}` | `client.ai.get_agent(id)` | 26.10.0 |  |  |
| PATCH | `/plugin-api/ai/agents/{id}` | `client.ai.update_agent(id, **params)` | 26.10.0 |  |  |
| GET | `/plugin-api/ai/agents/{id}/events` | `client.ai.stream_agent_events(id)` | 26.10.0 |  |  |
| POST | `/plugin-api/ai/agents/{id}/input` | `client.ai.send_agent_input(id, **params)` | 26.10.0 |  |  |
| POST | `/plugin-api/ai/agents/{id}/queue` | `client.ai.update_agent_queue(id, **params)` | 26.10.0 |  |  |
| POST | `/plugin-api/ai/agents/{id}/resume` | `client.ai.resume_agent(id, **params)` | 26.10.0 |  |  |
| POST | `/plugin-api/ai/agents/{id}/stop` | `client.ai.stop_agent(id, **params)` | 26.10.0 |  |  |
| POST | `/plugin-api/ai/agents/{id}/workspace` | `client.ai.update_agent_workspace(id, **params)` | 26.10.0 |  |  |
| GET | `/plugin-api/ai/assets` | `client.ai.list_assets(**params)` | 26.10.3 |  |  |
| POST | `/plugin-api/ai/assets/annotate` | `client.ai.annotate_assets(**params)` | 26.10.3 |  |  |
| GET | `/plugin-api/ai/assets/annotation-runs` | `client.ai.list_asset_annotation_runs()` | 26.10.3 |  |  |
| POST | `/plugin-api/ai/assets/collect` | `client.ai.collect_assets(**params)` | 26.10.3 |  |  |
| GET | `/plugin-api/ai/assets/edges` | `client.ai.list_asset_edges(**params)` | 26.10.3 |  |  |
| GET | `/plugin-api/ai/assets/exposure` | `client.ai.get_asset_exposure()` | 26.10.3 |  |  |
| POST | `/plugin-api/ai/assets/exposure/{key}/explain` | `client.ai.explain_exposure(key, **params)` | 26.10.3 |  |  |
| PUT | `/plugin-api/ai/assets/exposure/{key}/priority` | `client.ai.update_exposure_priority(key, **params)` | 26.10.3 |  |  |
| GET | `/plugin-api/ai/assets/graph` | `client.ai.get_asset_graph(**params)` | 26.10.3 |  |  |
| GET | `/plugin-api/ai/assets/runs` | `client.ai.list_asset_runs()` | 26.10.3 |  |  |
| GET | `/plugin-api/ai/assets/settings` | `client.ai.get_asset_settings()` | 26.10.3 |  |  |
| PUT | `/plugin-api/ai/assets/settings` | `client.ai.update_asset_settings(**params)` | 26.10.3 |  |  |
| GET | `/plugin-api/ai/assets/zones` | `client.ai.list_asset_zones()` | 26.10.3 |  |  |
| POST | `/plugin-api/ai/assets/zones` | `client.ai.create_asset_zone(**params)` | 26.10.3 |  |  |
| DELETE | `/plugin-api/ai/assets/zones/{id}` | `client.ai.delete_asset_zone(id)` | 26.10.3 |  |  |
| PUT | `/plugin-api/ai/assets/zones/{id}` | `client.ai.update_asset_zone(id, **params)` | 26.10.3 |  |  |
| GET | `/plugin-api/ai/assets/{id}` | `client.ai.get_asset(id)` | 26.10.3 |  |  |
| PUT | `/plugin-api/ai/assets/{id}/annotation` | `client.ai.update_asset_annotation(id, **params)` | 26.10.3 |  |  |
| DELETE | `/plugin-api/ai/assets/{id}/annotation/{field}` | `client.ai.delete_asset_annotation(id, field)` | 26.10.3 |  |  |
| GET | `/plugin-api/ai/assets/{id}/impact` | `client.ai.get_asset_impact(id)` | 26.10.3 |  |  |
| PUT | `/plugin-api/ai/assets/{id}/zone` | `client.ai.set_asset_zone(id, **params)` | 26.10.3 |  |  |
| POST | `/plugin-api/ai/ops/chat` | `client.ai.chat(**params)` | 26.10.2 |  |  |
| GET | `/plugin-api/ai/ops/conversations` | `client.ai.list_ops_conversations()` | 26.10.2 |  |  |
| DELETE | `/plugin-api/ai/ops/conversations/{id}` | `client.ai.delete_ops_conversation(id)` | 26.10.2 |  |  |
| GET | `/plugin-api/ai/ops/conversations/{id}` | `client.ai.get_ops_conversation(id)` | 26.10.2 |  |  |
| POST | `/plugin-api/ai/ops/conversations/{id}/compact` | `client.ai.compact_ops_conversation(id, **params)` | 26.10.2 |  |  |
| POST | `/plugin-api/ai/ops/conversations/{id}/stop` | `client.ai.stop_ops_conversation(id, **params)` | 26.10.2 |  |  |
| GET | `/plugin-api/ai/ops/conversations/{id}/stream` | `client.ai.stream_conversation(id)` | 26.10.2 |  |  |
| GET | `/plugin-api/ai/ops/fleets` | `client.ai.list_ops_fleets()` | 26.10.2 |  |  |
| PUT | `/plugin-api/ai/opt-in` | `client.ai.update_opt_in(**params)` | 2.9.0 |  |  |
| GET | `/plugin-api/ai/providers/{id}/context` | `client.ai.get_provider_context(id, **params)` | 26.10.2 |  |  |
| GET | `/plugin-api/ai/tasks` | `client.ai.list_tasks()` | 26.10.2 |  |  |
| POST | `/plugin-api/ai/tasks/custom-presets` | `client.ai.create_task_custom_preset(**params)` | 26.10.2 |  |  |
| DELETE | `/plugin-api/ai/tasks/custom-presets/{id}` | `client.ai.delete_task_custom_preset(id)` | 26.10.2 |  |  |
| GET | `/plugin-api/ai/tasks/preferences` | `client.ai.get_task_preferences()` | 26.10.2 |  |  |
| PUT | `/plugin-api/ai/tasks/preferences` | `client.ai.update_task_preferences(**params)` | 26.10.2 |  |  |
| GET | `/plugin-api/ai/tasks/presets` | `client.ai.list_task_presets()` | 26.10.2 |  |  |
| POST | `/plugin-api/ai/tasks/presets/{presetId}/enable` | `client.ai.enable_task_preset(preset_id, **params)` | 26.10.2 |  |  |
| GET | `/plugin-api/ai/tasks/{id}` | `client.ai.get_task(id)` | 26.10.2 |  |  |
| POST | `/plugin-api/ai/tasks/{id}/approve` | `client.ai.approve_task(id, **params)` | 26.10.2 |  |  |
| POST | `/plugin-api/ai/tasks/{id}/reject` | `client.ai.reject_task(id, **params)` | 26.10.2 |  |  |
| GET | `/plugin-api/ai/usage` | `client.ai.get_usage(**params)` | 26.10.2 |  |  |

</details>

<details>
<summary><code>client.alerts</code> (30 operations, 4 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/alert-firings` | `client.alerts.list_firings(**params)` | 2.8.0 | 2.9.0 |  |
| POST | `/alert-firings/acknowledge-all` | `client.alerts.acknowledge_all_firings()` | 2.8.0 | 2.9.0 |  |
| POST | `/alert-firings/{id}/acknowledge` | `client.alerts.acknowledge_firing(id)` | 2.8.0 | 2.9.0 |  |
| GET | `/alert-rules` | `client.alerts.list_rules()` | 2.8.0 |  |  |
| POST | `/alert-rules` | `client.alerts.create_rule(**params)` | 2.8.0 | 2.9.0 |  |
| DELETE | `/alert-rules/{id}` | `client.alerts.delete_rule(id)` | 2.8.0 |  |  |
| PUT | `/alert-rules/{id}` | `client.alerts.update_rule(id, **params)` | 2.8.0 | 2.9.0 |  |
| GET | `/alerts` | `client.alerts.list()` | 2.8.0 | 2.9.0 |  |
| DELETE | `/alerts/dismiss` | `client.alerts.clear_dismissed(**params)` | 2.8.0 | 2.9.0 |  |
| POST | `/alerts/dismiss` | `client.alerts.dismiss(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/alerts/dismissed` | `client.alerts.list_dismissed()` | 2.8.0 | 2.9.0 |  |
| GET | `/notification-channels` | `client.alerts.list_channels()` | 2.8.0 |  | ✅ |
| POST | `/notification-channels` | `client.alerts.create_channel(**params)` | 2.8.0 |  | ✅ |
| DELETE | `/notification-channels/{id}` | `client.alerts.delete_channel(id)` | 2.8.0 |  | ✅ |
| PUT | `/notification-channels/{id}` | `client.alerts.update_channel(id, **params)` | 2.8.0 |  | ✅ |
| POST | `/notification-channels/{id}/test` | `client.alerts.test_channel(id)` | 2.8.0 |  |  |
| GET | `/plugin-api/alerts/categories` | `client.alerts.list_categories()` | 2.9.0 |  |  |
| GET | `/plugin-api/alerts/channels/{id}` | `client.alerts.get_channel(id)` | 2.9.0 |  |  |
| GET | `/plugin-api/alerts/devices` | `client.alerts.list_devices()` | 26.11.3 |  |  |
| DELETE | `/plugin-api/alerts/devices/{installId}` | `client.alerts.delete_device(install_id)` | 26.11.3 |  |  |
| PUT | `/plugin-api/alerts/devices/{installId}` | `client.alerts.update_device(install_id, **params)` | 26.11.3 |  |  |
| DELETE | `/plugin-api/alerts/items` | `client.alerts.clear_items(**params)` | 2.9.0 |  |  |
| GET | `/plugin-api/alerts/items` | `client.alerts.list_items(**params)` | 2.9.0 |  |  |
| POST | `/plugin-api/alerts/items/read` | `client.alerts.mark_items_read(**params)` | 2.9.0 |  |  |
| DELETE | `/plugin-api/alerts/items/{id}` | `client.alerts.delete_item(id)` | 2.9.0 |  |  |
| GET | `/plugin-api/alerts/meta` | `client.alerts.get_meta()` | 2.9.0 |  |  |
| POST | `/plugin-api/alerts/rules` | `client.alerts.create_delivery_rule(**params)` | 2.9.0 |  |  |
| PUT | `/plugin-api/alerts/rules/{id}` | `client.alerts.update_delivery_rule(id, **params)` | 2.9.0 |  |  |
| GET | `/plugin-api/alerts/stream` | `client.alerts.stream()` | 2.9.0 |  |  |
| GET | `/plugin-api/alerts/unread` | `client.alerts.get_unread_count()` | 2.9.0 |  |  |

</details>

<details>
<summary><code>client.ansible</code> (13 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/ansible/summary` | `client.ansible.get_summary(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/ansible/{hostId}/file` | `client.ansible.delete_file(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/ansible/{hostId}/file` | `client.ansible.get_file(host_id, **params)` | 26.11.1 |  |  |
| PUT | `/plugin-api/ansible/{hostId}/file` | `client.ansible.update_file(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/ansible/{hostId}/files` | `client.ansible.list_files(host_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/ansible/{hostId}/runs` | `client.ansible.list_runs(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/ansible/{hostId}/runs` | `client.ansible.create_run(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/ansible/{hostId}/runs/{runId}` | `client.ansible.delete_run(host_id, run_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/ansible/{hostId}/runs/{runId}` | `client.ansible.get_run(host_id, run_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/ansible/{hostId}/runs/{runId}/cancel` | `client.ansible.cancel_run(host_id, run_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/ansible/{hostId}/runs/{runId}/facts` | `client.ansible.list_run_facts(host_id, run_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/ansible/{hostId}/status` | `client.ansible.get_status(host_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/ansible/{hostId}/targets` | `client.ansible.list_targets(host_id)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.api_keys</code> (3 operations, 1 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/users/api-keys` | `client.api_keys.list()` | 2.8.0 |  | ✅ |
| POST | `/users/api-keys` | `client.api_keys.create(**params)` | 2.8.0 |  |  |
| DELETE | `/users/api-keys/{keyId}` | `client.api_keys.delete(key_id)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.audit</code> (6 operations, 2 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/audit-logs` | `client.audit.list(**params)` | 2.8.0 |  | ✅ |
| GET | `/audit-logs/actions` | `client.audit.list_actions()` | 2.8.0 |  | ✅ |
| GET | `/audit-logs/export` | `client.audit.export(**params)` | 2.8.0 |  |  |
| GET | `/plugin-api/audit-tools/chain` | `client.audit.get_chain_check()` | 26.11.2 |  |  |
| POST | `/plugin-api/audit-tools/chain/check-head` | `client.audit.check_chain_head(**params)` | 26.11.2 |  |  |
| POST | `/plugin-api/audit-tools/chain/verify` | `client.audit.verify_chain(**params)` | 26.11.2 |  |  |

</details>

<details>
<summary><code>client.automations</code> (13 operations, 6 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/automations` | `client.automations.list()` | 2.8.0 |  | ✅ |
| POST | `/automations` | `client.automations.create(**params)` | 2.8.0 |  | ✅ |
| GET | `/automations/runs/history` | `client.automations.list_run_history(**params)` | 2.8.0 |  | ✅ |
| GET | `/automations/runs/{runId}/steps` | `client.automations.list_run_steps(run_id)` | 2.8.0 |  |  |
| POST | `/automations/webhook/{token}` | `client.automations.trigger_webhook(token)` | 2.8.0 |  |  |
| DELETE | `/automations/{id}` | `client.automations.delete(id)` | 2.8.0 |  | ✅ |
| GET | `/automations/{id}` | `client.automations.retrieve(id)` | 2.8.0 |  | ✅ |
| PUT | `/automations/{id}` | `client.automations.update(id, **params)` | 2.8.0 |  | ✅ |
| POST | `/automations/{id}/run` | `client.automations.run(id, **params)` | 2.8.0 |  |  |
| GET | `/plugin-api/automations/editor-options` | `client.automations.get_editor_options()` | 2.9.0 |  |  |
| GET | `/plugin-api/automations/maintenance` | `client.automations.list_maintenance()` | 2.9.0 |  |  |
| GET | `/plugin-api/automations/maintenance/{hostId}` | `client.automations.get_maintenance(host_id)` | 2.9.0 |  |  |
| POST | `/plugin-api/automations/maintenance/{hostId}` | `client.automations.set_maintenance(host_id, **params)` | 2.9.0 |  |  |

</details>

<details>
<summary><code>client.backups</code> (32 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/backups/alert-channels` | `client.backups.list_alert_channels()` | 26.11.3 |  |  |
| GET | `/plugin-api/backups/hosts/{hostId}/database-logins` | `client.backups.list_host_database_logins(host_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/backups/hosts/{hostId}/docker` | `client.backups.get_host_docker(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/backups/hosts/{hostId}/install` | `client.backups.install_restic(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/backups/hosts/{hostId}/install-rclone` | `client.backups.install_rclone(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/backups/hosts/{hostId}/jobs` | `client.backups.list_host_jobs(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/backups/hosts/{hostId}/jobs` | `client.backups.create_host_job(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/backups/hosts/{hostId}/status` | `client.backups.get_host_status(host_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/backups/jobs` | `client.backups.list_jobs()` | 26.11.1 |  |  |
| DELETE | `/plugin-api/backups/jobs/{jobId}` | `client.backups.delete_job(job_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/backups/jobs/{jobId}` | `client.backups.get_job(job_id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/backups/jobs/{jobId}` | `client.backups.update_job(job_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/backups/jobs/{jobId}/run` | `client.backups.run_job(job_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/backups/jobs/{jobId}/snapshots` | `client.backups.list_job_snapshots(job_id)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/backups/jobs/{jobId}/snapshots/{snapshotId}` | `client.backups.delete_job_snapshot(job_id, snapshot_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/backups/jobs/{jobId}/snapshots/{snapshotId}/download` | `client.backups.download_job_snapshot(job_id, snapshot_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/backups/jobs/{jobId}/snapshots/{snapshotId}/files` | `client.backups.list_job_snapshot_files(job_id, snapshot_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/backups/jobs/{jobId}/snapshots/{snapshotId}/restore` | `client.backups.restore_job_snapshot(job_id, snapshot_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/backups/repositories` | `client.backups.list_repositories()` | 26.11.1 |  |  |
| POST | `/plugin-api/backups/repositories` | `client.backups.create_repository(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/backups/repositories/{id}` | `client.backups.delete_repository(id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/backups/repositories/{id}` | `client.backups.update_repository(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/backups/repositories/{id}/password` | `client.backups.reveal_repository_password(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/backups/repositories/{id}/snapshots` | `client.backups.list_repository_snapshots(id, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/backups/repositories/{id}/snapshots/{snapshotId}/download` | `client.backups.download_repository_snapshot(id, snapshot_id, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/backups/repositories/{id}/snapshots/{snapshotId}/files` | `client.backups.list_repository_snapshot_files(id, snapshot_id, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/backups/repositories/{id}/snapshots/{snapshotId}/restore` | `client.backups.restore_repository_snapshot(id, snapshot_id, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/backups/repositories/{id}/test` | `client.backups.test_repository(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/backups/repositories/{id}/unlock` | `client.backups.unlock_repository(id, **params)` | 26.11.2 |  |  |
| GET | `/plugin-api/backups/runs` | `client.backups.list_runs(**params)` | 26.11.1 |  |  |
| GET | `/plugin-api/backups/runs/{runId}` | `client.backups.get_run(run_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/backups/runs/{runId}/cancel` | `client.backups.cancel_run(run_id, **params)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.certificates</code> (10 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/certificates/summary` | `client.certificates.get_summary(**params)` | 26.11.1 |  |  |
| GET | `/plugin-api/certificates/{hostId}/certificates` | `client.certificates.list(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/certificates/{hostId}/delete` | `client.certificates.delete(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/certificates/{hostId}/inspect` | `client.certificates.inspect(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/certificates/{hostId}/install` | `client.certificates.install(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/certificates/{hostId}/issue` | `client.certificates.issue(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/certificates/{hostId}/renew` | `client.certificates.renew(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/certificates/{hostId}/revoke` | `client.certificates.revoke(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/certificates/{hostId}/status` | `client.certificates.get_status(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/certificates/{hostId}/watch` | `client.certificates.watch(host_id, **params)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.classic_layout</code> (4 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/classic-layout/branding` | `client.classic_layout.get_branding()` | 26.10.3 |  |  |
| PATCH | `/plugin-api/classic-layout/branding` | `client.classic_layout.update_branding(**params)` | 26.10.3 |  |  |
| GET | `/plugin-api/classic-layout/interface-defaults` | `client.classic_layout.get_interface_defaults()` | 26.11.2 |  |  |
| PUT | `/plugin-api/classic-layout/interface-defaults` | `client.classic_layout.update_interface_defaults(**params)` | 26.11.2 |  |  |

</details>

<details>
<summary><code>client.cloud_providers</code> (10 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/cloud-providers/accounts` | `client.cloud_providers.list_accounts()` | 26.10.5 |  |  |
| POST | `/plugin-api/cloud-providers/accounts` | `client.cloud_providers.create_account(**params)` | 26.10.5 |  |  |
| DELETE | `/plugin-api/cloud-providers/accounts/{id}` | `client.cloud_providers.delete_account(id)` | 26.10.5 |  |  |
| PUT | `/plugin-api/cloud-providers/accounts/{id}` | `client.cloud_providers.update_account(id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/cloud-providers/accounts/{id}/discover` | `client.cloud_providers.discover_instances(id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/cloud-providers/accounts/{id}/import` | `client.cloud_providers.import_instances(id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/cloud-providers/accounts/{id}/sync` | `client.cloud_providers.sync_account(id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/cloud-providers/accounts/{id}/test` | `client.cloud_providers.test_account(id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/cloud-providers/credentials` | `client.cloud_providers.list_credentials()` | 26.10.5 |  |  |
| GET | `/plugin-api/cloud-providers/providers` | `client.cloud_providers.list_providers()` | 26.10.5 |  |  |

</details>

<details>
<summary><code>client.collab</code> (16 operations, 9 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/collab/guest/{token}` | `client.collab.get_guest_stage(token)` | 2.8.0 |  |  |
| GET | `/collab/rooms` | `client.collab.list_rooms()` | 2.8.0 |  | ✅ |
| POST | `/collab/rooms` | `client.collab.create_room(**params)` | 2.8.0 |  | ✅ |
| DELETE | `/collab/rooms/{id}` | `client.collab.delete_room(id)` | 2.8.0 |  | ✅ |
| GET | `/collab/rooms/{id}` | `client.collab.get_room(id)` | 2.8.0 |  | ✅ |
| POST | `/collab/rooms/{id}/control` | `client.collab.set_control(id, **params)` | 2.8.0 |  |  |
| POST | `/collab/rooms/{id}/control/request` | `client.collab.request_control(id)` | 2.8.0 |  |  |
| GET | `/collab/rooms/{id}/control/requests` | `client.collab.list_control_requests(id)` | 2.8.0 |  | ✅ |
| DELETE | `/collab/rooms/{id}/control/requests/{userId}` | `client.collab.delete_control_request(id, user_id)` | 2.8.0 |  |  |
| POST | `/collab/rooms/{id}/end` | `client.collab.end_room(id)` | 2.8.0 |  | ✅ |
| POST | `/collab/rooms/{id}/guest-link` | `client.collab.set_guest_link(id, **params)` | 2.8.0 |  | ✅ |
| POST | `/collab/rooms/{id}/members` | `client.collab.invite_members(id, **params)` | 2.8.0 |  | ✅ |
| DELETE | `/collab/rooms/{id}/members/{userId}` | `client.collab.remove_member(id, user_id)` | 2.8.0 |  | ✅ |
| POST | `/collab/rooms/{id}/present` | `client.collab.present(id, **params)` | 2.8.0 |  |  |
| GET | `/collab/rooms/{id}/stage` | `client.collab.get_stage(id)` | 2.8.0 |  |  |
| POST | `/collab/rooms/{id}/stop` | `client.collab.stop_presenting(id)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.credentials</code> (17 operations, 14 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/credentials` | `client.credentials.list()` | 2.8.0 |  | ✅ |
| POST | `/credentials` | `client.credentials.create(**params)` | 2.8.0 |  | ✅ |
| POST | `/credentials/detect-key-type` | `client.credentials.detect_key_type(**params)` | 2.8.0 |  | ✅ |
| POST | `/credentials/detect-public-key-type` | `client.credentials.detect_public_key_type(**params)` | 2.8.0 |  | ✅ |
| GET | `/credentials/folders` | `client.credentials.list_folders()` | 2.8.0 |  |  |
| PUT | `/credentials/folders/rename` | `client.credentials.rename_folder(**params)` | 2.8.0 |  | ✅ |
| POST | `/credentials/generate-key-pair` | `client.credentials.generate_key_pair(**params)` | 2.8.0 |  | ✅ |
| POST | `/credentials/generate-public-key` | `client.credentials.generate_public_key(**params)` | 2.8.0 |  | ✅ |
| PUT | `/credentials/reorder` | `client.credentials.reorder(**params)` | 2.8.0 |  | ✅ |
| POST | `/credentials/validate-key-pair` | `client.credentials.validate_key_pair(**params)` | 2.8.0 |  | ✅ |
| DELETE | `/credentials/{id}` | `client.credentials.delete(id)` | 2.8.0 |  | ✅ |
| GET | `/credentials/{id}` | `client.credentials.retrieve(id)` | 2.8.0 |  | ✅ |
| PUT | `/credentials/{id}` | `client.credentials.update(id, **params)` | 2.8.0 |  | ✅ |
| POST | `/credentials/{id}/apply-to-host/{hostId}` | `client.credentials.apply_to_host(id, host_id)` | 2.8.0 |  |  |
| POST | `/credentials/{id}/deploy-to-host` | `client.credentials.deploy_to_host(id, **params)` | 2.8.0 |  |  |
| POST | `/credentials/{id}/duplicate` | `client.credentials.duplicate(id, **params)` | 2.8.0 |  | ✅ |
| GET | `/credentials/{id}/hosts` | `client.credentials.hosts(id)` | 2.8.0 |  | ✅ |

</details>

<details>
<summary><code>client.cron</code> (13 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/cron/summary` | `client.cron.get_summary(**params)` | 26.11.1 |  |  |
| PUT | `/plugin-api/cron/{hostId}/crontab` | `client.cron.update_crontab(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/cron/{hostId}/jobs` | `client.cron.list_jobs(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/cron/{hostId}/jobs` | `client.cron.create_job(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/cron/{hostId}/jobs/{id}` | `client.cron.delete_job(host_id, id, **params)` | 26.11.1 |  |  |
| PUT | `/plugin-api/cron/{hostId}/jobs/{id}` | `client.cron.update_job(host_id, id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/cron/{hostId}/jobs/{id}/run` | `client.cron.run_job(host_id, id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/cron/{hostId}/jobs/{id}/state` | `client.cron.set_job_state(host_id, id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/cron/{hostId}/logs` | `client.cron.list_logs(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/cron/{hostId}/status` | `client.cron.get_status(host_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/cron/{hostId}/system` | `client.cron.list_system_jobs(host_id)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/cron/{hostId}/system/{name}` | `client.cron.delete_system_file(host_id, name)` | 26.11.1 |  |  |
| PUT | `/plugin-api/cron/{hostId}/system/{name}` | `client.cron.update_system_file(host_id, name, **params)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.dashboard</code> (8 operations, 8 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/activity/log` | `client.dashboard.log_activity(**params)` | 2.8.0 |  | ✅ |
| GET | `/activity/recent` | `client.dashboard.list_recent_activity(**params)` | 2.8.0 |  | ✅ |
| DELETE | `/activity/reset` | `client.dashboard.reset_activity()` | 2.8.0 |  | ✅ |
| GET | `/service-links` | `client.dashboard.list_service_links()` | 2.8.0 |  | ✅ |
| POST | `/service-links` | `client.dashboard.create_service_link(**params)` | 2.8.0 |  | ✅ |
| DELETE | `/service-links/{id}` | `client.dashboard.delete_service_link(id)` | 2.8.0 |  | ✅ |
| PUT | `/service-links/{id}` | `client.dashboard.update_service_link(id, **params)` | 2.8.0 |  | ✅ |
| GET | `/uptime` | `client.dashboard.uptime()` | 2.8.0 |  | ✅ |

</details>

<details>
<summary><code>client.database</code> (6 operations, 3 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/database/export` | `client.database.export()` | 2.8.0 |  |  |
| POST | `/database/export/preview` | `client.database.preview_export(**params)` | 2.8.0 |  | ✅ |
| POST | `/database/import` | `client.database.import_data(file)` | 2.8.0 |  |  |
| GET | `/database/migration/history` | `client.database.migration_history()` | 2.8.0 |  | ✅ |
| GET | `/database/migration/status` | `client.database.migration_status()` | 2.8.0 |  | ✅ |
| POST | `/database/restore` | `client.database.restore(**params)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.databases</code> (25 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/databases/summary` | `client.databases.get_summary(**params)` | 26.11.1 |  |  |
| GET | `/plugin-api/databases/{hostId}/connections` | `client.databases.list_connections(host_id)` | 26.10.5 |  |  |
| POST | `/plugin-api/databases/{hostId}/connections` | `client.databases.create_connection(host_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/databases/{hostId}/connections/test` | `client.databases.test_connection(host_id, **params)` | 26.10.5 |  |  |
| DELETE | `/plugin-api/databases/{hostId}/connections/{connId}` | `client.databases.delete_connection(host_id, conn_id)` | 26.10.5 |  |  |
| PUT | `/plugin-api/databases/{hostId}/connections/{connId}` | `client.databases.update_connection(host_id, conn_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/databases/{hostId}/connections/{connId}/databases` | `client.databases.list_databases(host_id, conn_id)` | 26.10.5 |  |  |
| GET | `/plugin-api/databases/{hostId}/connections/{connId}/describe` | `client.databases.describe_table(host_id, conn_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/databases/{hostId}/connections/{connId}/mongo/collections` | `client.databases.list_mongo_collections(host_id, conn_id, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/databases/{hostId}/connections/{connId}/mongo/console` | `client.databases.run_mongo_console(host_id, conn_id, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/databases/{hostId}/connections/{connId}/mongo/find` | `client.databases.find_mongo_documents(host_id, conn_id, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/databases/{hostId}/connections/{connId}/mongo/indexes` | `client.databases.list_mongo_indexes(host_id, conn_id, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/databases/{hostId}/connections/{connId}/mongo/{action}` | `client.databases.change_mongo_document(host_id, conn_id, action, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/databases/{hostId}/connections/{connId}/query` | `client.databases.query(host_id, conn_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/databases/{hostId}/connections/{connId}/redis/console` | `client.databases.run_redis_command(host_id, conn_id, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/databases/{hostId}/connections/{connId}/redis/key` | `client.databases.get_redis_key(host_id, conn_id, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/databases/{hostId}/connections/{connId}/redis/keys` | `client.databases.list_redis_keys(host_id, conn_id, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/databases/{hostId}/connections/{connId}/redis/write` | `client.databases.write_redis_key(host_id, conn_id, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/databases/{hostId}/connections/{connId}/routines` | `client.databases.list_routines(host_id, conn_id, **params)` | 26.10.6 |  |  |
| POST | `/plugin-api/databases/{hostId}/connections/{connId}/row` | `client.databases.insert_row(host_id, conn_id, **params)` | 26.10.5 |  |  |
| PUT | `/plugin-api/databases/{hostId}/connections/{connId}/row` | `client.databases.update_row(host_id, conn_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/databases/{hostId}/connections/{connId}/row/delete` | `client.databases.delete_row(host_id, conn_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/databases/{hostId}/connections/{connId}/rows` | `client.databases.read_rows(host_id, conn_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/databases/{hostId}/connections/{connId}/tables` | `client.databases.list_tables(host_id, conn_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/databases/{hostId}/tools` | `client.databases.list_tools(host_id)` | 26.10.5 |  |  |

</details>

<details>
<summary><code>client.dns</code> (32 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/dns/accounts` | `client.dns.list_accounts()` | 26.11.1 |  |  |
| POST | `/plugin-api/dns/accounts` | `client.dns.create_account(**params)` | 26.11.1 |  |  |
| GET | `/plugin-api/dns/accounts/{accountId}/zones/{zoneId}/export` | `client.dns.export_zone(account_id, zone_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/dns/accounts/{accountId}/zones/{zoneId}/health` | `client.dns.get_zone_health(account_id, zone_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/dns/accounts/{accountId}/zones/{zoneId}/health` | `client.dns.check_zone_health(account_id, zone_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/dns/accounts/{accountId}/zones/{zoneId}/import` | `client.dns.import_zone(account_id, zone_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/dns/accounts/{accountId}/zones/{zoneId}/propagation` | `client.dns.check_zone_propagation(account_id, zone_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/dns/accounts/{accountId}/zones/{zoneId}/records` | `client.dns.list_zone_records(account_id, zone_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/dns/accounts/{accountId}/zones/{zoneId}/records` | `client.dns.create_zone_record(account_id, zone_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/dns/accounts/{accountId}/zones/{zoneId}/records/{recordId}` | `client.dns.delete_zone_record(account_id, zone_id, record_id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/dns/accounts/{accountId}/zones/{zoneId}/records/{recordId}` | `client.dns.update_zone_record(account_id, zone_id, record_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/dns/accounts/{accountId}/zones/{zoneId}/snapshots` | `client.dns.list_zone_snapshots(account_id, zone_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/dns/accounts/{accountId}/zones/{zoneId}/snapshots` | `client.dns.create_zone_snapshot(account_id, zone_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/dns/accounts/{id}` | `client.dns.delete_account(id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/dns/accounts/{id}` | `client.dns.update_account(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/dns/accounts/{id}/test` | `client.dns.test_account(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/dns/domains` | `client.dns.list_domains()` | 26.11.1 |  |  |
| POST | `/plugin-api/dns/domains` | `client.dns.create_domain(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/dns/domains/refresh` | `client.dns.refresh_domains(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/dns/domains/{id}` | `client.dns.delete_domain(id)` | 26.11.1 |  |  |
| GET | `/plugin-api/dns/hosts` | `client.dns.list_hosts()` | 26.11.1 |  |  |
| GET | `/plugin-api/dns/links` | `client.dns.list_links()` | 26.11.1 |  |  |
| POST | `/plugin-api/dns/links` | `client.dns.create_link(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/dns/links/{id}` | `client.dns.delete_link(id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/dns/links/{id}` | `client.dns.update_link(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/dns/links/{id}/sync` | `client.dns.sync_link(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/dns/providers` | `client.dns.list_providers()` | 26.11.1 |  |  |
| DELETE | `/plugin-api/dns/snapshots/{id}` | `client.dns.delete_snapshot(id)` | 26.11.1 |  |  |
| GET | `/plugin-api/dns/snapshots/{id}/diff` | `client.dns.get_snapshot_diff(id)` | 26.11.1 |  |  |
| POST | `/plugin-api/dns/snapshots/{id}/restore` | `client.dns.restore_snapshot(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/dns/summary` | `client.dns.get_summary()` | 26.11.1 |  |  |
| GET | `/plugin-api/dns/zones` | `client.dns.list_zones()` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.docker</code> (37 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/docker/containers/{sessionId}` | `client.docker.list_containers(session_id, **params)` | 2.8.0 |  |  |
| GET | `/docker/containers/{sessionId}/{containerId}` | `client.docker.get_container(session_id, container_id)` | 2.8.0 |  |  |
| GET | `/docker/containers/{sessionId}/{containerId}/logs` | `client.docker.get_container_logs(session_id, container_id, **params)` | 2.8.0 |  |  |
| POST | `/docker/containers/{sessionId}/{containerId}/pause` | `client.docker.pause(session_id, container_id)` | 2.8.0 |  |  |
| DELETE | `/docker/containers/{sessionId}/{containerId}/remove` | `client.docker.remove_container(session_id, container_id, **params)` | 2.8.0 |  |  |
| POST | `/docker/containers/{sessionId}/{containerId}/restart` | `client.docker.restart(session_id, container_id)` | 2.8.0 |  |  |
| POST | `/docker/containers/{sessionId}/{containerId}/start` | `client.docker.start(session_id, container_id)` | 2.8.0 |  |  |
| GET | `/docker/containers/{sessionId}/{containerId}/stats` | `client.docker.get_container_stats(session_id, container_id)` | 2.8.0 |  |  |
| POST | `/docker/containers/{sessionId}/{containerId}/stop` | `client.docker.stop(session_id, container_id)` | 2.8.0 |  |  |
| POST | `/docker/containers/{sessionId}/{containerId}/unpause` | `client.docker.unpause(session_id, container_id)` | 2.8.0 |  |  |
| POST | `/docker/ssh/connect` | `client.docker.connect(**params)` | 2.8.0 |  |  |
| POST | `/docker/ssh/connect-totp` | `client.docker.connect_totp(**params)` | 2.8.0 |  |  |
| POST | `/docker/ssh/connect-warpgate` | `client.docker.connect_warpgate(**params)` | 2.8.0 | 2.9.0 |  |
| POST | `/docker/ssh/disconnect` | `client.docker.disconnect(**params)` | 2.8.0 |  |  |
| POST | `/docker/ssh/keepalive` | `client.docker.keepalive(**params)` | 2.8.0 |  |  |
| GET | `/docker/ssh/status` | `client.docker.get_status(**params)` | 2.8.0 |  |  |
| GET | `/docker/validate/{sessionId}` | `client.docker.validate_session(session_id)` | 2.8.0 |  |  |
| POST | `/plugin-api/docker/containers/{sessionId}/{containerId}/{action}` | `client.docker.run_container_action(session_id, container_id, action, **params)` | 2.9.0 |  |  |
| GET | `/plugin-api/docker/images/{sessionId}` | `client.docker.list_images(session_id)` | 26.11.3 |  |  |
| GET | `/plugin-api/docker/inspect/{sessionId}/{kind}` | `client.docker.inspect_resource(session_id, kind, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/docker/networks/{sessionId}` | `client.docker.list_networks(session_id)` | 26.11.3 |  |  |
| POST | `/plugin-api/docker/resources/{sessionId}/{action}` | `client.docker.run_resource_action(session_id, action, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/docker/ssh/connect-browser-sign-in` | `client.docker.connect_browser_sign_in(**params)` | 2.9.0 |  |  |
| GET | `/plugin-api/docker/stacks-status` | `client.docker.get_stacks_status()` | 26.10.5 |  |  |
| GET | `/plugin-api/docker/stacks/{sessionId}` | `client.docker.list_stacks(session_id)` | 26.10.5 |  |  |
| POST | `/plugin-api/docker/stacks/{sessionId}` | `client.docker.create_stack(session_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/docker/stacks/{sessionId}/validate` | `client.docker.validate_stack(session_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/docker/stacks/{sessionId}/{stackName}` | `client.docker.get_stack(session_id, stack_name)` | 26.10.5 |  |  |
| POST | `/plugin-api/docker/stacks/{sessionId}/{stackName}/action` | `client.docker.run_stack_action(session_id, stack_name, **params)` | 26.10.5 |  |  |
| PUT | `/plugin-api/docker/stacks/{sessionId}/{stackName}/compose` | `client.docker.update_stack_compose(session_id, stack_name, **params)` | 26.10.5 |  |  |
| PUT | `/plugin-api/docker/stacks/{sessionId}/{stackName}/env` | `client.docker.update_stack_env(session_id, stack_name, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/docker/stacks/{sessionId}/{stackName}/logs` | `client.docker.get_stack_logs(session_id, stack_name, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/docker/summary` | `client.docker.get_summary(**params)` | 26.10.5 |  |  |
| GET | `/plugin-api/docker/tree` | `client.docker.get_tree(**params)` | 26.11.3 |  |  |
| GET | `/plugin-api/docker/updates/{sessionId}` | `client.docker.check_updates(session_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/docker/updates/{sessionId}/{containerId}` | `client.docker.update_container(session_id, container_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/docker/volumes/{sessionId}` | `client.docker.list_volumes(session_id)` | 26.11.3 |  |  |

</details>

<details>
<summary><code>client.encryption</code> (5 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/encryption/initialize` | `client.encryption.initialize()` | 2.8.0 |  |  |
| POST | `/encryption/regenerate` | `client.encryption.regenerate()` | 2.8.0 |  |  |
| POST | `/encryption/regenerate-jwt` | `client.encryption.regenerate_jwt()` | 2.8.0 |  |  |
| POST | `/encryption/rotate-key` | `client.encryption.rotate_key(**params)` | 26.11.2 |  |  |
| GET | `/encryption/status` | `client.encryption.get_status()` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.file_manager</code> (68 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/plugin-api/file-manager/connect-browser-sign-in` | `client.file_manager.connect_browser_sign_in(**params)` | 2.9.0 |  |  |
| POST | `/plugin-api/file-manager/deleteItems` | `client.file_manager.delete_items(**params)` | 26.10.5 |  |  |
| POST | `/plugin-api/file-manager/deleteItems/cancel` | `client.file_manager.cancel_delete_items(**params)` | 26.10.5 |  |  |
| POST | `/plugin-api/file-manager/dirSizes` | `client.file_manager.get_dir_sizes(**params)` | 26.12.0 |  |  |
| POST | `/plugin-api/file-manager/downloadCheck` | `client.file_manager.check_download(**params)` | 26.12.0 |  |  |
| POST | `/plugin-api/file-manager/downloadFileStream` | `client.file_manager.download_file_stream(**params)` | 2.9.0 |  |  |
| POST | `/plugin-api/file-manager/downloadFolderCheck` | `client.file_manager.check_folder_download(**params)` | 26.12.1 |  |  |
| POST | `/plugin-api/file-manager/downloadFolderStream` | `client.file_manager.download_folder_stream(**params)` | 26.12.1 |  |  |
| POST | `/plugin-api/file-manager/extractArchive/start` | `client.file_manager.start_archive_extraction(**params)` | 26.11.2 |  |  |
| GET | `/plugin-api/file-manager/extractArchive/status/{operationId}` | `client.file_manager.get_archive_extraction_status(operation_id)` | 26.11.2 |  |  |
| POST | `/plugin-api/file-manager/properties` | `client.file_manager.get_properties(**params)` | 26.12.0 |  |  |
| POST | `/plugin-api/file-manager/uploadFileChunk` | `client.file_manager.upload_file_chunk(**params)` | 2.9.0 |  |  |
| POST | `/plugin-api/file-manager/uploadFileStream` | `client.file_manager.upload_file_stream(file, **params)` | 2.9.0 |  |  |
| POST | `/plugin-api/file-manager/{protocol}/connect` | `client.file_manager.protocol_connect(protocol, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/file-manager/{protocol}/createFile` | `client.file_manager.protocol_create_file(protocol, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/file-manager/{protocol}/createFolder` | `client.file_manager.protocol_create_folder(protocol, **params)` | 26.11.3 |  |  |
| DELETE | `/plugin-api/file-manager/{protocol}/deleteItem` | `client.file_manager.protocol_delete_item(protocol, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/file-manager/{protocol}/deleteItems` | `client.file_manager.protocol_delete_items(protocol, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/file-manager/{protocol}/deleteItems/cancel` | `client.file_manager.protocol_cancel_delete_items(protocol, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/file-manager/{protocol}/disconnect` | `client.file_manager.protocol_disconnect(protocol, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/file-manager/{protocol}/downloadFile` | `client.file_manager.protocol_download_file(protocol, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/file-manager/{protocol}/downloadFileStream` | `client.file_manager.protocol_download_file_stream(protocol, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/file-manager/{protocol}/identifySymlink` | `client.file_manager.protocol_identify_symlink(protocol, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/file-manager/{protocol}/keepalive` | `client.file_manager.protocol_keepalive(protocol, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/file-manager/{protocol}/listFiles` | `client.file_manager.protocol_list_files(protocol, **params)` | 26.11.3 |  |  |
| PUT | `/plugin-api/file-manager/{protocol}/moveItem` | `client.file_manager.protocol_move_item(protocol, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/file-manager/{protocol}/readFile` | `client.file_manager.protocol_read_file(protocol, **params)` | 26.11.3 |  |  |
| PUT | `/plugin-api/file-manager/{protocol}/renameItem` | `client.file_manager.protocol_rename_item(protocol, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/file-manager/{protocol}/resolvePath` | `client.file_manager.protocol_resolve_path(protocol, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/file-manager/{protocol}/status` | `client.file_manager.protocol_status(protocol, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/file-manager/{protocol}/uploadFileStream` | `client.file_manager.protocol_upload_file_stream(protocol, file, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/file-manager/{protocol}/writeFile` | `client.file_manager.protocol_write_file(protocol, **params)` | 26.11.3 |  |  |
| GET | `/ssh/file_manager/ssh/activeTransfers` | `client.file_manager.list_active_transfers()` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/changePermissions` | `client.file_manager.change_permissions(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/compressFiles` | `client.file_manager.compress_files(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/connect` | `client.file_manager.connect(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/connect-totp` | `client.file_manager.connect_totp(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/connect-warpgate` | `client.file_manager.connect_warpgate(**params)` | 2.8.0 | 2.9.0 |  |
| POST | `/ssh/file_manager/ssh/copyItem` | `client.file_manager.copy_item(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/createFile` | `client.file_manager.create_file(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/createFolder` | `client.file_manager.create_folder(**params)` | 2.8.0 |  |  |
| DELETE | `/ssh/file_manager/ssh/deleteItem` | `client.file_manager.delete_item(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/disconnect` | `client.file_manager.disconnect(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/downloadFile` | `client.file_manager.download_file(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/executeFile` | `client.file_manager.execute_file(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/extractArchive` | `client.file_manager.extract_archive(**params)` | 2.8.0 |  |  |
| GET | `/ssh/file_manager/ssh/identifySymlink` | `client.file_manager.identify_symlink(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/keepalive` | `client.file_manager.keepalive(**params)` | 2.8.0 |  |  |
| GET | `/ssh/file_manager/ssh/listFiles` | `client.file_manager.list_files(**params)` | 2.8.0 |  |  |
| PUT | `/ssh/file_manager/ssh/moveItem` | `client.file_manager.move_item(**params)` | 2.8.0 |  |  |
| GET | `/ssh/file_manager/ssh/readFile` | `client.file_manager.read_file(**params)` | 2.8.0 |  |  |
| PUT | `/ssh/file_manager/ssh/renameItem` | `client.file_manager.rename_item(**params)` | 2.8.0 |  |  |
| GET | `/ssh/file_manager/ssh/resolvePath` | `client.file_manager.resolve_path(**params)` | 2.8.0 |  |  |
| GET | `/ssh/file_manager/ssh/status` | `client.file_manager.status(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/transferCancel/{transferId}` | `client.file_manager.cancel_transfer(transfer_id)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/transferCleanup/{transferId}` | `client.file_manager.cleanup_transfer(transfer_id)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/transferMethodPreview` | `client.file_manager.transfer_method_preview(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/transferRetry/{transferId}` | `client.file_manager.retry_transfer(transfer_id)` | 2.8.0 |  |  |
| GET | `/ssh/file_manager/ssh/transferStatus/{transferId}` | `client.file_manager.get_transfer_status(transfer_id)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/transferToHost` | `client.file_manager.transfer_to_host(**params)` | 2.8.0 |  |  |
| DELETE | `/ssh/file_manager/ssh/trash` | `client.file_manager.empty_trash()` | 2.8.0 |  |  |
| GET | `/ssh/file_manager/ssh/trash` | `client.file_manager.list_trash()` | 2.8.0 |  |  |
| PUT | `/ssh/file_manager/ssh/trash-retention` | `client.file_manager.set_trash_retention(**params)` | 2.8.0 |  |  |
| DELETE | `/ssh/file_manager/ssh/trash/{id}` | `client.file_manager.delete_trash_item(id)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/trash/{id}/restore` | `client.file_manager.restore_trash_item(id)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/uploadFile` | `client.file_manager.upload_file(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/ssh/writeFile` | `client.file_manager.write_file(**params)` | 2.8.0 |  |  |
| POST | `/ssh/file_manager/sudo-password` | `client.file_manager.sudo_password(**params)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.firewall</code> (28 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/firewall/fleets` | `client.firewall.list_fleets()` | 26.11.1 |  |  |
| GET | `/plugin-api/firewall/rulesets` | `client.firewall.list_rulesets()` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/rulesets` | `client.firewall.create_ruleset(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/firewall/rulesets/{id}` | `client.firewall.delete_ruleset(id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/firewall/rulesets/{id}` | `client.firewall.update_ruleset(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/rulesets/{id}/apply` | `client.firewall.apply_ruleset(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/firewall/rulesets/{id}/drift` | `client.firewall.get_ruleset_drift(id)` | 26.11.1 |  |  |
| GET | `/plugin-api/firewall/summary` | `client.firewall.get_summary(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/{hostId}/default-zone` | `client.firewall.set_default_zone(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/{hostId}/defaults` | `client.firewall.set_default_policies(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/{hostId}/disable` | `client.firewall.disable(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/{hostId}/enable` | `client.firewall.enable(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/firewall/{hostId}/fail2ban` | `client.firewall.get_fail2ban(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/{hostId}/fail2ban/ban` | `client.firewall.ban_address(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/{hostId}/fail2ban/start` | `client.firewall.start_fail2ban(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/{hostId}/fail2ban/unban` | `client.firewall.unban_address(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/{hostId}/install` | `client.firewall.install(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/firewall/{hostId}/pending` | `client.firewall.get_pending_change(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/{hostId}/pending/keep` | `client.firewall.keep_pending_change(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/{hostId}/pending/undo` | `client.firewall.undo_pending_change(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/firewall/{hostId}/raw` | `client.firewall.get_raw_output(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/{hostId}/rules` | `client.firewall.create_rule(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/firewall/{hostId}/rules/{ruleId}` | `client.firewall.delete_rule(host_id, rule_id, **params)` | 26.11.1 |  |  |
| PUT | `/plugin-api/firewall/{hostId}/rules/{ruleId}` | `client.firewall.update_rule(host_id, rule_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/firewall/{hostId}/status` | `client.firewall.get_status(host_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/firewall/{hostId}/watch` | `client.firewall.get_watch(host_id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/firewall/{hostId}/watch` | `client.firewall.update_watch(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/firewall/{hostId}/zones/{zone}/target` | `client.firewall.set_zone_target(host_id, zone, **params)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.fleets</code> (16 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/fleets` | `client.fleets.list()` | 2.8.0 |  |  |
| POST | `/fleets` | `client.fleets.create(**params)` | 2.8.0 |  |  |
| DELETE | `/fleets/{id}` | `client.fleets.delete(id)` | 2.8.0 |  |  |
| PATCH | `/fleets/{id}` | `client.fleets.update(id, **params)` | 2.8.0 |  |  |
| POST | `/fleets/{id}/execute` | `client.fleets.execute(id, **params)` | 2.8.0 |  |  |
| GET | `/fleets/{id}/inventory` | `client.fleets.get_inventory(id)` | 2.8.0 |  |  |
| POST | `/fleets/{id}/inventory` | `client.fleets.refresh_inventory(id)` | 2.8.0 |  |  |
| GET | `/fleets/{id}/members` | `client.fleets.list_members(id)` | 2.8.0 |  |  |
| POST | `/fleets/{id}/members` | `client.fleets.add_member(id, **params)` | 2.8.0 |  |  |
| DELETE | `/fleets/{id}/members/{hostId}` | `client.fleets.remove_member(id, host_id)` | 2.8.0 |  |  |
| POST | `/fleets/{id}/packages` | `client.fleets.packages_action(id, **params)` | 2.8.0 |  |  |
| POST | `/fleets/{id}/share` | `client.fleets.share(id, **params)` | 2.8.0 |  |  |
| POST | `/fleets/{id}/transfer/pull` | `client.fleets.transfer_pull(id, **params)` | 2.8.0 |  |  |
| POST | `/fleets/{id}/transfer/push` | `client.fleets.transfer_push(id, file, **params)` | 2.8.0 |  |  |
| GET | `/plugin-api/fleets/share-targets/roles` | `client.fleets.list_share_target_roles()` | 2.9.0 |  |  |
| GET | `/plugin-api/fleets/share-targets/users` | `client.fleets.list_share_target_users()` | 2.9.0 |  |  |

</details>

<details>
<summary><code>client.git</code> (29 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/git/summary` | `client.git.get_summary(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/clone` | `client.git.clone(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/git/{hostId}/discover` | `client.git.discover_repos(host_id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/git/{hostId}/repo/auto` | `client.git.update_auto_pull(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repo/auto/run` | `client.git.run_auto_pull(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/git/{hostId}/repo/branch` | `client.git.delete_branch(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repo/branch` | `client.git.create_branch(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/git/{hostId}/repo/branches` | `client.git.list_branches(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repo/checkout` | `client.git.checkout(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/git/{hostId}/repo/commit` | `client.git.get_commit(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repo/commit` | `client.git.commit(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/git/{hostId}/repo/diff` | `client.git.get_diff(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repo/discard` | `client.git.discard_changes(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repo/fetch` | `client.git.fetch(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/git/{hostId}/repo/log` | `client.git.get_log(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repo/merge` | `client.git.merge(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repo/pull` | `client.git.pull(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repo/push` | `client.git.push(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/git/{hostId}/repo/remotes` | `client.git.list_remotes(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repo/reset` | `client.git.reset(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repo/stage` | `client.git.stage(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repo/stash` | `client.git.stash(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/git/{hostId}/repo/stashes` | `client.git.list_stashes(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/git/{hostId}/repo/status` | `client.git.get_repo_status(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repo/unstage` | `client.git.unstage(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/git/{hostId}/repos` | `client.git.remove_repo(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/git/{hostId}/repos` | `client.git.list_repos(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/git/{hostId}/repos` | `client.git.add_repos(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/git/{hostId}/status` | `client.git.get_status(host_id)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.guacamole</code> (16 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/guacamole/connect-host/{hostId}` | `client.guacamole.connect_host(host_id, **params)` | 2.8.0 |  |  |
| GET | `/guacamole/connection/{connectId}` | `client.guacamole.get_connection(connect_id)` | 2.8.0 |  |  |
| GET | `/guacamole/status` | `client.guacamole.get_status()` | 2.8.0 |  |  |
| POST | `/guacamole/token` | `client.guacamole.create_token(**params)` | 2.8.0 |  |  |
| GET | `/plugin-api/remote-desktop/guacd-host/{hostId}` | `client.guacamole.get_guacd_host(host_id)` | 26.10.0 |  |  |
| PUT | `/plugin-api/remote-desktop/guacd-host/{hostId}` | `client.guacamole.update_guacd_host(host_id, **params)` | 26.10.0 |  |  |
| GET | `/plugin-api/remote-desktop/live-sessions` | `client.guacamole.list_live_sessions()` | 26.11.1 |  |  |
| GET | `/plugin-api/remote-desktop/moonlight/hosts` | `client.guacamole.list_moonlight_hosts()` | 26.11.1 |  |  |
| POST | `/plugin-api/remote-desktop/moonlight/hosts` | `client.guacamole.create_moonlight_host(**params)` | 26.11.1 |  |  |
| GET | `/plugin-api/remote-desktop/moonlight/hosts/{id}/apps` | `client.guacamole.list_moonlight_host_apps(id)` | 26.11.1 |  |  |
| POST | `/plugin-api/remote-desktop/moonlight/hosts/{id}/pair` | `client.guacamole.pair_moonlight_host(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/remote-desktop/moonlight/launch/{hostId}` | `client.guacamole.launch_moonlight(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/remote-desktop/moonlight/pair/{job}` | `client.guacamole.get_moonlight_pairing(job)` | 26.11.1 |  |  |
| GET | `/plugin-api/remote-desktop/moonlight/status` | `client.guacamole.get_moonlight_status()` | 26.11.1 |  |  |
| GET | `/plugin-api/remote-desktop/sessions/{sessionId}/recording` | `client.guacamole.get_session_recording(session_id)` | 26.10.6 |  |  |
| POST | `/plugin-api/remote-desktop/sessions/{sessionId}/recording` | `client.guacamole.set_session_recording(session_id, **params)` | 26.10.6 |  |  |

</details>

<details>
<summary><code>client.homepage</code> (11 operations, 6 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/homepage/favicon` | `client.homepage.get_favicon(**params)` | 2.8.0 |  |  |
| GET | `/homepage/items` | `client.homepage.list_items()` | 2.8.0 |  | ✅ |
| POST | `/homepage/items` | `client.homepage.create_item(**params)` | 2.8.0 |  | ✅ |
| DELETE | `/homepage/items/{id}` | `client.homepage.delete_item(id)` | 2.8.0 |  | ✅ |
| PUT | `/homepage/items/{id}` | `client.homepage.update_item(id, **params)` | 2.8.0 |  | ✅ |
| GET | `/homepage/layout` | `client.homepage.get_layout()` | 2.8.0 |  | ✅ |
| PUT | `/homepage/layout` | `client.homepage.set_layout(**params)` | 2.8.0 |  | ✅ |
| GET | `/homepage/ping` | `client.homepage.ping(**params)` | 2.8.0 |  |  |
| GET | `/homepage/proxy` | `client.homepage.proxy(**params)` | 2.8.0 |  |  |
| GET | `/homepage/rss` | `client.homepage.rss(**params)` | 2.8.0 |  |  |
| POST | `/plugin-api/homepage/items/{id}/view` | `client.homepage.view_item(id, **params)` | 26.11.2 |  |  |

</details>

<details>
<summary><code>client.host_file_manager</code> (9 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| DELETE | `/host/file_manager/pinned` | `client.host_file_manager.remove_pinned(**params)` | 2.8.0 |  |  |
| GET | `/host/file_manager/pinned` | `client.host_file_manager.list_pinned(**params)` | 2.8.0 |  |  |
| POST | `/host/file_manager/pinned` | `client.host_file_manager.add_pinned(**params)` | 2.8.0 |  |  |
| DELETE | `/host/file_manager/recent` | `client.host_file_manager.clear_recent(**params)` | 2.8.0 |  |  |
| GET | `/host/file_manager/recent` | `client.host_file_manager.list_recent(**params)` | 2.8.0 |  |  |
| POST | `/host/file_manager/recent` | `client.host_file_manager.add_recent(**params)` | 2.8.0 |  |  |
| DELETE | `/host/file_manager/shortcuts` | `client.host_file_manager.remove_shortcut(**params)` | 2.8.0 |  |  |
| GET | `/host/file_manager/shortcuts` | `client.host_file_manager.list_shortcuts(**params)` | 2.8.0 |  |  |
| POST | `/host/file_manager/shortcuts` | `client.host_file_manager.add_shortcut(**params)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.hosts</code> (53 operations, 5 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| DELETE | `/host/autostart/disable` | `client.hosts.disable_autostart(**params)` | 2.8.0 | 2.9.0 |  |
| POST | `/host/autostart/enable` | `client.hosts.enable_autostart(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/host/autostart/status` | `client.hosts.get_autostart_status()` | 2.8.0 | 2.9.0 |  |
| POST | `/host/bulk-import` | `client.hosts.bulk_import(**params)` | 2.8.0 |  |  |
| PATCH | `/host/bulk-update` | `client.hosts.bulk_update(**params)` | 2.8.0 |  |  |
| DELETE | `/host/command-history` | `client.hosts.clear_command_history(**params)` | 2.8.0 |  |  |
| GET | `/host/command-history/{hostId}` | `client.hosts.get_command_history(host_id)` | 2.8.0 |  |  |
| GET | `/host/db/host` | `client.hosts.list()` | 2.8.0 |  | ✅ |
| POST | `/host/db/host` | `client.hosts.create(**params)` | 2.8.0 |  | ✅ |
| DELETE | `/host/db/host/{id}` | `client.hosts.delete(id)` | 2.8.0 |  | ✅ |
| GET | `/host/db/host/{id}` | `client.hosts.retrieve(id)` | 2.8.0 |  | ✅ |
| PUT | `/host/db/host/{id}` | `client.hosts.update(id, **params)` | 2.8.0 |  | ✅ |
| GET | `/host/db/host/{id}/device-auth/{protocol}` | `client.hosts.get_host_device_auth(id, protocol)` | 26.11.1 |  |  |
| PUT | `/host/db/host/{id}/device-auth/{protocol}` | `client.hosts.update_host_device_auth(id, protocol, **params)` | 26.11.1 |  |  |
| GET | `/host/db/host/{id}/export` | `client.hosts.export(id)` | 2.8.0 |  |  |
| GET | `/host/db/host/{id}/local-connection-auth` | `client.hosts.get_local_connection_auth(id)` | 2.8.0 |  |  |
| GET | `/host/db/host/{id}/password` | `client.hosts.get_password(id, **params)` | 2.8.0 |  |  |
| POST | `/host/db/host/{id}/reset-defaults` | `client.hosts.reset_to_defaults(id, **params)` | 2.9.0 |  |  |
| PATCH | `/host/db/host/{id}/terminal-config` | `client.hosts.update_terminal_config(id, **params)` | 2.8.0 | 2.9.0 |  |
| POST | `/host/db/host/{id}/wake` | `client.hosts.wake(id)` | 2.8.0 |  |  |
| GET | `/host/db/hosts/export` | `client.hosts.export_all(**params)` | 2.8.0 |  |  |
| POST | `/host/db/proxy/test` | `client.hosts.test_proxy(**params)` | 2.8.0 |  |  |
| GET | `/host/defaults/admin` | `client.hosts.get_admin_defaults()` | 2.9.0 |  |  |
| PUT | `/host/defaults/admin` | `client.hosts.update_admin_defaults(**params)` | 2.9.0 |  |  |
| POST | `/host/defaults/folders` | `client.hosts.create_folder_defaults(**params)` | 2.9.0 |  |  |
| GET | `/host/defaults/folders/{folderId}` | `client.hosts.get_folder_defaults(folder_id)` | 2.9.0 |  |  |
| PUT | `/host/defaults/folders/{folderId}` | `client.hosts.update_folder_defaults(folder_id, **params)` | 2.9.0 |  |  |
| GET | `/host/defaults/jobs/{id}` | `client.hosts.get_defaults_job(id)` | 2.9.0 |  |  |
| POST | `/host/defaults/preview` | `client.hosts.preview_defaults(**params)` | 2.9.0 |  |  |
| GET | `/host/defaults/resolve` | `client.hosts.resolve_defaults(**params)` | 2.9.0 |  |  |
| GET | `/host/defaults/user` | `client.hosts.get_user_defaults()` | 2.9.0 |  |  |
| PUT | `/host/defaults/user` | `client.hosts.update_user_defaults(**params)` | 2.9.0 |  |  |
| GET | `/host/device-auth/folder/{protocol}` | `client.hosts.get_folder_device_auth(protocol, **params)` | 26.11.1 |  |  |
| PUT | `/host/device-auth/folder/{protocol}` | `client.hosts.update_folder_device_auth(protocol, **params)` | 26.11.1 |  |  |
| POST | `/host/enroll` | `client.hosts.enroll(**params)` | 2.8.0 |  |  |
| GET | `/host/folders` | `client.hosts.list_folders()` | 2.8.0 |  |  |
| PUT | `/host/folders/metadata` | `client.hosts.update_folder_metadata(**params)` | 2.8.0 |  |  |
| PUT | `/host/folders/rename` | `client.hosts.rename_folder(**params)` | 2.8.0 |  |  |
| PUT | `/host/folders/reorder` | `client.hosts.reorder_folders(**params)` | 2.8.0 |  |  |
| DELETE | `/host/folders/{name}/hosts` | `client.hosts.remove_hosts_from_folder(name)` | 2.8.0 |  |  |
| GET | `/host/policy` | `client.hosts.get_creation_policy()` | 26.10.3 |  |  |
| POST | `/host/quick-connect` | `client.hosts.quick_connect(**params)` | 2.8.0 |  |  |
| PUT | `/host/reorder` | `client.hosts.reorder(**params)` | 2.8.0 |  |  |
| POST | `/host/ssh-config-import` | `client.hosts.ssh_config_import(**params)` | 2.8.0 |  |  |
| DELETE | `/host/ssh/opkssh/token/{hostId}` | `client.hosts.delete_opkssh_token(host_id)` | 2.8.0 |  |  |
| GET | `/host/ssh/opkssh/token/{hostId}` | `client.hosts.get_opkssh_token(host_id)` | 2.8.0 |  |  |
| GET | `/host/status/settings` | `client.hosts.get_status_settings()` | 2.9.0 |  |  |
| PUT | `/host/status/settings` | `client.hosts.update_status_settings(**params)` | 2.9.0 |  |  |
| GET | `/host/tags` | `client.hosts.list_tags()` | 2.9.1 |  |  |
| PUT | `/host/tags` | `client.hosts.update_tags(**params)` | 2.9.1 |  |  |
| GET | `/host/transfer/recent` | `client.hosts.get_recent_transfer(**params)` | 2.8.0 |  |  |
| POST | `/host/transfer/recent` | `client.hosts.record_recent_transfer(**params)` | 2.8.0 |  |  |
| GET | `/ssh-auth/providers` | `client.hosts.list_auth_providers()` | 2.9.0 |  |  |

</details>

<details>
<summary><code>client.hosts_config</code> (2 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/plugin-api/hosts-config/reload` | `client.hosts_config.reload(**params)` | 26.10.3 |  |  |
| GET | `/plugin-api/hosts-config/status` | `client.hosts_config.get_status()` | 26.10.3 |  |  |

</details>

<details>
<summary><code>client.import_export</code> (9 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/plugin-api/import-export/app-import` | `client.import_export.import_from_app(**params)` | 26.11.3 |  |  |
| DELETE | `/plugin-api/import-export/backup` | `client.import_export.delete_backup()` | 26.11.3 |  |  |
| GET | `/plugin-api/import-export/backup` | `client.import_export.get_backup()` | 26.11.3 |  |  |
| PUT | `/plugin-api/import-export/backup` | `client.import_export.update_backup(**params)` | 26.11.3 |  |  |
| GET | `/plugin-api/import-export/backup/buckets` | `client.import_export.list_backup_buckets(**params)` | 26.11.3 |  |  |
| GET | `/plugin-api/import-export/backup/files` | `client.import_export.list_backup_files()` | 26.11.3 |  |  |
| POST | `/plugin-api/import-export/backup/restore` | `client.import_export.restore_backup(**params)` | 26.11.3 |  |  |
| POST | `/plugin-api/import-export/backup/run` | `client.import_export.run_backup(**params)` | 26.11.3 |  |  |
| POST | `/plugin-api/import-export/bulk-import` | `client.import_export.bulk_import(**params)` | 26.10.3 |  |  |

</details>

<details>
<summary><code>client.instance_settings</code> (46 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/acme-ssl/status` | `client.instance_settings.get_acme_status()` | 2.9.0 |  |  |
| POST | `/users/acme-ssl-request` | `client.instance_settings.acme_ssl_request()` | 2.8.0 |  |  |
| GET | `/users/acme-ssl-settings` | `client.instance_settings.get_acme_ssl_settings()` | 2.8.0 | 2.9.0 |  |
| PATCH | `/users/acme-ssl-settings` | `client.instance_settings.update_acme_ssl_settings(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/users/ai-enabled` | `client.instance_settings.get_ai_enabled()` | 2.8.0 | 2.9.0 |  |
| PATCH | `/users/ai-enabled` | `client.instance_settings.update_ai_enabled(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/users/ai-private-endpoints` | `client.instance_settings.get_ai_private_endpoints()` | 2.8.0 | 2.9.0 |  |
| PATCH | `/users/ai-private-endpoints` | `client.instance_settings.update_ai_private_endpoints(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/users/analytics-enabled` | `client.instance_settings.get_analytics_enabled()` | 2.8.0 | 2.9.0 |  |
| PATCH | `/users/analytics-enabled` | `client.instance_settings.update_analytics_enabled(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/users/audit-forwarding` | `client.instance_settings.get_audit_forwarding()` | 2.8.0 | 26.10.3 |  |
| PATCH | `/users/audit-forwarding` | `client.instance_settings.update_audit_forwarding(**params)` | 2.8.0 | 26.10.3 |  |
| GET | `/users/branding` | `client.instance_settings.get_branding()` | 2.8.0 |  |  |
| PATCH | `/users/branding` | `client.instance_settings.update_branding(**params)` | 2.8.0 | 26.10.3 |  |
| GET | `/users/command-history-enabled` | `client.instance_settings.get_command_history_enabled()` | 2.8.0 | 2.9.0 |  |
| PATCH | `/users/command-history-enabled` | `client.instance_settings.update_command_history_enabled(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/users/guacamole-settings` | `client.instance_settings.get_guacamole_settings()` | 2.8.0 | 2.9.0 |  |
| PATCH | `/users/guacamole-settings` | `client.instance_settings.update_guacamole_settings(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/users/host-defaults` | `client.instance_settings.get_host_defaults()` | 2.8.0 | 2.9.0 |  |
| PATCH | `/users/host-defaults` | `client.instance_settings.update_host_defaults(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/users/log-level` | `client.instance_settings.get_log_level()` | 2.8.0 |  |  |
| PATCH | `/users/log-level` | `client.instance_settings.update_log_level(**params)` | 2.8.0 |  |  |
| POST | `/users/manual-ssl-upload` | `client.instance_settings.manual_ssl_upload(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/users/oidc-auto-provision` | `client.instance_settings.get_oidc_auto_provision()` | 2.8.0 |  |  |
| PATCH | `/users/oidc-auto-provision` | `client.instance_settings.update_oidc_auto_provision(**params)` | 2.8.0 |  |  |
| DELETE | `/users/oidc-config` | `client.instance_settings.delete_oidc_config()` | 2.8.0 | 2.9.0 |  |
| GET | `/users/oidc-config` | `client.instance_settings.get_oidc_config()` | 2.8.0 | 2.9.0 |  |
| POST | `/users/oidc-config` | `client.instance_settings.set_oidc_config(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/users/oidc-config/admin` | `client.instance_settings.get_oidc_config_admin()` | 2.8.0 | 2.9.0 |  |
| GET | `/users/oidc-silent-login-default` | `client.instance_settings.get_oidc_silent_login_default()` | 2.8.0 | 2.9.0 |  |
| PATCH | `/users/oidc-silent-login-default` | `client.instance_settings.update_oidc_silent_login_default(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/users/password-login-allowed` | `client.instance_settings.get_password_login_allowed()` | 2.8.0 |  |  |
| PATCH | `/users/password-login-allowed` | `client.instance_settings.update_password_login_allowed(**params)` | 2.8.0 |  |  |
| GET | `/users/password-reset-allowed` | `client.instance_settings.get_password_reset_allowed()` | 2.8.0 |  |  |
| PATCH | `/users/password-reset-allowed` | `client.instance_settings.update_password_reset_allowed(**params)` | 2.8.0 |  |  |
| GET | `/users/registration-allowed` | `client.instance_settings.get_registration_allowed()` | 2.8.0 |  |  |
| PATCH | `/users/registration-allowed` | `client.instance_settings.update_registration_allowed(**params)` | 2.8.0 |  |  |
| GET | `/users/session-sharing-enabled` | `client.instance_settings.get_session_sharing_enabled()` | 2.8.0 | 2.9.0 |  |
| PATCH | `/users/session-sharing-enabled` | `client.instance_settings.update_session_sharing_enabled(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/users/session-timeout` | `client.instance_settings.get_session_timeout()` | 2.8.0 |  |  |
| PATCH | `/users/session-timeout` | `client.instance_settings.update_session_timeout(**params)` | 2.8.0 |  |  |
| GET | `/users/setup-required` | `client.instance_settings.get_setup_required()` | 2.8.0 |  |  |
| GET | `/users/step-ca-settings` | `client.instance_settings.get_step_ca_settings()` | 2.8.0 | 2.9.0 |  |
| PATCH | `/users/step-ca-settings` | `client.instance_settings.update_step_ca_settings(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/users/tailscale-settings` | `client.instance_settings.get_tailscale_settings()` | 2.8.0 | 2.9.0 |  |
| PATCH | `/users/tailscale-settings` | `client.instance_settings.update_tailscale_settings(**params)` | 2.8.0 | 2.9.0 |  |

</details>

<details>
<summary><code>client.ip_kvm</code> (18 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/ip-kvm/devices` | `client.ip_kvm.list_devices()` | 26.11.1 |  |  |
| POST | `/plugin-api/ip-kvm/devices` | `client.ip_kvm.create_device(**params)` | 26.11.1 |  |  |
| GET | `/plugin-api/ip-kvm/devices/by-host/{hostId}` | `client.ip_kvm.get_device_by_host(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/ip-kvm/devices/certificate` | `client.ip_kvm.read_device_certificate(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/ip-kvm/devices/test` | `client.ip_kvm.test_device(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/ip-kvm/devices/{id}` | `client.ip_kvm.delete_device(id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/ip-kvm/devices/{id}` | `client.ip_kvm.update_device(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/ip-kvm/devices/{id}/media` | `client.ip_kvm.get_device_media(id)` | 26.11.1 |  |  |
| POST | `/plugin-api/ip-kvm/devices/{id}/media/eject` | `client.ip_kvm.eject_device_media(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/ip-kvm/devices/{id}/media/fetch` | `client.ip_kvm.fetch_device_media(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/ip-kvm/devices/{id}/media/mount` | `client.ip_kvm.mount_device_media(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/ip-kvm/devices/{id}/paste` | `client.ip_kvm.paste_text(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/ip-kvm/devices/{id}/poll` | `client.ip_kvm.poll_device(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/ip-kvm/devices/{id}/power` | `client.ip_kvm.set_device_power(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/ip-kvm/devices/{id}/session` | `client.ip_kvm.create_device_session(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/ip-kvm/devices/{id}/snapshot` | `client.ip_kvm.get_device_snapshot(id)` | 26.11.1 |  |  |
| POST | `/plugin-api/ip-kvm/devices/{id}/wake` | `client.ip_kvm.wake_device(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/ip-kvm/drivers` | `client.ip_kvm.list_drivers()` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.kubernetes</code> (39 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/kubernetes/contexts/{sessionId}` | `client.kubernetes.list_contexts(session_id)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/crds/{sessionId}` | `client.kubernetes.list_crds(session_id, **params)` | 26.11.3 |  |  |
| DELETE | `/plugin-api/kubernetes/custom/{sessionId}` | `client.kubernetes.delete_custom_resource(session_id, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/kubernetes/custom/{sessionId}` | `client.kubernetes.list_custom_resources(session_id, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/kubernetes/custom/{sessionId}/yaml` | `client.kubernetes.get_custom_resource_yaml(session_id, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/kubernetes/forwards/{sessionId}` | `client.kubernetes.list_forwards(session_id)` | 26.11.3 |  |  |
| POST | `/plugin-api/kubernetes/forwards/{sessionId}` | `client.kubernetes.create_forward(session_id, **params)` | 26.11.3 |  |  |
| DELETE | `/plugin-api/kubernetes/forwards/{sessionId}/{id}` | `client.kubernetes.delete_forward(session_id, id)` | 26.11.3 |  |  |
| GET | `/plugin-api/kubernetes/helm/{sessionId}` | `client.kubernetes.list_helm_releases(session_id, **params)` | 26.10.5 |  |  |
| DELETE | `/plugin-api/kubernetes/helm/{sessionId}/{releaseNamespace}/{release}` | `client.kubernetes.delete_helm_release(session_id, release_namespace, release)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/helm/{sessionId}/{releaseNamespace}/{release}/history` | `client.kubernetes.get_helm_history(session_id, release_namespace, release)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/helm/{sessionId}/{releaseNamespace}/{release}/manifest` | `client.kubernetes.get_helm_manifest(session_id, release_namespace, release)` | 26.10.5 |  |  |
| POST | `/plugin-api/kubernetes/helm/{sessionId}/{releaseNamespace}/{release}/rollback` | `client.kubernetes.rollback_helm_release(session_id, release_namespace, release, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/helm/{sessionId}/{releaseNamespace}/{release}/values` | `client.kubernetes.get_helm_values(session_id, release_namespace, release, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/kubernetes/manifests/{sessionId}/apply` | `client.kubernetes.apply_manifest(session_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/kubernetes/manifests/{sessionId}/diff` | `client.kubernetes.diff_manifest(session_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/kubernetes/manifests/{sessionId}/validate` | `client.kubernetes.validate_manifest(session_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/metrics/{sessionId}/nodes` | `client.kubernetes.list_node_metrics(session_id)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/metrics/{sessionId}/pods` | `client.kubernetes.list_pod_metrics(session_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/metrics/{sessionId}/pods/{name}` | `client.kubernetes.get_pod_metrics(session_id, name, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/namespaces/{sessionId}` | `client.kubernetes.list_namespaces(session_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/resources/{sessionId}/{kind}` | `client.kubernetes.list_resources(session_id, kind, **params)` | 26.10.5 |  |  |
| DELETE | `/plugin-api/kubernetes/resources/{sessionId}/{kind}/{name}` | `client.kubernetes.delete_resource(session_id, kind, name, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/resources/{sessionId}/{kind}/{name}` | `client.kubernetes.get_resource(session_id, kind, name, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/kubernetes/resources/{sessionId}/{kind}/{name}/action` | `client.kubernetes.run_resource_action(session_id, kind, name, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/resources/{sessionId}/{kind}/{name}/events` | `client.kubernetes.list_resource_events(session_id, kind, name, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/resources/{sessionId}/{kind}/{name}/history` | `client.kubernetes.get_resource_history(session_id, kind, name, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/resources/{sessionId}/{kind}/{name}/logs` | `client.kubernetes.get_resource_logs(session_id, kind, name, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/resources/{sessionId}/{kind}/{name}/pods` | `client.kubernetes.list_resource_pods(session_id, kind, name, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/resources/{sessionId}/{kind}/{name}/yaml` | `client.kubernetes.get_resource_yaml(session_id, kind, name, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/kubernetes/secrets/{sessionId}/{name}/reveal` | `client.kubernetes.reveal_secret(session_id, name, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/kubernetes/ssh/connect` | `client.kubernetes.connect(**params)` | 26.10.5 |  |  |
| POST | `/plugin-api/kubernetes/ssh/connect-browser-sign-in` | `client.kubernetes.connect_browser_sign_in(**params)` | 26.10.5 |  |  |
| POST | `/plugin-api/kubernetes/ssh/connect-totp` | `client.kubernetes.connect_totp(**params)` | 26.10.5 |  |  |
| POST | `/plugin-api/kubernetes/ssh/disconnect` | `client.kubernetes.disconnect(**params)` | 26.10.5 |  |  |
| POST | `/plugin-api/kubernetes/ssh/keepalive` | `client.kubernetes.keepalive(**params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/ssh/status` | `client.kubernetes.get_connection_status(**params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/summary` | `client.kubernetes.get_summary(**params)` | 26.10.5 |  |  |
| GET | `/plugin-api/kubernetes/validate/{sessionId}` | `client.kubernetes.validate(session_id)` | 26.10.5 |  |  |

</details>

<details>
<summary><code>client.ldap</code> (4 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/ldap/providers` | `client.ldap.list_providers()` | 2.9.0 |  |  |
| POST | `/plugin-api/ldap/providers` | `client.ldap.create_provider(**params)` | 2.9.0 |  |  |
| DELETE | `/plugin-api/ldap/providers/{id}` | `client.ldap.delete_provider(id)` | 2.9.0 |  |  |
| PUT | `/plugin-api/ldap/providers/{id}` | `client.ldap.update_provider(id, **params)` | 2.9.0 |  |  |

</details>

<details>
<summary><code>client.log_search</code> (9 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/log-search/channels` | `client.log_search.list_channels()` | 26.11.3 |  |  |
| GET | `/plugin-api/log-search/hosts` | `client.log_search.list_hosts()` | 26.11.1 |  |  |
| GET | `/plugin-api/log-search/saved` | `client.log_search.list_saved_searches()` | 26.11.3 |  |  |
| POST | `/plugin-api/log-search/saved` | `client.log_search.create_saved_search(**params)` | 26.11.3 |  |  |
| DELETE | `/plugin-api/log-search/saved/{id}` | `client.log_search.delete_saved_search(id)` | 26.11.3 |  |  |
| PUT | `/plugin-api/log-search/saved/{id}` | `client.log_search.update_saved_search(id, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/log-search/saved/{id}/run` | `client.log_search.run_saved_search(id, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/log-search/search` | `client.log_search.search(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/log-search/search/cancel` | `client.log_search.cancel_search(**params)` | 26.12.0 |  |  |

</details>

<details>
<summary><code>client.login_security</code> (3 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/plugin-api/login-security/activity` | `client.login_security.record_activity(**params)` | 26.10.3 |  |  |
| GET | `/plugin-api/login-security/policy` | `client.login_security.get_policy()` | 26.10.3 |  |  |
| GET | `/plugin-api/login-security/status` | `client.login_security.get_status()` | 26.10.3 |  |  |

</details>

<details>
<summary><code>client.metrics</code> (60 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/clear-connections` | `client.metrics.clear_connections()` | 2.8.0 | 2.9.0 |  |
| GET | `/global-settings` | `client.metrics.get_global_settings()` | 2.8.0 | 2.9.0 |  |
| POST | `/global-settings` | `client.metrics.set_global_settings(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/global-settings/history` | `client.metrics.get_global_settings_history()` | 2.8.0 | 2.9.0 |  |
| POST | `/global-settings/history` | `client.metrics.save_global_settings_history(**params)` | 2.8.0 | 2.9.0 |  |
| POST | `/host-deleted` | `client.metrics.notify_host_deleted(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/host-metrics/managers/cron/{id}` | `client.metrics.get_cron(id)` | 2.8.0 | 26.11.1 |  |
| POST | `/host-metrics/managers/cron/{id}` | `client.metrics.set_cron(id, **params)` | 2.8.0 | 26.11.1 |  |
| GET | `/host-metrics/managers/disk-breakdown/{id}` | `client.metrics.get_disk_breakdown(id)` | 2.8.0 |  |  |
| GET | `/host-metrics/managers/firewall/{id}` | `client.metrics.get_firewall(id)` | 2.8.0 | 26.11.1 |  |
| POST | `/host-metrics/managers/firewall/{id}/persist` | `client.metrics.persist_firewall(id)` | 2.8.0 | 26.11.1 |  |
| POST | `/host-metrics/managers/firewall/{id}/rule` | `client.metrics.add_firewall_rule(id, **params)` | 2.8.0 | 26.11.1 |  |
| GET | `/host-metrics/managers/health/{id}` | `client.metrics.get_health(id)` | 2.8.0 |  |  |
| POST | `/host-metrics/managers/health/{id}/config` | `client.metrics.configure_health(id, **params)` | 2.8.0 |  |  |
| POST | `/host-metrics/managers/health/{id}/run` | `client.metrics.run_health_check(id)` | 2.8.0 |  |  |
| GET | `/host-metrics/managers/logs/{id}` | `client.metrics.get_logs(id, **params)` | 2.8.0 | 26.11.1 |  |
| GET | `/host-metrics/managers/logs/{id}/files` | `client.metrics.list_log_files(id)` | 2.8.0 | 26.11.1 |  |
| GET | `/host-metrics/managers/packages/{id}` | `client.metrics.get_packages(id)` | 2.8.0 | 26.11.1 |  |
| POST | `/host-metrics/managers/packages/{id}/action` | `client.metrics.run_package_action(id, **params)` | 2.8.0 | 26.11.1 |  |
| GET | `/host-metrics/managers/processes/{id}` | `client.metrics.get_processes(id)` | 2.8.0 | 26.11.1 |  |
| POST | `/host-metrics/managers/processes/{id}/signal` | `client.metrics.signal_process(id, **params)` | 2.8.0 | 26.11.1 |  |
| GET | `/host-metrics/managers/services/{id}` | `client.metrics.get_services(id)` | 2.8.0 | 26.11.1 |  |
| POST | `/host-metrics/managers/services/{id}/action` | `client.metrics.run_service_action(id, **params)` | 2.8.0 | 26.11.1 |  |
| GET | `/host-metrics/managers/ssl/{id}` | `client.metrics.get_ssl(id)` | 2.8.0 | 26.11.1 |  |
| POST | `/host-metrics/managers/ssl/{id}/issue` | `client.metrics.issue_ssl(id, **params)` | 2.8.0 | 26.11.1 |  |
| POST | `/host-metrics/managers/ssl/{id}/renew` | `client.metrics.renew_ssl(id, **params)` | 2.8.0 | 26.11.1 |  |
| POST | `/host-metrics/managers/ssl/{id}/revoke` | `client.metrics.revoke_ssl(id, **params)` | 2.8.0 | 26.11.1 |  |
| GET | `/host-metrics/managers/tailscale/{id}` | `client.metrics.get_tailscale(id)` | 2.8.0 |  |  |
| POST | `/host-metrics/managers/tailscale/{id}/action` | `client.metrics.run_tailscale_action(id, **params)` | 2.8.0 |  |  |
| GET | `/host-metrics/managers/timers/{id}` | `client.metrics.get_timers(id)` | 2.8.0 | 26.11.1 |  |
| GET | `/host-metrics/managers/top-memory/{id}` | `client.metrics.get_top_memory(id)` | 2.8.0 |  |  |
| GET | `/host-metrics/managers/users/{id}` | `client.metrics.get_users(id)` | 2.8.0 | 26.11.1 |  |
| POST | `/host-metrics/managers/users/{id}/action` | `client.metrics.run_user_action(id, **params)` | 2.8.0 | 26.11.1 |  |
| GET | `/host-metrics/managers/wireguard/{id}` | `client.metrics.get_wireguard(id)` | 2.8.0 | 26.11.1 |  |
| POST | `/host-metrics/managers/wireguard/{id}/action` | `client.metrics.run_wireguard_action(id, **params)` | 2.8.0 | 26.11.1 |  |
| GET | `/host-metrics/platform/{id}` | `client.metrics.get_platform(id)` | 2.8.0 |  |  |
| GET | `/host-metrics/preferences/{id}` | `client.metrics.get_metrics_preferences(id)` | 2.8.0 |  |  |
| POST | `/host-metrics/preferences/{id}` | `client.metrics.set_metrics_preferences(id, **params)` | 2.8.0 |  |  |
| POST | `/host-updated` | `client.metrics.notify_host_updated(**params)` | 2.8.0 | 2.9.0 |  |
| POST | `/metrics/connect-totp` | `client.metrics.connect_totp(**params)` | 2.8.0 |  |  |
| POST | `/metrics/heartbeat` | `client.metrics.metrics_heartbeat(**params)` | 2.8.0 |  |  |
| GET | `/metrics/history/{id}` | `client.metrics.get_metrics_history(id)` | 2.8.0 |  |  |
| POST | `/metrics/register-viewer` | `client.metrics.register_metrics_viewer(**params)` | 2.8.0 |  |  |
| POST | `/metrics/start/{id}` | `client.metrics.start_metrics(id)` | 2.8.0 |  |  |
| POST | `/metrics/stop/{id}` | `client.metrics.stop_metrics(id, **params)` | 2.8.0 |  |  |
| POST | `/metrics/unregister-viewer` | `client.metrics.unregister_metrics_viewer(**params)` | 2.8.0 |  |  |
| GET | `/metrics/{id}` | `client.metrics.get_metrics(id)` | 2.8.0 |  |  |
| GET | `/plugin-api/host-metrics/export` | `client.metrics.export_config(**params)` | 26.11.1 |  |  |
| GET | `/plugin-api/host-metrics/health/summary` | `client.metrics.get_health_summary()` | 26.10.6 |  |  |
| GET | `/plugin-api/host-metrics/host-metrics/layout-templates` | `client.metrics.list_layout_templates()` | 26.10.6 |  |  |
| POST | `/plugin-api/host-metrics/host-metrics/layout-templates` | `client.metrics.create_layout_template(**params)` | 26.10.6 |  |  |
| GET | `/plugin-api/host-metrics/host-metrics/layout-templates/hosts` | `client.metrics.list_layout_template_hosts()` | 26.10.6 |  |  |
| DELETE | `/plugin-api/host-metrics/host-metrics/layout-templates/{id}` | `client.metrics.delete_layout_template(id)` | 26.10.6 |  |  |
| POST | `/plugin-api/host-metrics/host-metrics/layout-templates/{id}/apply` | `client.metrics.apply_layout_template(id, **params)` | 26.10.6 |  |  |
| GET | `/plugin-api/host-metrics/host-metrics/managers/live/{id}` | `client.metrics.get_live_sample(id)` | 26.10.5 |  |  |
| POST | `/plugin-api/host-metrics/import` | `client.metrics.import_config(**params)` | 26.11.1 |  |  |
| GET | `/plugin-api/host-metrics/metrics/summary` | `client.metrics.get_summary()` | 26.10.5 |  |  |
| POST | `/refresh` | `client.metrics.refresh_polling()` | 2.8.0 |  |  |
| GET | `/status` | `client.metrics.list_statuses(**params)` | 2.8.0 |  |  |
| GET | `/status/{id}` | `client.metrics.get_status(id)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.network_devices</code> (17 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/network-devices/devices` | `client.network_devices.list_devices()` | 26.11.1 |  |  |
| POST | `/plugin-api/network-devices/devices` | `client.network_devices.create_device(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/network-devices/devices/test` | `client.network_devices.test_device(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/network-devices/devices/{id}` | `client.network_devices.delete_device(id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/network-devices/devices/{id}` | `client.network_devices.update_device(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/network-devices/devices/{id}/clients` | `client.network_devices.list_device_clients(id)` | 26.11.1 |  |  |
| GET | `/plugin-api/network-devices/devices/{id}/configs` | `client.network_devices.list_device_configs(id)` | 26.11.3 |  |  |
| POST | `/plugin-api/network-devices/devices/{id}/configs` | `client.network_devices.create_device_config(id, **params)` | 26.11.3 |  |  |
| DELETE | `/plugin-api/network-devices/devices/{id}/configs/{configId}` | `client.network_devices.delete_device_config(id, config_id)` | 26.11.3 |  |  |
| GET | `/plugin-api/network-devices/devices/{id}/configs/{configId}` | `client.network_devices.get_device_config(id, config_id)` | 26.11.3 |  |  |
| GET | `/plugin-api/network-devices/devices/{id}/neighbors` | `client.network_devices.list_device_neighbors(id)` | 26.11.1 |  |  |
| POST | `/plugin-api/network-devices/devices/{id}/poll` | `client.network_devices.poll_device(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/network-devices/devices/{id}/ports/{port}/poe-cycle` | `client.network_devices.cycle_port_poe(id, port, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/network-devices/devices/{id}/ports/{port}/state` | `client.network_devices.set_port_state(id, port, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/network-devices/devices/{id}/reboot` | `client.network_devices.reboot_device(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/network-devices/discover` | `client.network_devices.discover(**params)` | 26.11.1 |  |  |
| GET | `/plugin-api/network-devices/drivers` | `client.network_devices.list_drivers()` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.network_topology</code> (2 operations, 2 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/network-topology` | `client.network_topology.get()` | 2.8.0 |  | ✅ |
| POST | `/network-topology` | `client.network_topology.save(**params)` | 2.8.0 |  | ✅ |

</details>

<details>
<summary><code>client.notes</code> (7 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/notes/folders` | `client.notes.list_folders()` | 26.11.1 |  |  |
| GET | `/plugin-api/notes/notes` | `client.notes.list(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/notes/notes` | `client.notes.create(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/notes/notes/{uid}` | `client.notes.delete(uid)` | 26.11.1 |  |  |
| GET | `/plugin-api/notes/notes/{uid}` | `client.notes.retrieve(uid)` | 26.11.1 |  |  |
| PUT | `/plugin-api/notes/notes/{uid}` | `client.notes.update(uid, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/notes/search` | `client.notes.search(**params)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.object_storage</code> (24 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/object-storage/accounts` | `client.object_storage.list_accounts()` | 26.11.1 |  |  |
| POST | `/plugin-api/object-storage/accounts` | `client.object_storage.create_account(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/object-storage/accounts/{accountId}` | `client.object_storage.delete_account(account_id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/object-storage/accounts/{accountId}` | `client.object_storage.update_account(account_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/object-storage/accounts/{accountId}/buckets` | `client.object_storage.list_buckets(account_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/object-storage/accounts/{accountId}/buckets` | `client.object_storage.create_bucket(account_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}` | `client.object_storage.delete_bucket(account_id, bucket)` | 26.11.1 |  |  |
| POST | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/copy` | `client.object_storage.copy_object(account_id, bucket, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/delete` | `client.object_storage.delete_objects(account_id, bucket, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/download` | `client.object_storage.download_object(account_id, bucket, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/folder` | `client.object_storage.create_folder(account_id, bucket, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/head` | `client.object_storage.get_object_info(account_id, bucket, **params)` | 26.11.1 |  |  |
| PUT | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/limit` | `client.object_storage.update_bucket_limit(account_id, bucket, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/move` | `client.object_storage.move_object(account_id, bucket, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/objects` | `client.object_storage.list_objects(account_id, bucket, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/scan` | `client.object_storage.scan_bucket(account_id, bucket, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/settings` | `client.object_storage.get_bucket_settings(account_id, bucket)` | 26.11.1 |  |  |
| PUT | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/settings/{kind}` | `client.object_storage.update_bucket_setting(account_id, bucket, kind, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/share` | `client.object_storage.share_object(account_id, bucket, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/upload` | `client.object_storage.upload_object(account_id, bucket, file, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/object-storage/accounts/{accountId}/buckets/{bucket}/usage` | `client.object_storage.get_bucket_usage(account_id, bucket)` | 26.11.1 |  |  |
| POST | `/plugin-api/object-storage/accounts/{accountId}/test` | `client.object_storage.test_account(account_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/object-storage/providers` | `client.object_storage.list_providers()` | 26.11.1 |  |  |
| GET | `/plugin-api/object-storage/summary` | `client.object_storage.get_summary()` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.open_tabs</code> (7 operations, 6 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/open-tabs` | `client.open_tabs.list()` | 2.8.0 |  | ✅ |
| POST | `/open-tabs` | `client.open_tabs.upsert(**params)` | 2.8.0 |  | ✅ |
| PUT | `/open-tabs` | `client.open_tabs.replace_all(**params)` | 2.8.0 |  | ✅ |
| GET | `/open-tabs/active-sessions` | `client.open_tabs.list_active_sessions()` | 2.8.0 |  | ✅ |
| GET | `/open-tabs/session-timeout` | `client.open_tabs.get_session_timeout()` | 2.9.0 |  |  |
| DELETE | `/open-tabs/{id}` | `client.open_tabs.delete(id)` | 2.8.0 |  | ✅ |
| PATCH | `/open-tabs/{id}` | `client.open_tabs.update(id, **params)` | 2.8.0 |  | ✅ |

</details>

<details>
<summary><code>client.operations</code> (13 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/operations/approvals` | `client.operations.list_approvals()` | 26.11.1 |  |  |
| POST | `/operations/approvals/{id}` | `client.operations.decide_approval(id, **params)` | 26.11.1 |  |  |
| GET | `/operations/catalog` | `client.operations.list_actions(**params)` | 26.11.1 |  |  |
| GET | `/operations/catalog/{id}` | `client.operations.get_action(id)` | 26.11.1 |  |  |
| GET | `/operations/events` | `client.operations.list_events()` | 26.11.1 |  |  |
| GET | `/operations/resources/{id}` | `client.operations.get_resource(id, **params)` | 26.11.1 |  |  |
| GET | `/operations/runs` | `client.operations.list_runs(**params)` | 26.11.1 |  |  |
| GET | `/operations/runs/{id}` | `client.operations.get_run(id)` | 26.11.1 |  |  |
| POST | `/operations/runs/{id}/cancel` | `client.operations.cancel_run(id, **params)` | 26.11.1 |  |  |
| POST | `/operations/runs/{id}/undo` | `client.operations.undo_run(id, **params)` | 26.11.1 |  |  |
| GET | `/operations/signals` | `client.operations.list_signals(**params)` | 26.11.1 |  |  |
| GET | `/operations/timeline` | `client.operations.get_timeline(**params)` | 26.11.1 |  |  |
| POST | `/operations/{id}/run` | `client.operations.run_action(id, **params)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.operations_center</code> (18 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/plugin-api/operations-center/approvals/{id}` | `client.operations_center.decide_approval(id, **params)` | 26.11.2 |  |  |
| GET | `/plugin-api/operations-center/attention` | `client.operations_center.get_attention()` | 26.11.1 |  |  |
| GET | `/plugin-api/operations-center/baselines` | `client.operations_center.list_baselines()` | 26.11.1 |  |  |
| POST | `/plugin-api/operations-center/baselines` | `client.operations_center.save_baseline(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/operations-center/baselines/{id}` | `client.operations_center.delete_baseline(id)` | 26.11.1 |  |  |
| GET | `/plugin-api/operations-center/baselines/{id}/results` | `client.operations_center.list_baseline_results(id)` | 26.11.1 |  |  |
| POST | `/plugin-api/operations-center/baselines/{id}/run` | `client.operations_center.run_baseline(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/operations-center/connect-ai` | `client.operations_center.get_connect_ai()` | 26.12.0 |  |  |
| GET | `/plugin-api/operations-center/rollouts` | `client.operations_center.list_rollouts()` | 26.11.1 |  |  |
| POST | `/plugin-api/operations-center/rollouts` | `client.operations_center.create_rollout(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/operations-center/rollouts/{id}` | `client.operations_center.delete_rollout(id)` | 26.11.1 |  |  |
| GET | `/plugin-api/operations-center/rollouts/{id}` | `client.operations_center.get_rollout(id)` | 26.11.1 |  |  |
| POST | `/plugin-api/operations-center/rollouts/{id}/{verb}` | `client.operations_center.run_rollout_action(id, verb, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/operations-center/rules` | `client.operations_center.list_rules()` | 26.11.1 |  |  |
| POST | `/plugin-api/operations-center/rules` | `client.operations_center.save_rule(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/operations-center/rules/{id}` | `client.operations_center.delete_rule(id)` | 26.11.1 |  |  |
| POST | `/plugin-api/operations-center/runs/{id}/cancel` | `client.operations_center.cancel_run(id, **params)` | 26.11.2 |  |  |
| POST | `/plugin-api/operations-center/runs/{id}/undo` | `client.operations_center.undo_run(id, **params)` | 26.11.2 |  |  |

</details>

<details>
<summary><code>client.out_of_band</code> (15 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/out-of-band/devices` | `client.out_of_band.list_devices()` | 26.11.1 |  |  |
| POST | `/plugin-api/out-of-band/devices` | `client.out_of_band.create_device(**params)` | 26.11.1 |  |  |
| GET | `/plugin-api/out-of-band/devices/by-host/{hostId}` | `client.out_of_band.get_device_by_host(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/out-of-band/devices/test` | `client.out_of_band.test_device(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/out-of-band/devices/{id}` | `client.out_of_band.delete_device(id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/out-of-band/devices/{id}` | `client.out_of_band.update_device(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/out-of-band/devices/{id}/boot` | `client.out_of_band.set_device_boot(id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/out-of-band/devices/{id}/log` | `client.out_of_band.clear_device_log(id)` | 26.11.1 |  |  |
| GET | `/plugin-api/out-of-band/devices/{id}/log` | `client.out_of_band.get_device_log(id)` | 26.11.1 |  |  |
| GET | `/plugin-api/out-of-band/devices/{id}/media` | `client.out_of_band.get_device_media(id)` | 26.11.1 |  |  |
| POST | `/plugin-api/out-of-band/devices/{id}/media/eject` | `client.out_of_band.eject_device_media(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/out-of-band/devices/{id}/media/mount` | `client.out_of_band.mount_device_media(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/out-of-band/devices/{id}/poll` | `client.out_of_band.poll_device(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/out-of-band/devices/{id}/power` | `client.out_of_band.set_device_power(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/out-of-band/drivers` | `client.out_of_band.list_drivers()` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.package_manager</code> (8 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/package-manager/summary` | `client.package_manager.get_summary(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/package-manager/{hostId}/action` | `client.package_manager.run_action(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/package-manager/{hostId}/history` | `client.package_manager.get_history(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/package-manager/{hostId}/installed` | `client.package_manager.list_installed(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/package-manager/{hostId}/repos` | `client.package_manager.list_repos(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/package-manager/{hostId}/search` | `client.package_manager.search(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/package-manager/{hostId}/status` | `client.package_manager.get_status(host_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/package-manager/{hostId}/updates` | `client.package_manager.list_updates(host_id, **params)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.plugins</code> (39 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugins` | `client.plugins.list()` | 2.9.0 |  |  |
| POST | `/plugins/channel` | `client.plugins.set_channel(**params)` | 26.10.0 |  |  |
| GET | `/plugins/community-looks` | `client.plugins.get_community_looks()` | 26.11.3 |  |  |
| PUT | `/plugins/community-looks` | `client.plugins.update_community_looks(**params)` | 26.11.3 |  |  |
| GET | `/plugins/developer-mode` | `client.plugins.get_developer_mode()` | 26.10.0 |  |  |
| PUT | `/plugins/developer-mode` | `client.plugins.update_developer_mode(**params)` | 26.10.0 |  |  |
| GET | `/plugins/onboarding` | `client.plugins.list_onboarding()` | 26.10.0 |  |  |
| POST | `/plugins/onboarding/apply` | `client.plugins.apply_onboarding(**params)` | 26.10.0 |  |  |
| GET | `/plugins/processes` | `client.plugins.list_processes()` | 26.11.2 |  |  |
| GET | `/plugins/public` | `client.plugins.list_public()` | 2.9.0 |  |  |
| GET | `/plugins/public-manifest` | `client.plugins.list_public_manifest()` | 2.9.0 |  |  |
| GET | `/plugins/registries` | `client.plugins.list_registries()` | 26.10.1 |  |  |
| POST | `/plugins/registries` | `client.plugins.create_registry(**params)` | 26.10.1 |  |  |
| POST | `/plugins/registries/preview` | `client.plugins.preview_registry(**params)` | 26.10.1 |  |  |
| DELETE | `/plugins/registries/{id}` | `client.plugins.delete_registry(id)` | 26.10.1 |  |  |
| PATCH | `/plugins/registries/{id}` | `client.plugins.update_registry(id, **params)` | 26.10.1 |  |  |
| GET | `/plugins/registry` | `client.plugins.list_available(**params)` | 26.10.0 |  |  |
| POST | `/plugins/update-all` | `client.plugins.update_all(**params)` | 26.10.0 |  |  |
| GET | `/plugins/update-check` | `client.plugins.check_updates()` | 26.11.2 |  |  |
| POST | `/plugins/upload` | `client.plugins.upload()` | 26.10.0 |  |  |
| POST | `/plugins/upload/{token}/install` | `client.plugins.install_upload(token, **params)` | 26.10.0 |  |  |
| DELETE | `/plugins/{id}` | `client.plugins.uninstall(id)` | 26.10.0 |  |  |
| GET | `/plugins/{id}/changelog` | `client.plugins.get_changelog(id)` | 26.10.0 |  |  |
| DELETE | `/plugins/{id}/data` | `client.plugins.delete_data(id)` | 2.9.0 |  |  |
| GET | `/plugins/{id}/data` | `client.plugins.get_data(id)` | 26.10.0 |  |  |
| POST | `/plugins/{id}/grants` | `client.plugins.create_grant(id, **params)` | 2.9.0 |  |  |
| DELETE | `/plugins/{id}/grants/{capability}` | `client.plugins.delete_grant(id, capability)` | 2.9.0 |  |  |
| POST | `/plugins/{id}/install` | `client.plugins.install(id, **params)` | 26.10.0 |  |  |
| PATCH | `/plugins/{id}/options` | `client.plugins.update_options(id, **params)` | 26.10.0 |  |  |
| POST | `/plugins/{id}/restore-bundled` | `client.plugins.restore_bundled(id, **params)` | 26.10.3 |  |  |
| POST | `/plugins/{id}/retry` | `client.plugins.retry(id, **params)` | 2.9.0 |  |  |
| GET | `/plugins/{id}/settings/admin` | `client.plugins.get_admin_settings(id)` | 2.9.0 |  |  |
| PUT | `/plugins/{id}/settings/admin` | `client.plugins.update_admin_settings(id, **params)` | 2.9.0 |  |  |
| GET | `/plugins/{id}/settings/host/{hostId}` | `client.plugins.get_host_settings(id, host_id)` | 2.9.0 |  |  |
| PUT | `/plugins/{id}/settings/host/{hostId}` | `client.plugins.update_host_settings(id, host_id, **params)` | 2.9.0 |  |  |
| GET | `/plugins/{id}/settings/user` | `client.plugins.get_user_settings(id)` | 2.9.0 |  |  |
| PUT | `/plugins/{id}/settings/user` | `client.plugins.update_user_settings(id, **params)` | 2.9.0 |  |  |
| PATCH | `/plugins/{id}/state` | `client.plugins.set_state(id, **params)` | 2.9.0 |  |  |
| POST | `/plugins/{id}/update` | `client.plugins.update(id, **params)` | 26.10.0 |  |  |

</details>

<details>
<summary><code>client.preferences</code> (12 operations, 10 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/credential-sidebar/preferences` | `client.preferences.get_credential_sidebar()` | 2.8.0 |  | ✅ |
| PUT | `/credential-sidebar/preferences` | `client.preferences.set_credential_sidebar(**params)` | 2.8.0 |  | ✅ |
| GET | `/host-sidebar/preferences` | `client.preferences.get_host_sidebar()` | 2.8.0 |  | ✅ |
| PUT | `/host-sidebar/preferences` | `client.preferences.set_host_sidebar(**params)` | 2.8.0 |  | ✅ |
| GET | `/ui-preferences` | `client.preferences.get_ui_preferences()` | 2.8.0 |  | ✅ |
| PUT | `/ui-preferences` | `client.preferences.set_ui_preferences(**params)` | 2.8.0 |  | ✅ |
| GET | `/user-preferences` | `client.preferences.get_user_preferences()` | 2.8.0 |  | ✅ |
| PUT | `/user-preferences` | `client.preferences.set_user_preferences(**params)` | 2.8.0 |  | ✅ |
| GET | `/user-preferences/look` | `client.preferences.get_look()` | 26.10.3 |  |  |
| PUT | `/user-preferences/look/defaults` | `client.preferences.update_look_defaults(**params)` | 26.10.3 |  |  |
| GET | `/users/touch-input-settings` | `client.preferences.get_touch_input_settings()` | 2.8.0 | 2.9.0 | ✅ |
| PATCH | `/users/touch-input-settings` | `client.preferences.update_touch_input_settings(**params)` | 2.8.0 | 2.9.0 | ✅ |

</details>

<details>
<summary><code>client.privileged_access</code> (8 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/privileged-access/hosts` | `client.privileged_access.list_hosts()` | 26.11.1 |  |  |
| GET | `/plugin-api/privileged-access/report.csv` | `client.privileged_access.export_requests()` | 26.11.1 |  |  |
| GET | `/plugin-api/privileged-access/requests` | `client.privileged_access.list_requests(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/privileged-access/requests` | `client.privileged_access.create_request(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/privileged-access/requests/{id}/approve` | `client.privileged_access.approve_request(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/privileged-access/requests/{id}/deny` | `client.privileged_access.deny_request(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/privileged-access/requests/{id}/end` | `client.privileged_access.end_request(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/privileged-access/summary` | `client.privileged_access.get_summary()` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.process_manager</code> (13 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/process-manager/watches` | `client.process_manager.list_all_watches()` | 26.11.1 |  |  |
| GET | `/plugin-api/process-manager/{hostId}/apps` | `client.process_manager.list_apps(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/process-manager/{hostId}/apps/{manager}/{key}/{action}` | `client.process_manager.run_app_action(host_id, manager, key, action, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/process-manager/{hostId}/logs` | `client.process_manager.read_log(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/process-manager/{hostId}/processes` | `client.process_manager.list_processes(host_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/process-manager/{hostId}/processes/{pid}` | `client.process_manager.get_process(host_id, pid)` | 26.11.1 |  |  |
| POST | `/plugin-api/process-manager/{hostId}/processes/{pid}/renice` | `client.process_manager.renice_process(host_id, pid, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/process-manager/{hostId}/processes/{pid}/signal` | `client.process_manager.signal_process(host_id, pid, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/process-manager/{hostId}/status` | `client.process_manager.get_status(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/process-manager/{hostId}/supervisor-refresh` | `client.process_manager.refresh_supervisor(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/process-manager/{hostId}/watches` | `client.process_manager.list_watches(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/process-manager/{hostId}/watches` | `client.process_manager.create_watch(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/process-manager/{hostId}/watches/{id}` | `client.process_manager.delete_watch(host_id, id)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.proxmox</code> (7 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/proxmox/guests/{hostId}/options` | `client.proxmox.get_guest_options(host_id, **params)` | 26.11.3 |  |  |
| GET | `/plugin-api/proxmox/guests/{hostId}/tree` | `client.proxmox.get_guest_tree(host_id)` | 26.11.3 |  |  |
| POST | `/plugin-api/proxmox/guests/{hostId}/{action}` | `client.proxmox.create_guest(host_id, action, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/proxmox/import` | `client.proxmox.import_guests(**params)` | 2.9.0 |  |  |
| POST | `/proxmox/discover` | `client.proxmox.discover(**params)` | 2.8.0 |  |  |
| GET | `/proxmox/discover/stream` | `client.proxmox.discover_stream()` | 2.8.0 |  |  |
| POST | `/proxmox/sync` | `client.proxmox.sync(**params)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.proxmox_stats</code> (7 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/proxmox-stats/heartbeat` | `client.proxmox_stats.heartbeat(**params)` | 2.8.0 |  |  |
| GET | `/proxmox-stats/history/{hostId}` | `client.proxmox_stats.get_history(host_id)` | 2.8.0 |  |  |
| POST | `/proxmox-stats/register-viewer` | `client.proxmox_stats.register_viewer(**params)` | 2.8.0 | 2.9.0 |  |
| POST | `/proxmox-stats/start/{id}` | `client.proxmox_stats.start(id)` | 2.8.0 |  |  |
| POST | `/proxmox-stats/stop/{id}` | `client.proxmox_stats.stop(id, **params)` | 2.8.0 |  |  |
| POST | `/proxmox-stats/unregister-viewer` | `client.proxmox_stats.unregister_viewer(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/proxmox-stats/{id}` | `client.proxmox_stats.retrieve(id)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.rbac</code> (31 operations, 17 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/rbac/access-review` | `client.rbac.get_access_review(**params)` | 26.11.2 |  |  |
| GET | `/rbac/credential/{id}/access` | `client.rbac.list_credential_access(id)` | 2.8.0 |  |  |
| DELETE | `/rbac/credential/{id}/access/{accessId}` | `client.rbac.delete_credential_access(id, access_id)` | 2.8.0 |  |  |
| POST | `/rbac/credential/{id}/share` | `client.rbac.share_credential(id, **params)` | 2.8.0 |  |  |
| GET | `/rbac/folder-auth/{protocol}` | `client.rbac.get_folder_auth(protocol, **params)` | 26.10.6 |  |  |
| PUT | `/rbac/folder-auth/{protocol}` | `client.rbac.update_folder_auth(protocol, **params)` | 26.10.6 |  |  |
| GET | `/rbac/folder/access` | `client.rbac.list_folder_access(**params)` | 2.8.0 |  |  |
| DELETE | `/rbac/folder/access/{id}` | `client.rbac.delete_folder_access(id)` | 2.8.0 |  |  |
| POST | `/rbac/folder/share` | `client.rbac.share_folder(**params)` | 2.8.0 |  |  |
| GET | `/rbac/host-access/{hostId}/auth/{protocol}` | `client.rbac.get_host_access_auth(host_id, protocol)` | 2.8.0 |  |  |
| PUT | `/rbac/host-access/{hostId}/auth/{protocol}` | `client.rbac.set_host_access_auth(host_id, protocol, **params)` | 2.8.0 |  |  |
| GET | `/rbac/host/{id}/access` | `client.rbac.list_host_access(id)` | 2.8.0 |  | ✅ |
| DELETE | `/rbac/host/{id}/access/{accessId}` | `client.rbac.delete_host_access(id, access_id)` | 2.8.0 |  | ✅ |
| PATCH | `/rbac/host/{id}/access/{accessId}` | `client.rbac.update_host_access(id, access_id, **params)` | 2.8.0 |  | ✅ |
| POST | `/rbac/host/{id}/share` | `client.rbac.share_host(id, **params)` | 2.8.0 |  |  |
| GET | `/rbac/permissions/catalog` | `client.rbac.permissions_catalog()` | 2.8.0 |  | ✅ |
| GET | `/rbac/permissions/me` | `client.rbac.get_my_permissions()` | 2.9.0 |  |  |
| GET | `/rbac/roles` | `client.rbac.list_roles()` | 2.8.0 |  | ✅ |
| POST | `/rbac/roles` | `client.rbac.create_role(**params)` | 2.8.0 |  | ✅ |
| DELETE | `/rbac/roles/{id}` | `client.rbac.delete_role(id)` | 2.8.0 |  | ✅ |
| PUT | `/rbac/roles/{id}` | `client.rbac.update_role(id, **params)` | 2.8.0 |  | ✅ |
| GET | `/rbac/roles/{id}/members` | `client.rbac.list_role_members(id)` | 2.8.0 |  | ✅ |
| GET | `/rbac/shared-hosts` | `client.rbac.list_shared_hosts()` | 2.8.0 |  | ✅ |
| GET | `/rbac/shared-snippets` | `client.rbac.list_shared_snippets()` | 2.8.0 |  | ✅ |
| POST | `/rbac/snippet-folder/share` | `client.rbac.share_snippet_folder(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/rbac/snippet/{id}/access` | `client.rbac.list_snippet_access(id)` | 2.8.0 |  | ✅ |
| DELETE | `/rbac/snippet/{id}/access/{accessId}` | `client.rbac.delete_snippet_access(id, access_id)` | 2.8.0 |  | ✅ |
| POST | `/rbac/snippet/{id}/share` | `client.rbac.share_snippet(id, **params)` | 2.8.0 |  | ✅ |
| GET | `/rbac/users/{userId}/roles` | `client.rbac.list_user_roles(user_id)` | 2.8.0 |  | ✅ |
| POST | `/rbac/users/{userId}/roles` | `client.rbac.assign_role(user_id, **params)` | 2.8.0 |  | ✅ |
| DELETE | `/rbac/users/{userId}/roles/{roleId}` | `client.rbac.revoke_role(user_id, role_id)` | 2.8.0 |  | ✅ |

</details>

<details>
<summary><code>client.reverse_proxy</code> (9 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/plugin-api/reverse-proxy/certs/selfsigned` | `client.reverse_proxy.create_self_signed_cert(**params)` | 26.10.5 |  |  |
| POST | `/plugin-api/reverse-proxy/certs/upload` | `client.reverse_proxy.upload_cert(**params)` | 26.10.5 |  |  |
| DELETE | `/plugin-api/reverse-proxy/certs/{id}` | `client.reverse_proxy.delete_cert(id)` | 26.10.5 |  |  |
| POST | `/plugin-api/reverse-proxy/certs/{id}/renew` | `client.reverse_proxy.renew_cert(id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/reverse-proxy/routes` | `client.reverse_proxy.create_route(**params)` | 26.10.5 |  |  |
| DELETE | `/plugin-api/reverse-proxy/routes/{id}` | `client.reverse_proxy.delete_route(id)` | 26.10.5 |  |  |
| PUT | `/plugin-api/reverse-proxy/routes/{id}` | `client.reverse_proxy.update_route(id, **params)` | 26.10.5 |  |  |
| PATCH | `/plugin-api/reverse-proxy/routes/{id}/enabled` | `client.reverse_proxy.set_route_enabled(id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/reverse-proxy/state` | `client.reverse_proxy.get_state()` | 26.10.5 |  |  |

</details>

<details>
<summary><code>client.samba</code> (23 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/samba/summary` | `client.samba.get_summary(**params)` | 26.11.1 |  |  |
| GET | `/plugin-api/samba/{hostId}/config` | `client.samba.get_config(host_id)` | 26.10.5 |  |  |
| PUT | `/plugin-api/samba/{hostId}/config` | `client.samba.update_config(host_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/samba/{hostId}/config/test` | `client.samba.test_config(host_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/samba/{hostId}/groups` | `client.samba.create_group(host_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/samba/{hostId}/groups/{name}/members` | `client.samba.update_group_members(host_id, name, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/samba/{hostId}/install` | `client.samba.install(host_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/samba/{hostId}/logs` | `client.samba.list_logs(host_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/samba/{hostId}/service/{action}` | `client.samba.run_service_action(host_id, action, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/samba/{hostId}/sessions` | `client.samba.list_sessions(host_id)` | 26.10.5 |  |  |
| POST | `/plugin-api/samba/{hostId}/sessions/{pid}/disconnect` | `client.samba.disconnect_session(host_id, pid, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/samba/{hostId}/shares` | `client.samba.list_shares(host_id)` | 26.10.5 |  |  |
| POST | `/plugin-api/samba/{hostId}/shares` | `client.samba.create_share(host_id, **params)` | 26.10.5 |  |  |
| DELETE | `/plugin-api/samba/{hostId}/shares/{name}` | `client.samba.delete_share(host_id, name)` | 26.10.5 |  |  |
| PUT | `/plugin-api/samba/{hostId}/shares/{name}` | `client.samba.update_share(host_id, name, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/samba/{hostId}/shares/{name}/permissions` | `client.samba.get_share_permissions(host_id, name)` | 26.10.5 |  |  |
| PUT | `/plugin-api/samba/{hostId}/shares/{name}/permissions` | `client.samba.update_share_permissions(host_id, name, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/samba/{hostId}/status` | `client.samba.get_status(host_id)` | 26.10.5 |  |  |
| GET | `/plugin-api/samba/{hostId}/users` | `client.samba.list_users(host_id)` | 26.10.5 |  |  |
| POST | `/plugin-api/samba/{hostId}/users` | `client.samba.create_user(host_id, **params)` | 26.10.5 |  |  |
| DELETE | `/plugin-api/samba/{hostId}/users/{name}` | `client.samba.delete_user(host_id, name, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/samba/{hostId}/users/{name}/password` | `client.samba.set_user_password(host_id, name, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/samba/{hostId}/users/{name}/state` | `client.samba.set_user_state(host_id, name, **params)` | 26.10.5 |  |  |

</details>

<details>
<summary><code>client.scim</code> (9 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/scim/connections` | `client.scim.list_connections()` | 26.11.2 |  |  |
| POST | `/plugin-api/scim/connections` | `client.scim.create_connection(**params)` | 26.11.2 |  |  |
| DELETE | `/plugin-api/scim/connections/{id}` | `client.scim.delete_connection(id)` | 26.11.2 |  |  |
| PUT | `/plugin-api/scim/connections/{id}` | `client.scim.update_connection(id, **params)` | 26.11.2 |  |  |
| GET | `/plugin-api/scim/connections/{id}/events` | `client.scim.list_connection_events(id)` | 26.11.2 |  |  |
| GET | `/plugin-api/scim/connections/{id}/groups` | `client.scim.list_connection_groups(id)` | 26.11.2 |  |  |
| PUT | `/plugin-api/scim/connections/{id}/groups/{groupId}` | `client.scim.update_connection_group(id, group_id, **params)` | 26.11.2 |  |  |
| POST | `/plugin-api/scim/connections/{id}/token` | `client.scim.create_connection_token(id, **params)` | 26.11.2 |  |  |
| GET | `/plugin-api/scim/roles` | `client.scim.list_roles()` | 26.11.2 |  |  |

</details>

<details>
<summary><code>client.secret_sources</code> (11 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/plugin-api/secret-sources/test-reference` | `client.secret_sources.test_reference(**params)` | 26.11.0 |  |  |
| GET | `/plugin-api/secret-sources/{id}/items` | `client.secret_sources.list_items(id, **params)` | 26.11.3 |  |  |
| DELETE | `/plugin-api/secret-sources/{id}/session` | `client.secret_sources.lock_session(id)` | 26.11.3 |  |  |
| GET | `/plugin-api/secret-sources/{id}/session` | `client.secret_sources.get_session(id)` | 26.11.3 |  |  |
| POST | `/plugin-api/secret-sources/{id}/session` | `client.secret_sources.unlock_session(id, **params)` | 26.11.3 |  |  |
| POST | `/plugin-api/secret-sources/{id}/session/sso` | `client.secret_sources.start_sso_session(id, **params)` | 26.11.3 |  |  |
| GET | `/secret-sources` | `client.secret_sources.list()` | 2.8.0 |  |  |
| POST | `/secret-sources` | `client.secret_sources.create(**params)` | 2.8.0 |  |  |
| DELETE | `/secret-sources/{id}` | `client.secret_sources.delete(id)` | 2.8.0 |  |  |
| PUT | `/secret-sources/{id}` | `client.secret_sources.update(id, **params)` | 2.8.0 |  |  |
| POST | `/secret-sources/{id}/test` | `client.secret_sources.test(id)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.security_center</code> (12 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/security-center/summary` | `client.security_center.get_summary()` | 26.11.1 |  |  |
| GET | `/plugin-api/security-center/{hostId}` | `client.security_center.retrieve(host_id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/security-center/{hostId}/config` | `client.security_center.update_config(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/security-center/{hostId}/events` | `client.security_center.list_events(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/security-center/{hostId}/ignore` | `client.security_center.ignore_advisory(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/security-center/{hostId}/ignore/{advisory}` | `client.security_center.unignore_advisory(host_id, advisory)` | 26.11.1 |  |  |
| POST | `/plugin-api/security-center/{hostId}/refresh` | `client.security_center.refresh(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/security-center/{hostId}/revoke` | `client.security_center.revoke_key(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/security-center/{hostId}/rotate-host-keys` | `client.security_center.rotate_host_keys(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/security-center/{hostId}/rotate-login-key` | `client.security_center.rotate_login_key(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/security-center/{hostId}/scan` | `client.security_center.scan(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/security-center/{hostId}/vulns` | `client.security_center.list_vulnerabilities(host_id)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.service_manager</code> (21 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/service-manager/watches` | `client.service_manager.list_all_watches()` | 26.10.5 |  |  |
| GET | `/plugin-api/service-manager/{hostId}/journal` | `client.service_manager.get_journal(host_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/service-manager/{hostId}/journal/boots` | `client.service_manager.list_journal_boots(host_id)` | 26.10.5 |  |  |
| GET | `/plugin-api/service-manager/{hostId}/journal/usage` | `client.service_manager.get_journal_usage(host_id)` | 26.10.5 |  |  |
| POST | `/plugin-api/service-manager/{hostId}/journal/vacuum` | `client.service_manager.vacuum_journal(host_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/service-manager/{hostId}/logs` | `client.service_manager.list_logs(host_id)` | 26.10.5 |  |  |
| GET | `/plugin-api/service-manager/{hostId}/logs/download` | `client.service_manager.download_log(host_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/service-manager/{hostId}/logs/file` | `client.service_manager.read_log(host_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/service-manager/{hostId}/status` | `client.service_manager.get_status(host_id)` | 26.10.5 |  |  |
| GET | `/plugin-api/service-manager/{hostId}/timers` | `client.service_manager.list_timers(host_id)` | 26.10.5 |  |  |
| GET | `/plugin-api/service-manager/{hostId}/units` | `client.service_manager.list_units(host_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/service-manager/{hostId}/units` | `client.service_manager.create_unit(host_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/service-manager/{hostId}/units/{unit}` | `client.service_manager.get_unit(host_id, unit)` | 26.10.5 |  |  |
| POST | `/plugin-api/service-manager/{hostId}/units/{unit}/actions/{action}` | `client.service_manager.run_unit_action(host_id, unit, action, **params)` | 26.10.5 |  |  |
| DELETE | `/plugin-api/service-manager/{hostId}/units/{unit}/file` | `client.service_manager.delete_unit_file(host_id, unit)` | 26.10.5 |  |  |
| GET | `/plugin-api/service-manager/{hostId}/units/{unit}/file` | `client.service_manager.get_unit_file(host_id, unit)` | 26.10.5 |  |  |
| PUT | `/plugin-api/service-manager/{hostId}/units/{unit}/file` | `client.service_manager.update_unit_file(host_id, unit, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/service-manager/{hostId}/units/{unit}/file/verify` | `client.service_manager.verify_unit_file(host_id, unit, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/service-manager/{hostId}/watches` | `client.service_manager.list_watches(host_id)` | 26.10.5 |  |  |
| POST | `/plugin-api/service-manager/{hostId}/watches` | `client.service_manager.create_watch(host_id, **params)` | 26.10.5 |  |  |
| DELETE | `/plugin-api/service-manager/{hostId}/watches/{unit}` | `client.service_manager.delete_watch(host_id, unit)` | 26.10.5 |  |  |

</details>

<details>
<summary><code>client.session_logs</code> (16 operations, 2 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/session-recording/live` | `client.session_logs.list_live_sessions()` | 26.11.1 |  |  |
| POST | `/plugin-api/session-recording/live/{protocol}/{id}/end` | `client.session_logs.end_live_session(id, protocol, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/session-recording/live/{protocol}/{id}/viewer` | `client.session_logs.create_live_viewer(id, protocol, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/session-recording/rules` | `client.session_logs.list_rules()` | 26.11.1 |  |  |
| POST | `/plugin-api/session-recording/rules` | `client.session_logs.create_rule(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/session-recording/rules/{id}` | `client.session_logs.delete_rule(id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/session-recording/rules/{id}` | `client.session_logs.update_rule(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/session-recording/{id}/access` | `client.session_logs.list_access(id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/session-recording/{id}/hold` | `client.session_logs.update_hold(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/session-recording/{id}/verify` | `client.session_logs.verify(id, **params)` | 26.11.1 |  |  |
| GET | `/session_logs` | `client.session_logs.list()` | 2.8.0 |  |  |
| GET | `/session_logs/retention` | `client.session_logs.get_retention()` | 2.8.0 | 2.9.0 | ✅ |
| PUT | `/session_logs/retention` | `client.session_logs.set_retention(**params)` | 2.8.0 | 2.9.0 | ✅ |
| DELETE | `/session_logs/{id}` | `client.session_logs.delete(id)` | 2.8.0 |  |  |
| GET | `/session_logs/{id}` | `client.session_logs.retrieve(id)` | 2.8.0 |  |  |
| GET | `/session_logs/{id}/content` | `client.session_logs.get_content(id)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.session_sharing</code> (11 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/session-sharing/active` | `client.session_sharing.list_active()` | 26.10.5 |  |  |
| GET | `/plugin-api/session-sharing/directory` | `client.session_sharing.get_directory()` | 2.9.0 |  |  |
| GET | `/plugin-api/session-sharing/meeting-host/{syncId}` | `client.session_sharing.get_meeting_host(sync_id)` | 2.9.0 |  |  |
| GET | `/plugin-api/session-sharing/public-url` | `client.session_sharing.get_public_url()` | 26.10.2 |  |  |
| POST | `/plugin-api/session-sharing/rooms/{id}/guests/remove` | `client.session_sharing.remove_room_guests(id, **params)` | 2.9.0 |  |  |
| GET | `/plugin-api/session-sharing/shared-with-me` | `client.session_sharing.list_shared_with_me()` | 2.9.0 |  |  |
| POST | `/session-sharing/create` | `client.session_sharing.create(**params)` | 2.8.0 |  |  |
| GET | `/session-sharing/host/{hostId}/active` | `client.session_sharing.get_active_for_host(host_id)` | 2.8.0 |  |  |
| GET | `/session-sharing/resolve/{linkToken}` | `client.session_sharing.resolve(link_token)` | 2.8.0 |  |  |
| DELETE | `/session-sharing/{shareId}` | `client.session_sharing.delete(share_id)` | 2.8.0 |  |  |
| POST | `/session-sharing/{shareId}/end` | `client.session_sharing.end(share_id)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.snippets</code> (22 operations, 5 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| PUT | `/plugin-api/snippets/folder/share` | `client.snippets.share_folder(**params)` | 2.9.0 |  |  |
| GET | `/plugin-api/snippets/secrets` | `client.snippets.list_secrets()` | 26.10.6 |  |  |
| POST | `/plugin-api/snippets/secrets` | `client.snippets.create_secret(**params)` | 26.10.6 |  |  |
| POST | `/plugin-api/snippets/secrets/resolve` | `client.snippets.resolve_secrets(**params)` | 26.10.6 |  |  |
| DELETE | `/plugin-api/snippets/secrets/{id}` | `client.snippets.delete_secret(id)` | 26.10.6 |  |  |
| PUT | `/plugin-api/snippets/secrets/{id}` | `client.snippets.update_secret(id, **params)` | 26.10.6 |  |  |
| GET | `/plugin-api/snippets/share-targets/roles` | `client.snippets.list_share_target_roles()` | 2.9.0 |  |  |
| GET | `/plugin-api/snippets/share-targets/users` | `client.snippets.list_share_target_users()` | 2.9.0 |  |  |
| GET | `/snippets` | `client.snippets.list()` | 2.8.0 |  | ✅ |
| POST | `/snippets` | `client.snippets.create(**params)` | 2.8.0 |  | ✅ |
| POST | `/snippets/bulk-import` | `client.snippets.bulk_import(**params)` | 2.8.0 |  |  |
| POST | `/snippets/execute` | `client.snippets.execute(**params)` | 2.8.0 |  |  |
| GET | `/snippets/export` | `client.snippets.export()` | 2.8.0 |  |  |
| GET | `/snippets/folders` | `client.snippets.list_folders()` | 2.8.0 |  |  |
| POST | `/snippets/folders` | `client.snippets.create_folder(**params)` | 2.8.0 |  |  |
| PUT | `/snippets/folders/rename` | `client.snippets.rename_folder(**params)` | 2.8.0 |  |  |
| DELETE | `/snippets/folders/{name}` | `client.snippets.delete_folder(name)` | 2.8.0 |  |  |
| PUT | `/snippets/folders/{name}/metadata` | `client.snippets.update_folder_metadata(name, **params)` | 2.8.0 |  |  |
| PUT | `/snippets/reorder` | `client.snippets.reorder(**params)` | 2.8.0 |  |  |
| DELETE | `/snippets/{id}` | `client.snippets.delete(id)` | 2.8.0 |  | ✅ |
| GET | `/snippets/{id}` | `client.snippets.retrieve(id)` | 2.8.0 |  | ✅ |
| PUT | `/snippets/{id}` | `client.snippets.update(id, **params)` | 2.8.0 |  | ✅ |

</details>

<details>
<summary><code>client.sso</code> (12 operations, 4 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/sso/config` | `client.sso.get_config()` | 2.9.0 |  |  |
| GET | `/plugin-api/sso/links` | `client.sso.list_links()` | 26.11.1 |  |  |
| POST | `/plugin-api/sso/links/start` | `client.sso.start_link(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/sso/links/{provider}` | `client.sso.delete_link(provider)` | 26.11.1 |  |  |
| POST | `/plugin-api/sso/providers/saml-metadata` | `client.sso.read_provider_saml_metadata(**params)` | 26.11.3 |  |  |
| GET | `/plugin-api/sso/saml/metadata` | `client.sso.get_saml_metadata(**params)` | 26.11.3 |  |  |
| POST | `/users/ldap/login` | `client.sso.ldap_login(**params)` | 2.8.0 |  |  |
| GET | `/users/sso-providers` | `client.sso.list_providers()` | 2.8.0 |  |  |
| POST | `/users/sso-providers` | `client.sso.create_provider(**params)` | 2.8.0 |  | ✅ |
| GET | `/users/sso-providers/admin` | `client.sso.list_providers_admin()` | 2.8.0 |  | ✅ |
| DELETE | `/users/sso-providers/{id}` | `client.sso.delete_provider(id)` | 2.8.0 |  | ✅ |
| PUT | `/users/sso-providers/{id}` | `client.sso.update_provider(id, **params)` | 2.8.0 |  | ✅ |

</details>

<details>
<summary><code>client.storage_health</code> (8 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/storage-health/summary` | `client.storage_health.get_summary()` | 26.11.1 |  |  |
| GET | `/plugin-api/storage-health/{hostId}` | `client.storage_health.retrieve(host_id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/storage-health/{hostId}/config` | `client.storage_health.update_config(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/storage-health/{hostId}/events` | `client.storage_health.list_events(host_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/storage-health/{hostId}/history` | `client.storage_health.get_drive_history(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/storage-health/{hostId}/refresh` | `client.storage_health.refresh(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/storage-health/{hostId}/scrub` | `client.storage_health.scrub(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/storage-health/{hostId}/selftest` | `client.storage_health.self_test(host_id, **params)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.sync</code> (24 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/sync/overview` | `client.sync.get_overview()` | 26.10.3 |  |  |
| GET | `/plugin-api/sync/roles` | `client.sync.list_roles()` | 26.10.3 |  |  |
| GET | `/plugin-api/sync/sites` | `client.sync.list_sites()` | 26.10.3 |  |  |
| POST | `/plugin-api/sync/sites` | `client.sync.create_site(**params)` | 26.10.3 |  |  |
| DELETE | `/plugin-api/sync/sites/{id}` | `client.sync.delete_site(id)` | 26.10.3 |  |  |
| PUT | `/plugin-api/sync/sites/{id}` | `client.sync.update_site(id, **params)` | 26.10.3 |  |  |
| POST | `/plugin-api/sync/sites/{id}/refresh` | `client.sync.refresh_site(id, **params)` | 26.10.3 |  |  |
| POST | `/sync/tombstones` | `client.sync.push_tombstones(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/sync/v2/changes` | `client.sync.list_changes(**params)` | 2.9.0 |  |  |
| GET | `/sync/v2/devices` | `client.sync.list_devices()` | 26.10.3 |  |  |
| GET | `/sync/v2/events` | `client.sync.stream_changes()` | 2.9.0 |  |  |
| GET | `/sync/v2/host-status` | `client.sync.get_host_status()` | 2.9.0 |  |  |
| GET | `/sync/v2/hosts/{syncId}` | `client.sync.get_host_id(sync_id)` | 2.9.0 |  |  |
| POST | `/sync/v2/ids` | `client.sync.resolve_ids(**params)` | 26.10.6 |  |  |
| GET | `/sync/v2/info` | `client.sync.get_info()` | 2.9.0 |  |  |
| POST | `/sync/v2/link` | `client.sync.link(**params)` | 2.9.0 |  |  |
| GET | `/sync/v2/plugins` | `client.sync.list_plugins()` | 2.9.0 |  |  |
| GET | `/sync/v2/plugins/{id}/package` | `client.sync.download_plugin_package(id)` | 2.9.0 |  |  |
| POST | `/sync/v2/push` | `client.sync.push_changes(**params)` | 2.9.0 |  |  |
| POST | `/sync/v2/session/refresh` | `client.sync.refresh_session(**params)` | 2.9.0 |  |  |
| POST | `/sync/v2/unlink` | `client.sync.unlink(**params)` | 2.9.0 |  |  |
| GET | `/sync/{entityType}` | `client.sync.pull(entity_type, **params)` | 2.8.0 | 2.9.0 |  |
| POST | `/sync/{entityType}` | `client.sync.push(entity_type, **params)` | 2.8.0 | 2.9.0 |  |
| GET | `/sync/{entityType}/tombstones` | `client.sync.pull_tombstones(entity_type, **params)` | 2.8.0 | 2.9.0 |  |

</details>

<details>
<summary><code>client.system</code> (13 operations, 2 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/.well-known/security.txt` | `client.system.get_security_txt()` | 26.11.2 |  |  |
| GET | `/diagnostics/logs` | `client.system.get_logs(**params)` | 26.11.3 |  |  |
| GET | `/diagnostics/request` | `client.system.get_request_diagnostics()` | 26.11.3 |  |  |
| GET | `/diagnostics/server` | `client.system.get_server_diagnostics(**params)` | 26.11.3 |  |  |
| GET | `/health` | `client.system.health()` | 2.8.0 |  | ✅ |
| GET | `/health/live` | `client.system.check_live()` | 26.12.0 |  |  |
| GET | `/health/ready` | `client.system.check_ready()` | 26.12.0 |  |  |
| GET | `/releases/rss` | `client.system.list_releases(**params)` | 2.8.0 |  |  |
| GET | `/version` | `client.system.version(**params)` | 2.8.0 |  | ✅ |
| GET | `/version/channel` | `client.system.get_update_channel()` | 26.10.0 |  |  |
| PUT | `/version/channel` | `client.system.set_update_channel(**params)` | 26.10.0 |  |  |
| GET | `/version/openapi.json` | `client.system.get_openapi()` | 26.11.3 |  |  |
| GET | `/version/releases` | `client.system.get_latest_releases()` | 26.10.0 |  |  |

</details>

<details>
<summary><code>client.tailscale</code> (1 operation, 1 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/tailscale/devices` | `client.tailscale.list_devices()` | 2.8.0 |  | ✅ |

</details>

<details>
<summary><code>client.telemetry</code> (6 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/telemetry/preview` | `client.telemetry.get_preview()` | 2.9.0 |  |  |
| POST | `/plugin-api/telemetry/reset-id` | `client.telemetry.reset_id(**params)` | 2.9.0 |  |  |
| POST | `/plugin-api/telemetry/send` | `client.telemetry.send(**params)` | 2.9.0 |  |  |
| GET | `/plugin-api/telemetry/status` | `client.telemetry.get_status()` | 2.9.0 |  |  |
| POST | `/plugin-api/telemetry/usage` | `client.telemetry.record_usage(**params)` | 2.9.0 |  |  |
| GET | `/plugin-api/telemetry/usage/config` | `client.telemetry.get_usage_config()` | 2.9.0 |  |  |

</details>

<details>
<summary><code>client.terminal</code> (15 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/ssh-terminal/client-settings` | `client.terminal.get_client_settings()` | 2.9.0 |  |  |
| GET | `/plugin-api/ssh-terminal/command-history/{hostId}/recent` | `client.terminal.list_recent_commands(host_id)` | 2.9.0 |  |  |
| GET | `/plugin-api/ssh-terminal/default-appearance` | `client.terminal.get_default_appearance()` | 26.10.2 |  |  |
| POST | `/plugin-api/ssh-terminal/file-upload` | `client.terminal.upload_file(file, **params)` | 26.11.3 |  |  |
| PUT | `/plugin-api/ssh-terminal/hosts/{hostId}/auto-tmux` | `client.terminal.set_host_auto_tmux(host_id, **params)` | 2.9.0 |  |  |
| GET | `/plugin-api/ssh-terminal/sessions` | `client.terminal.list_sessions()` | 26.11.1 |  |  |
| PUT | `/plugin-api/ssh-terminal/user-settings` | `client.terminal.update_user_settings(**params)` | 2.9.0 |  |  |
| POST | `/plugin-api/ssh-terminal/watch-alert` | `client.terminal.send_watch_alert(**params)` | 26.11.0 |  |  |
| POST | `/terminal/command_history` | `client.terminal.log_command(**params)` | 2.8.0 |  |  |
| POST | `/terminal/command_history/delete` | `client.terminal.delete_command_history_entries(**params)` | 2.8.0 |  |  |
| DELETE | `/terminal/command_history/{hostId}` | `client.terminal.clear_command_history(host_id)` | 2.8.0 |  |  |
| GET | `/terminal/command_history/{hostId}` | `client.terminal.list_command_history(host_id)` | 2.8.0 |  |  |
| POST | `/terminal/image-upload` | `client.terminal.image_upload(**params)` | 2.8.0 |  |  |
| GET | `/terminal/session_settings` | `client.terminal.get_session_settings()` | 2.8.0 | 2.9.0 |  |
| POST | `/terminal/session_settings` | `client.terminal.set_session_settings(**params)` | 2.8.0 | 2.9.0 |  |

</details>

<details>
<summary><code>client.termix_id</code> (19 operations, 16 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/termix-identity/credentials` | `client.termix_id.list_publishable_credentials()` | 2.9.0 |  |  |
| DELETE | `/termix-id` | `client.termix_id.delete()` | 2.8.0 |  | ✅ |
| POST | `/termix-id` | `client.termix_id.create(**params)` | 2.8.0 |  | ✅ |
| PUT | `/termix-id` | `client.termix_id.update(**params)` | 2.8.0 |  | ✅ |
| DELETE | `/termix-id/ca` | `client.termix_id.delete_ca()` | 2.8.0 |  | ✅ |
| GET | `/termix-id/ca` | `client.termix_id.get_ca()` | 2.8.0 |  | ✅ |
| POST | `/termix-id/ca` | `client.termix_id.create_ca(**params)` | 2.8.0 |  | ✅ |
| POST | `/termix-id/ca/rotate` | `client.termix_id.rotate_ca(**params)` | 2.8.0 |  | ✅ |
| GET | `/termix-id/check/{handle}` | `client.termix_id.check_handle(handle)` | 2.8.0 |  | ✅ |
| POST | `/termix-id/keys` | `client.termix_id.create_key(**params)` | 2.8.0 |  | ✅ |
| POST | `/termix-id/keys/generate` | `client.termix_id.generate_key(**params)` | 2.8.0 |  | ✅ |
| DELETE | `/termix-id/keys/{id}` | `client.termix_id.delete_key(id)` | 2.8.0 |  |  |
| PATCH | `/termix-id/keys/{id}` | `client.termix_id.update_key(id, **params)` | 2.8.0 |  | ✅ |
| POST | `/termix-id/keys/{id}/certificate` | `client.termix_id.issue_certificate(id, **params)` | 2.8.0 |  | ✅ |
| GET | `/termix-id/linked-credentials` | `client.termix_id.list_linked_credentials()` | 2.8.0 |  | ✅ |
| GET | `/termix-id/me` | `client.termix_id.get_me()` | 2.8.0 |  | ✅ |
| GET | `/termix-id/u/{handle}` | `client.termix_id.get_public_identity(handle)` | 2.8.0 |  | ✅ |
| GET | `/termix-id/u/{handle}/ca` | `client.termix_id.get_public_ca(handle)` | 2.8.0 |  |  |
| GET | `/termix-id/u/{handle}/{algo}` | `client.termix_id.get_public_key(handle, algo)` | 2.8.0 |  | ✅ |

</details>

<details>
<summary><code>client.tmux</code> (15 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/tmux-monitor/summary` | `client.tmux.get_summary(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/tmux-monitor/{hostId}/view-session` | `client.tmux.create_view_session(host_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/tmux-monitor/{hostId}/view-session/release` | `client.tmux.release_view_session(host_id, **params)` | 26.10.5 |  |  |
| POST | `/tmux_monitor/{hostId}/focus` | `client.tmux.focus(host_id, **params)` | 2.8.0 |  |  |
| POST | `/tmux_monitor/{hostId}/kill` | `client.tmux.kill(host_id, **params)` | 2.8.0 |  |  |
| POST | `/tmux_monitor/{hostId}/kill-pane` | `client.tmux.kill_pane(host_id, **params)` | 2.8.0 |  |  |
| POST | `/tmux_monitor/{hostId}/kill-window` | `client.tmux.kill_window(host_id, **params)` | 2.8.0 |  |  |
| GET | `/tmux_monitor/{hostId}/metrics` | `client.tmux.metrics(host_id)` | 2.8.0 |  |  |
| GET | `/tmux_monitor/{hostId}/overview` | `client.tmux.get_overview(host_id)` | 2.8.0 |  |  |
| POST | `/tmux_monitor/{hostId}/rename` | `client.tmux.rename(host_id, **params)` | 2.8.0 |  |  |
| GET | `/tmux_monitor/{hostId}/search` | `client.tmux.search(host_id, **params)` | 2.8.0 |  |  |
| POST | `/tmux_monitor/{hostId}/sessions` | `client.tmux.list_sessions(host_id, **params)` | 2.8.0 |  |  |
| POST | `/tmux_monitor/{hostId}/split` | `client.tmux.split(host_id, **params)` | 2.8.0 |  |  |
| PUT | `/tmux_monitor/{hostId}/tags` | `client.tmux.set_tags(host_id, **params)` | 2.8.0 |  |  |
| POST | `/tmux_monitor/{hostId}/windows` | `client.tmux.list_windows(host_id, **params)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.tunnel</code> (25 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/tunnels/gateways` | `client.tunnel.list_gateways()` | 26.10.5 |  |  |
| POST | `/plugin-api/tunnels/gateways` | `client.tunnel.create_gateway(**params)` | 26.10.5 |  |  |
| POST | `/plugin-api/tunnels/gateways/install` | `client.tunnel.install_gateway_tools(**params)` | 26.10.5 |  |  |
| POST | `/plugin-api/tunnels/gateways/preflight` | `client.tunnel.check_gateway_host(**params)` | 26.10.5 |  |  |
| DELETE | `/plugin-api/tunnels/gateways/{id}` | `client.tunnel.delete_gateway(id)` | 26.10.5 |  |  |
| GET | `/plugin-api/tunnels/gateways/{id}` | `client.tunnel.get_gateway(id)` | 26.10.5 |  |  |
| PATCH | `/plugin-api/tunnels/gateways/{id}` | `client.tunnel.update_gateway(id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/tunnels/gateways/{id}/apply` | `client.tunnel.apply_gateway(id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/tunnels/gateways/{id}/check` | `client.tunnel.check_gateway(id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/tunnels/gateways/{id}/ports` | `client.tunnel.create_gateway_port(id, **params)` | 26.10.5 |  |  |
| DELETE | `/plugin-api/tunnels/gateways/{id}/ports/{portId}` | `client.tunnel.delete_gateway_port(id, port_id)` | 26.10.5 |  |  |
| PATCH | `/plugin-api/tunnels/gateways/{id}/ports/{portId}` | `client.tunnel.update_gateway_port(id, port_id, **params)` | 26.10.5 |  |  |
| POST | `/plugin-api/tunnels/gateways/{id}/scan` | `client.tunnel.scan_gateway_ports(id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/tunnels/saved` | `client.tunnel.list_saved()` | 26.10.5 |  |  |
| PUT | `/plugin-api/tunnels/saved/{hostId}` | `client.tunnel.update_saved(host_id, **params)` | 26.10.5 |  |  |
| GET | `/plugin-api/tunnels/x11/apps` | `client.tunnel.list_x11_apps()` | 26.11.3 |  |  |
| POST | `/plugin-api/tunnels/x11/apps` | `client.tunnel.start_x11_app(**params)` | 26.11.3 |  |  |
| DELETE | `/plugin-api/tunnels/x11/apps/{id}` | `client.tunnel.stop_x11_app(id)` | 26.11.3 |  |  |
| POST | `/ssh/tunnel/cancel` | `client.tunnel.cancel(**params)` | 2.8.0 |  |  |
| POST | `/ssh/tunnel/connect` | `client.tunnel.connect(**params)` | 2.8.0 |  |  |
| POST | `/ssh/tunnel/disconnect` | `client.tunnel.disconnect(**params)` | 2.8.0 |  |  |
| GET | `/ssh/tunnel/status` | `client.tunnel.get_status()` | 2.8.0 |  |  |
| GET | `/ssh/tunnel/status/stream` | `client.tunnel.watch_status()` | 2.8.0 |  |  |
| GET | `/ssh/tunnel/status/{tunnelName}` | `client.tunnel.get_status_by_name(tunnel_name)` | 2.8.0 |  |  |
| POST | `/ssh/tunnel/web-endpoint/open` | `client.tunnel.open_web_endpoint(**params)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.tunnel_presets</code> (4 operations, 4 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/c2s-tunnel-presets` | `client.tunnel_presets.list()` | 2.8.0 |  | ✅ |
| POST | `/c2s-tunnel-presets` | `client.tunnel_presets.create(**params)` | 2.8.0 |  | ✅ |
| DELETE | `/c2s-tunnel-presets/{id}` | `client.tunnel_presets.delete(id)` | 2.8.0 |  | ✅ |
| PUT | `/c2s-tunnel-presets/{id}` | `client.tunnel_presets.update(id, **params)` | 2.8.0 |  | ✅ |

</details>

<details>
<summary><code>client.ups_manager</code> (13 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/ups-manager/summary` | `client.ups_manager.get_summary()` | 26.11.1 |  |  |
| GET | `/plugin-api/ups-manager/{hostId}/detect` | `client.ups_manager.detect(host_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/ups-manager/{hostId}/sources` | `client.ups_manager.list_sources(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/ups-manager/{hostId}/sources` | `client.ups_manager.create_source(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/ups-manager/{hostId}/sources/{id}` | `client.ups_manager.delete_source(host_id, id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/ups-manager/{hostId}/sources/{id}` | `client.ups_manager.update_source(host_id, id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/ups-manager/{hostId}/sources/{id}/commands` | `client.ups_manager.list_source_commands(host_id, id)` | 26.11.1 |  |  |
| POST | `/plugin-api/ups-manager/{hostId}/sources/{id}/commands` | `client.ups_manager.send_source_command(host_id, id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/ups-manager/{hostId}/sources/{id}/energy` | `client.ups_manager.get_source_energy(host_id, id, **params)` | 26.11.2 |  |  |
| GET | `/plugin-api/ups-manager/{hostId}/sources/{id}/events` | `client.ups_manager.list_source_events(host_id, id)` | 26.11.1 |  |  |
| GET | `/plugin-api/ups-manager/{hostId}/sources/{id}/history` | `client.ups_manager.get_source_history(host_id, id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/ups-manager/{hostId}/sources/{id}/status` | `client.ups_manager.get_source_status(host_id, id)` | 26.11.1 |  |  |
| POST | `/plugin-api/ups-manager/{hostId}/test-source` | `client.ups_manager.test_source(host_id, **params)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.uptime</code> (35 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/uptime/hosts/{hostId}/monitors` | `client.uptime.list_host_monitors(host_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/uptime/incidents` | `client.uptime.list_incidents(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/uptime/incidents/{id}/ack` | `client.uptime.acknowledge_incident(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/uptime/maintenance` | `client.uptime.list_maintenance()` | 26.11.1 |  |  |
| POST | `/plugin-api/uptime/maintenance` | `client.uptime.create_maintenance(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/uptime/maintenance/{id}` | `client.uptime.delete_maintenance(id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/uptime/maintenance/{id}` | `client.uptime.update_maintenance(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/uptime/monitors` | `client.uptime.list_monitors()` | 26.11.1 |  |  |
| POST | `/plugin-api/uptime/monitors` | `client.uptime.create_monitor(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/uptime/monitors/hosts` | `client.uptime.create_host_monitors(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/uptime/monitors/test` | `client.uptime.test_monitor(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/uptime/monitors/{id}` | `client.uptime.delete_monitor(id)` | 26.11.1 |  |  |
| GET | `/plugin-api/uptime/monitors/{id}` | `client.uptime.get_monitor(id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/uptime/monitors/{id}` | `client.uptime.update_monitor(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/uptime/monitors/{id}/history` | `client.uptime.get_monitor_history(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/uptime/monitors/{id}/pause` | `client.uptime.pause_monitor(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/uptime/monitors/{id}/push-url` | `client.uptime.rotate_monitor_push_url(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/uptime/monitors/{id}/run` | `client.uptime.run_monitor(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/uptime/monitors/{id}/shares` | `client.uptime.list_monitor_shares(id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/uptime/monitors/{id}/shares` | `client.uptime.update_monitor_shares(id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/uptime/monitors/{id}/watch` | `client.uptime.watch_monitor(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/uptime/pages` | `client.uptime.list_pages()` | 26.11.1 |  |  |
| POST | `/plugin-api/uptime/pages` | `client.uptime.create_page(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/uptime/pages/{id}` | `client.uptime.delete_page(id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/uptime/pages/{id}` | `client.uptime.update_page(id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/uptime/pages/{id}/notes` | `client.uptime.list_page_notes(id)` | 26.11.1 |  |  |
| POST | `/plugin-api/uptime/pages/{id}/notes` | `client.uptime.create_page_note(id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/uptime/pages/{id}/notes/{noteId}` | `client.uptime.delete_page_note(id, note_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/uptime/pages/{id}/notes/{noteId}` | `client.uptime.resolve_page_note(id, note_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/uptime/permissions` | `client.uptime.get_permissions()` | 26.11.1 |  |  |
| POST | `/plugin-api/uptime/push/{token}` | `client.uptime.report_push(token, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/uptime/share-targets` | `client.uptime.list_share_targets()` | 26.11.1 |  |  |
| GET | `/plugin-api/uptime/status/{slug}` | `client.uptime.get_status_page_html(slug)` | 26.11.1 |  |  |
| GET | `/plugin-api/uptime/status/{slug}/data` | `client.uptime.get_status_page(slug)` | 26.11.1 |  |  |
| GET | `/plugin-api/uptime/summary` | `client.uptime.get_summary()` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.user_admin</code> (10 operations, 8 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/users/admin-create` | `client.user_admin.create_user(**params)` | 2.8.0 |  | ✅ |
| GET | `/users/admin/export/{userId}` | `client.user_admin.export_user(user_id)` | 2.8.0 |  | ✅ |
| POST | `/users/admin/reset-password` | `client.user_admin.reset_user_password(**params)` | 2.8.0 |  | ✅ |
| POST | `/users/admin/totp/disable` | `client.user_admin.disable_user_totp(**params)` | 2.8.0 | 2.9.0 |  |
| GET | `/users/count` | `client.user_admin.count()` | 2.8.0 |  | ✅ |
| GET | `/users/db-health` | `client.user_admin.get_db_health()` | 2.8.0 |  | ✅ |
| DELETE | `/users/delete-user` | `client.user_admin.delete_user(**params)` | 2.8.0 |  |  |
| GET | `/users/list` | `client.user_admin.list()` | 2.8.0 |  | ✅ |
| POST | `/users/make-admin` | `client.user_admin.make_admin(**params)` | 2.8.0 |  | ✅ |
| POST | `/users/remove-admin` | `client.user_admin.remove_admin(**params)` | 2.8.0 |  | ✅ |

</details>

<details>
<summary><code>client.user_manager</code> (16 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/plugin-api/user-manager/{hostId}/groups` | `client.user_manager.create_group(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/user-manager/{hostId}/groups/{name}` | `client.user_manager.delete_group(host_id, name)` | 26.11.1 |  |  |
| POST | `/plugin-api/user-manager/{hostId}/groups/{name}/members` | `client.user_manager.update_group_members(host_id, name, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/user-manager/{hostId}/sessions` | `client.user_manager.list_sessions(host_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/user-manager/{hostId}/status` | `client.user_manager.get_status(host_id)` | 26.11.1 |  |  |
| GET | `/plugin-api/user-manager/{hostId}/users` | `client.user_manager.list_users(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/user-manager/{hostId}/users` | `client.user_manager.create_user(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/user-manager/{hostId}/users/{name}` | `client.user_manager.delete_user(host_id, name, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/user-manager/{hostId}/users/{name}` | `client.user_manager.get_user(host_id, name)` | 26.11.1 |  |  |
| PUT | `/plugin-api/user-manager/{hostId}/users/{name}` | `client.user_manager.update_user(host_id, name, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/user-manager/{hostId}/users/{name}/expire-password` | `client.user_manager.expire_password_user(host_id, name, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/user-manager/{hostId}/users/{name}/keys` | `client.user_manager.create_user_key(host_id, name, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/user-manager/{hostId}/users/{name}/keys/{line}` | `client.user_manager.delete_user_key(host_id, name, line, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/user-manager/{hostId}/users/{name}/lock` | `client.user_manager.set_user_lock(host_id, name, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/user-manager/{hostId}/users/{name}/password` | `client.user_manager.set_user_password(host_id, name, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/user-manager/{hostId}/users/{name}/sudo` | `client.user_manager.set_user_sudo(host_id, name, **params)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.users</code> (72 operations, 1 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/totp/status` | `client.users.get_totp_status()` | 2.9.0 |  |  |
| GET | `/users/admin-holds` | `client.users.list_admin_holds()` | 26.11.2 |  |  |
| GET | `/users/admin-holds/settings` | `client.users.get_admin_hold_settings()` | 26.11.2 |  |  |
| PUT | `/users/admin-holds/settings` | `client.users.update_admin_hold_settings(**params)` | 26.11.2 |  |  |
| POST | `/users/admin-holds/{holdId}/cancel` | `client.users.cancel_admin_hold(hold_id, **params)` | 26.11.2 |  |  |
| GET | `/users/admin-host-bypass` | `client.users.get_admin_host_bypass()` | 26.11.2 |  |  |
| PATCH | `/users/admin-host-bypass` | `client.users.update_admin_host_bypass(**params)` | 26.11.2 |  |  |
| POST | `/users/admin/{userId}/disable` | `client.users.disable_user(user_id, **params)` | 26.11.2 |  |  |
| POST | `/users/admin/{userId}/enable` | `client.users.enable_user(user_id, **params)` | 26.11.2 |  |  |
| PATCH | `/users/admin/{userId}/profile` | `client.users.update_user_profile(user_id, **params)` | 26.11.2 |  |  |
| DELETE | `/users/admin/{userId}/second-factors` | `client.users.reset_user_second_factors(user_id)` | 2.9.0 |  |  |
| GET | `/users/admin/{userId}/second-factors` | `client.users.list_user_second_factors(user_id)` | 2.9.0 |  |  |
| GET | `/users/api-keys/mine` | `client.users.list_my_api_keys()` | 26.11.2 |  |  |
| POST | `/users/api-keys/mine` | `client.users.create_my_api_key(**params)` | 26.12.0 |  |  |
| POST | `/users/api-keys/mine/revoke-all` | `client.users.revoke_all_my_api_keys(**params)` | 26.11.2 |  |  |
| DELETE | `/users/api-keys/mine/{keyId}` | `client.users.delete_my_api_key(key_id)` | 26.11.2 |  |  |
| GET | `/users/auth/methods` | `client.users.list_auth_methods()` | 2.9.0 |  |  |
| POST | `/users/auth/second-factor/{factorId}/challenge` | `client.users.challenge_second_factor(factor_id, **params)` | 2.9.0 |  |  |
| POST | `/users/auth/second-factor/{factorId}/verify` | `client.users.verify_second_factor(factor_id, **params)` | 2.9.0 |  |  |
| GET | `/users/auth/step-up/factors` | `client.users.list_step_up_factors()` | 26.11.1 |  |  |
| POST | `/users/auth/step-up/{factorId}/challenge` | `client.users.challenge_step_up(factor_id, **params)` | 26.11.1 |  |  |
| POST | `/users/auth/step-up/{factorId}/verify` | `client.users.verify_step_up(factor_id, **params)` | 26.11.1 |  |  |
| POST | `/users/auth/{methodId}/options` | `client.users.get_login_options(method_id, **params)` | 26.11.2 |  |  |
| POST | `/users/auth/{methodId}/verify` | `client.users.verify_login(method_id, **params)` | 2.9.0 |  |  |
| POST | `/users/change-password` | `client.users.change_password(**params)` | 2.8.0 |  |  |
| POST | `/users/complete-reset` | `client.users.complete_reset(**params)` | 2.8.0 |  |  |
| POST | `/users/create` | `client.users.register(**params)` | 2.8.0 |  |  |
| GET | `/users/credential-storage` | `client.users.get_credential_storage()` | 26.11.1 |  |  |
| PATCH | `/users/credential-storage` | `client.users.update_credential_storage(**params)` | 26.11.1 |  |  |
| GET | `/users/data-status` | `client.users.get_data_status()` | 2.8.0 |  |  |
| DELETE | `/users/delete-account` | `client.users.delete_account(**params)` | 2.8.0 |  |  |
| GET | `/users/external-signup-approval` | `client.users.get_external_signup_approval()` | 26.11.2 |  |  |
| PATCH | `/users/external-signup-approval` | `client.users.update_external_signup_approval(**params)` | 26.11.2 |  |  |
| GET | `/users/host-key-policy` | `client.users.get_host_key_policy()` | 26.11.2 |  |  |
| PATCH | `/users/host-key-policy` | `client.users.update_host_key_policy(**params)` | 26.11.2 |  |  |
| GET | `/users/https-settings` | `client.users.get_https_settings()` | 26.10.3 |  |  |
| PATCH | `/users/https-settings` | `client.users.update_https_settings(**params)` | 26.10.3 |  |  |
| POST | `/users/initiate-reset` | `client.users.initiate_reset(**params)` | 2.8.0 |  |  |
| GET | `/users/invites` | `client.users.list_invites()` | 26.11.2 |  |  |
| POST | `/users/invites` | `client.users.create_invite(**params)` | 26.11.2 |  |  |
| GET | `/users/invites/redeem/{token}` | `client.users.check_invite(token)` | 26.11.2 |  |  |
| POST | `/users/invites/redeem/{token}/accept` | `client.users.accept_invite(token, **params)` | 26.11.2 |  |  |
| DELETE | `/users/invites/{id}` | `client.users.delete_invite(id)` | 26.11.2 |  |  |
| POST | `/users/link-oidc-to-password` | `client.users.link_oidc_to_password(**params)` | 2.8.0 |  |  |
| POST | `/users/logout` | `client.users.logout()` | 2.8.0 |  |  |
| GET | `/users/me` | `client.users.get_me()` | 2.8.0 |  | ✅ |
| POST | `/users/me/dismiss-donation-modal` | `client.users.dismiss_donation_modal()` | 2.8.0 | 26.10.0 |  |
| PATCH | `/users/me/profile` | `client.users.update_my_profile(**params)` | 26.11.2 |  |  |
| GET | `/users/me/token` | `client.users.get_token()` | 2.8.0 |  |  |
| GET | `/users/notification-private-endpoints` | `client.users.list_notification_private_endpoints()` | 2.9.0 |  |  |
| PATCH | `/users/notification-private-endpoints` | `client.users.update_notification_private_endpoints(**params)` | 2.9.0 |  |  |
| POST | `/users/proxy-login` | `client.users.proxy_login()` | 2.8.0 |  |  |
| GET | `/users/second-factor-after-external-login` | `client.users.get_second_factor_after_external_login()` | 2.9.0 |  |  |
| PATCH | `/users/second-factor-after-external-login` | `client.users.update_second_factor_after_external_login(**params)` | 2.9.0 |  |  |
| GET | `/users/sessions` | `client.users.list_sessions()` | 2.8.0 |  |  |
| POST | `/users/sessions/revoke-all` | `client.users.revoke_all_sessions(**params)` | 2.8.0 |  |  |
| POST | `/users/sessions/revoke-everyone` | `client.users.revoke_everyone_sessions(**params)` | 26.11.2 |  |  |
| DELETE | `/users/sessions/{sessionId}` | `client.users.revoke_session(session_id)` | 2.8.0 |  |  |
| GET | `/users/terminal-image-storage-settings` | `client.users.get_terminal_image_storage_settings()` | 2.8.0 | 2.9.0 |  |
| PATCH | `/users/terminal-image-storage-settings` | `client.users.update_terminal_image_storage_settings(**params)` | 2.8.0 | 2.9.0 |  |
| POST | `/users/terminal-image-storage-settings/test` | `client.users.test_terminal_image_storage_settings(**params)` | 2.8.0 |  |  |
| GET | `/users/tls-certificate` | `client.users.get_tls_certificate()` | 2.9.0 |  |  |
| POST | `/users/tls-certificate` | `client.users.upload_tls_certificate(**params)` | 2.9.0 |  |  |
| POST | `/users/totp/backup-codes` | `client.users.get_totp_backup_codes(**params)` | 2.8.0 |  |  |
| POST | `/users/totp/disable` | `client.users.disable_totp(**params)` | 2.8.0 |  |  |
| POST | `/users/totp/enable` | `client.users.enable_totp(**params)` | 2.8.0 |  |  |
| POST | `/users/totp/setup` | `client.users.setup_totp(**params)` | 2.8.0 |  |  |
| POST | `/users/unlink-oidc-from-password` | `client.users.unlink_oidc_from_password(**params)` | 2.8.0 |  |  |
| POST | `/users/unlock-data` | `client.users.unlock_data(**params)` | 2.8.0 |  |  |
| POST | `/users/verify-reset-code` | `client.users.verify_reset_code(**params)` | 2.8.0 |  |  |
| POST | `/users/ws-ticket` | `client.users.create_ws_ticket(**params)` | 26.10.0 |  |  |
| POST | `/users/ws-ticket/api-key` | `client.users.create_api_key_ws_ticket(**params)` | 26.10.3 |  |  |

</details>

<details>
<summary><code>client.vault</code> (4 operations, 4 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/vault/profiles` | `client.vault.list_profiles()` | 2.8.0 |  | ✅ |
| POST | `/vault/profiles` | `client.vault.create_profile(**params)` | 2.8.0 |  | ✅ |
| DELETE | `/vault/profiles/{id}` | `client.vault.delete_profile(id)` | 2.8.0 |  | ✅ |
| PUT | `/vault/profiles/{id}` | `client.vault.update_profile(id, **params)` | 2.8.0 |  | ✅ |

</details>

<details>
<summary><code>client.virtual_machines</code> (41 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/install` | `client.virtual_machines.install(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/virtual-machines/hosts/{hostId}/inventory` | `client.virtual_machines.get_inventory(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/virtual-machines/hosts/{hostId}/jobs` | `client.virtual_machines.list_jobs(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/jobs/{id}/cancel` | `client.virtual_machines.cancel_job(host_id, id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/virtual-machines/hosts/{hostId}/networks` | `client.virtual_machines.list_networks(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/networks` | `client.virtual_machines.create_network(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/virtual-machines/hosts/{hostId}/networks/{name}` | `client.virtual_machines.delete_network(host_id, name)` | 26.11.1 |  |  |
| GET | `/plugin-api/virtual-machines/hosts/{hostId}/networks/{name}/leases` | `client.virtual_machines.list_network_leases(host_id, name)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/networks/{name}/{action}` | `client.virtual_machines.run_network_action(host_id, name, action, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/pools` | `client.virtual_machines.create_pool(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/virtual-machines/hosts/{hostId}/pools/{name}` | `client.virtual_machines.delete_pool(host_id, name)` | 26.11.1 |  |  |
| GET | `/plugin-api/virtual-machines/hosts/{hostId}/pools/{name}/volumes` | `client.virtual_machines.list_pool_volumes(host_id, name)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/virtual-machines/hosts/{hostId}/pools/{name}/volumes/{volume}` | `client.virtual_machines.delete_pool_volume(host_id, name, volume)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/pools/{name}/{action}` | `client.virtual_machines.run_pool_action(host_id, name, action, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/pools/{poolName}/download` | `client.virtual_machines.download_to_pool(host_id, pool_name, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/pools/{poolName}/volumes` | `client.virtual_machines.create_pool_volume(host_id, pool_name, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/virtual-machines/hosts/{hostId}/status` | `client.virtual_machines.get_status(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/vms` | `client.virtual_machines.create(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}` | `client.virtual_machines.delete(host_id, uuid, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}` | `client.virtual_machines.retrieve(host_id, uuid)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/autostart` | `client.virtual_machines.set_autostart(host_id, uuid, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/clone` | `client.virtual_machines.clone(host_id, uuid, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/console` | `client.virtual_machines.open_console(host_id, uuid, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/disks` | `client.virtual_machines.create_disk(host_id, uuid, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/disks/{target}` | `client.virtual_machines.detach_disk(host_id, uuid, target)` | 26.11.1 |  |  |
| PATCH | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/hardware` | `client.virtual_machines.update_hardware(host_id, uuid, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/media` | `client.virtual_machines.set_media(host_id, uuid, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/nics` | `client.virtual_machines.create_nic(host_id, uuid, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/nics/{mac}` | `client.virtual_machines.delete_nic(host_id, uuid, mac)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/power/{action}` | `client.virtual_machines.set_power(host_id, uuid, action, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/snapshots` | `client.virtual_machines.list_snapshots(host_id, uuid)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/snapshots` | `client.virtual_machines.create_snapshot(host_id, uuid, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/snapshots/{name}` | `client.virtual_machines.delete_snapshot(host_id, uuid, name)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/snapshots/{name}/revert` | `client.virtual_machines.revert_snapshot(host_id, uuid, name, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/stats` | `client.virtual_machines.get_stats(host_id, uuid)` | 26.11.1 |  |  |
| POST | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/use-vnc` | `client.virtual_machines.use_vnc(host_id, uuid, **params)` | 26.11.1 |  |  |
| PUT | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/watch` | `client.virtual_machines.set_watch(host_id, uuid, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/xml` | `client.virtual_machines.get_xml(host_id, uuid)` | 26.11.1 |  |  |
| PUT | `/plugin-api/virtual-machines/hosts/{hostId}/vms/{uuid}/xml` | `client.virtual_machines.update_xml(host_id, uuid, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/virtual-machines/images` | `client.virtual_machines.list_images()` | 26.11.1 |  |  |
| GET | `/plugin-api/virtual-machines/summary` | `client.virtual_machines.get_summary(**params)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.wake_on_lan</code> (12 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/wake-on-lan/devices` | `client.wake_on_lan.list_devices()` | 26.11.1 |  |  |
| POST | `/plugin-api/wake-on-lan/devices` | `client.wake_on_lan.create_device(**params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/wake-on-lan/devices/{hostId}` | `client.wake_on_lan.delete_device(host_id)` | 26.12.0 |  |  |
| GET | `/plugin-api/wake-on-lan/devices/{hostId}` | `client.wake_on_lan.get_device(host_id)` | 26.11.1 |  |  |
| PUT | `/plugin-api/wake-on-lan/devices/{hostId}` | `client.wake_on_lan.update_device(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/wake-on-lan/devices/{hostId}/shutdown` | `client.wake_on_lan.shutdown_device(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/wake-on-lan/devices/{hostId}/sleep` | `client.wake_on_lan.sleep_device(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/wake-on-lan/devices/{hostId}/test` | `client.wake_on_lan.test_device(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/wake-on-lan/devices/{hostId}/wake` | `client.wake_on_lan.wake_device(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/wake-on-lan/scan` | `client.wake_on_lan.scan(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/wake-on-lan/scan/attach` | `client.wake_on_lan.attach_scan(**params)` | 26.11.1 |  |  |
| GET | `/plugin-api/wake-on-lan/status` | `client.wake_on_lan.get_status()` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.web_endpoint</code> (3 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| POST | `/plugin-api/web-endpoint/open-termix` | `client.web_endpoint.open_termix(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/web-endpoint/proxy` | `client.web_endpoint.open_proxy(**params)` | 26.10.2 |  |  |
| POST | `/plugin-api/web-endpoint/view` | `client.web_endpoint.open_view(**params)` | 26.11.2 |  |  |

</details>

<details>
<summary><code>client.web_servers</code> (21 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/web-servers/summary` | `client.web_servers.get_summary(**params)` | 26.11.1 |  |  |
| GET | `/plugin-api/web-servers/{hostId}/file` | `client.web_servers.get_file(host_id, **params)` | 26.11.1 |  |  |
| PUT | `/plugin-api/web-servers/{hostId}/file` | `client.web_servers.update_file(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/web-servers/{hostId}/files` | `client.web_servers.list_files(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/web-servers/{hostId}/install` | `client.web_servers.install(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/web-servers/{hostId}/install-certbot` | `client.web_servers.install_certbot(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/web-servers/{hostId}/log` | `client.web_servers.read_log(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/web-servers/{hostId}/logs` | `client.web_servers.list_logs(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/web-servers/{hostId}/service` | `client.web_servers.run_service_action(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/web-servers/{hostId}/sites` | `client.web_servers.list_sites(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/web-servers/{hostId}/sites` | `client.web_servers.create_site(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/web-servers/{hostId}/sites/preview` | `client.web_servers.preview_site(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/web-servers/{hostId}/sites/{server}/{name}` | `client.web_servers.delete_site(host_id, server, name)` | 26.11.1 |  |  |
| GET | `/plugin-api/web-servers/{hostId}/sites/{server}/{name}` | `client.web_servers.get_site(host_id, server, name)` | 26.11.1 |  |  |
| PUT | `/plugin-api/web-servers/{hostId}/sites/{server}/{name}` | `client.web_servers.update_site(host_id, server, name, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/web-servers/{hostId}/sites/{server}/{name}/certificate` | `client.web_servers.issue_site_certificate(host_id, server, name, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/web-servers/{hostId}/sites/{server}/{name}/disable` | `client.web_servers.disable_site(host_id, server, name, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/web-servers/{hostId}/sites/{server}/{name}/enable` | `client.web_servers.enable_site(host_id, server, name, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/web-servers/{hostId}/status` | `client.web_servers.get_status(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/web-servers/{hostId}/test` | `client.web_servers.test(host_id, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/web-servers/{hostId}/watch` | `client.web_servers.watch(host_id, **params)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.webauthn</code> (11 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/webauthn/login-options` | `client.webauthn.get_login_options()` | 26.10.6 |  |  |
| GET | `/plugin-api/webauthn/second-factor` | `client.webauthn.get_second_factor()` | 26.10.3 |  |  |
| POST | `/plugin-api/webauthn/second-factor/disable` | `client.webauthn.disable_second_factor(**params)` | 26.10.3 |  |  |
| POST | `/plugin-api/webauthn/second-factor/enable` | `client.webauthn.enable_second_factor(**params)` | 26.10.3 |  |  |
| POST | `/plugin-api/webauthn/second-factor/proof-options` | `client.webauthn.get_second_factor_proof_options(**params)` | 26.11.1 |  |  |
| POST | `/users/webauthn/authenticate/options` | `client.webauthn.authenticate_options(**params)` | 2.8.0 |  |  |
| POST | `/users/webauthn/authenticate/verify` | `client.webauthn.authenticate_verify(**params)` | 2.8.0 |  |  |
| GET | `/users/webauthn/credentials` | `client.webauthn.list_credentials()` | 2.8.0 |  |  |
| DELETE | `/users/webauthn/credentials/{credentialId}` | `client.webauthn.delete_credential(credential_id)` | 2.8.0 |  |  |
| POST | `/users/webauthn/register/options` | `client.webauthn.register_options(**params)` | 2.8.0 |  |  |
| POST | `/users/webauthn/register/verify` | `client.webauthn.register_verify(**params)` | 2.8.0 |  |  |

</details>

<details>
<summary><code>client.wireguard</code> (17 operations)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/plugin-api/wireguard/summary` | `client.wireguard.get_summary(**params)` | 26.11.1 |  |  |
| POST | `/plugin-api/wireguard/{hostId}/install` | `client.wireguard.install(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/wireguard/{hostId}/interfaces` | `client.wireguard.list_interfaces(host_id)` | 26.11.1 |  |  |
| POST | `/plugin-api/wireguard/{hostId}/interfaces` | `client.wireguard.create_interface(host_id, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/wireguard/{hostId}/interfaces/{iface}` | `client.wireguard.delete_interface(host_id, iface)` | 26.11.1 |  |  |
| PUT | `/plugin-api/wireguard/{hostId}/interfaces/{iface}` | `client.wireguard.update_interface(host_id, iface, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/wireguard/{hostId}/interfaces/{iface}/clients` | `client.wireguard.list_interface_clients(host_id, iface)` | 26.11.1 |  |  |
| POST | `/plugin-api/wireguard/{hostId}/interfaces/{iface}/clients` | `client.wireguard.create_interface_client(host_id, iface, **params)` | 26.11.1 |  |  |
| DELETE | `/plugin-api/wireguard/{hostId}/interfaces/{iface}/clients/{name}` | `client.wireguard.delete_interface_client(host_id, iface, name)` | 26.11.1 |  |  |
| GET | `/plugin-api/wireguard/{hostId}/interfaces/{iface}/clients/{name}/config` | `client.wireguard.get_client_config(host_id, iface, name)` | 26.11.1 |  |  |
| POST | `/plugin-api/wireguard/{hostId}/interfaces/{iface}/clients/{name}/rotate` | `client.wireguard.rotate_client(host_id, iface, name, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/wireguard/{hostId}/interfaces/{iface}/clients/{name}/state` | `client.wireguard.set_client_state(host_id, iface, name, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/wireguard/{hostId}/interfaces/{iface}/config` | `client.wireguard.get_interface_config(host_id, iface)` | 26.11.1 |  |  |
| PUT | `/plugin-api/wireguard/{hostId}/interfaces/{iface}/config` | `client.wireguard.update_interface_config(host_id, iface, **params)` | 26.11.1 |  |  |
| POST | `/plugin-api/wireguard/{hostId}/interfaces/{iface}/service/{action}` | `client.wireguard.run_interface_action(host_id, iface, action, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/wireguard/{hostId}/logs` | `client.wireguard.list_logs(host_id, **params)` | 26.11.1 |  |  |
| GET | `/plugin-api/wireguard/{hostId}/status` | `client.wireguard.get_status(host_id)` | 26.11.1 |  |  |

</details>

<details>
<summary><code>client.workspaces</code> (11 operations, 11 live-tested)</summary>

| Method | Path | SDK call | Since | Removed in | Live-tested |
|---|---|---|---|---|---|
| GET | `/workspaces` | `client.workspaces.list()` | 2.8.0 |  | ✅ |
| POST | `/workspaces` | `client.workspaces.create(**params)` | 2.8.0 |  | ✅ |
| GET | `/workspaces/last-session` | `client.workspaces.get_last_session()` | 2.8.0 |  | ✅ |
| PUT | `/workspaces/last-session` | `client.workspaces.save_last_session(**params)` | 2.8.0 |  | ✅ |
| DELETE | `/workspaces/{id}` | `client.workspaces.delete(id)` | 2.8.0 |  | ✅ |
| PATCH | `/workspaces/{id}` | `client.workspaces.update(id, **params)` | 2.8.0 |  | ✅ |
| POST | `/workspaces/{id}/apply` | `client.workspaces.apply(id)` | 2.8.0 |  | ✅ |
| PUT | `/workspaces/{id}/content` | `client.workspaces.set_content(id, **params)` | 2.8.0 |  | ✅ |
| POST | `/workspaces/{id}/duplicate` | `client.workspaces.duplicate(id, **params)` | 2.8.0 |  | ✅ |
| POST | `/workspaces/{id}/set-default` | `client.workspaces.set_default(id)` | 2.8.0 |  | ✅ |
| POST | `/workspaces/{id}/unset-default` | `client.workspaces.unset_default(id)` | 2.8.0 |  | ✅ |

</details>
<!-- routes-table end -->

## What's generated vs. hand-written

`src/termix_sdk/resources/`, `models/`, and `types/` are generated by
`tools/sdk-gen/generate.py` from `spec/termix-openapi.json` and
`tools/sdk-gen/config/resource-map.json` — don't hand-edit them, changes
will be overwritten on the next run. Everything else (`_client.py`,
`_error.py`, `_object.py`, `_session.py`, `_sse.py`, ...) is hand-written
core, adapted from [stripe/stripe-python](https://github.com/stripe/stripe-python)
where noted — see [NOTICE](NOTICE) for the MIT attribution this carries.

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check .
mypy
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for how the spec/generator/tests
fit together and how to regenerate the SDK after a Termix release.

## Documentation

- [Routes covered](#routes-covered): every endpoint the SDK implements, next to the SDK call for it.
- [Generating our own Termix API spec](tools/spec-gen/docs/spec-generation-strategy.md): why the SDK does not rely on the official `openapi.json`, and how the spec is derived from the Termix backend source (route discovery, auth, typed request bodies, every response per status code, Drizzle schema, test examples).
- [CHANGELOG.md](CHANGELOG.md)
- [CONTRIBUTING.md](CONTRIBUTING.md)

## License

MIT — see [LICENSE](LICENSE). Portions adapted from stripe-python are
also MIT; see [NOTICE](NOTICE).
