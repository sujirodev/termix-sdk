# Adapted from stripe-python (stripe/_stripe_client.py), MIT License,
# Copyright (c) 2010-2018 Stripe. See NOTICE for the full license text.
"""AsyncTermixClient: the async entry point, kept as its own class rather
than `x_async()` methods on `TermixClient` (docs/sdk-plan.md section 2,
item 7). See `_client.py` for the sync twin this mirrors line for line.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ._api_requestor import AsyncAPIRequestor
from ._client_options import ClientOptions
from ._http_client import AsyncHTTPClient
from ._request_options import RequestOptions
from ._response import TermixResponse

# --- generated resource imports start ---

from .resources import ai as _ai
from .resources import alerts as _alerts
from .resources import ansible as _ansible
from .resources import api_keys as _api_keys
from .resources import audit as _audit
from .resources import automations as _automations
from .resources import backups as _backups
from .resources import certificates as _certificates
from .resources import classic_layout as _classic_layout
from .resources import cloud_providers as _cloud_providers
from .resources import collab as _collab
from .resources import credentials as _credentials
from .resources import cron as _cron
from .resources import dashboard as _dashboard
from .resources import database as _database
from .resources import databases as _databases
from .resources import dns as _dns
from .resources import docker as _docker
from .resources import encryption as _encryption
from .resources import file_manager as _file_manager
from .resources import firewall as _firewall
from .resources import fleets as _fleets
from .resources import git as _git
from .resources import guacamole as _guacamole
from .resources import homepage as _homepage
from .resources import host_file_manager as _host_file_manager
from .resources import hosts as _hosts
from .resources import hosts_config as _hosts_config
from .resources import import_export as _import_export
from .resources import instance_settings as _instance_settings
from .resources import ip_kvm as _ip_kvm
from .resources import kubernetes as _kubernetes
from .resources import ldap as _ldap
from .resources import log_search as _log_search
from .resources import login_security as _login_security
from .resources import metrics as _metrics
from .resources import network_devices as _network_devices
from .resources import network_topology as _network_topology
from .resources import notes as _notes
from .resources import object_storage as _object_storage
from .resources import open_tabs as _open_tabs
from .resources import operations as _operations
from .resources import operations_center as _operations_center
from .resources import out_of_band as _out_of_band
from .resources import package_manager as _package_manager
from .resources import plugins as _plugins
from .resources import preferences as _preferences
from .resources import privileged_access as _privileged_access
from .resources import process_manager as _process_manager
from .resources import proxmox as _proxmox
from .resources import proxmox_stats as _proxmox_stats
from .resources import rbac as _rbac
from .resources import reverse_proxy as _reverse_proxy
from .resources import samba as _samba
from .resources import scim as _scim
from .resources import secret_sources as _secret_sources
from .resources import security_center as _security_center
from .resources import service_manager as _service_manager
from .resources import session_logs as _session_logs
from .resources import session_sharing as _session_sharing
from .resources import snippets as _snippets
from .resources import sso as _sso
from .resources import storage_health as _storage_health
from .resources import sync as _sync
from .resources import system as _system
from .resources import tailscale as _tailscale
from .resources import telemetry as _telemetry
from .resources import terminal as _terminal
from .resources import termix_id as _termix_id
from .resources import tmux as _tmux
from .resources import tunnel as _tunnel
from .resources import tunnel_presets as _tunnel_presets
from .resources import ups_manager as _ups_manager
from .resources import uptime as _uptime
from .resources import user_admin as _user_admin
from .resources import user_manager as _user_manager
from .resources import users as _users
from .resources import vault as _vault
from .resources import virtual_machines as _virtual_machines
from .resources import wake_on_lan as _wake_on_lan
from .resources import web_endpoint as _web_endpoint
from .resources import web_servers as _web_servers
from .resources import webauthn as _webauthn
from .resources import wireguard as _wireguard
from .resources import workspaces as _workspaces

# --- generated resource imports end ---

if TYPE_CHECKING:
    from ._auth import AsyncPendingTOTP


class AsyncTermixClient:
    """
    Example:
        >>> client = AsyncTermixClient(base_url="https://termix.example.com", api_key="tmx_...")
        >>> await client.request("GET", "/health")
    """

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None = None,
        jwt: str | None = None,
        service_urls: dict[str, str] | None = None,
        timeout: float = 30.0,
        verify: bool = True,
        max_network_retries: int = 2,
        default_headers: dict[str, str] | None = None,
        server_version: str | None = None,
        _http_client: AsyncHTTPClient | None = None,
    ) -> None:
        self._options = ClientOptions(
            base_url=base_url,
            service_urls=service_urls,
            api_key=api_key,
            jwt=jwt,
            timeout=timeout,
            verify=verify,
            max_network_retries=max_network_retries,
            default_headers=default_headers,
            server_version=server_version,
        )
        self._requestor = AsyncAPIRequestor(self._options, http_client=_http_client)
        self._init_resources()

    def _init_resources(self) -> None:
        """Async mirror of `TermixClient._init_resources` — see its docstring."""

        # --- generated resource attributes start ---

        self.ai = _ai.AsyncAiService(self._requestor)
        self.alerts = _alerts.AsyncAlertsService(self._requestor)
        self.ansible = _ansible.AsyncAnsibleService(self._requestor)
        self.api_keys = _api_keys.AsyncApiKeysService(self._requestor)
        self.audit = _audit.AsyncAuditService(self._requestor)
        self.automations = _automations.AsyncAutomationsService(self._requestor)
        self.backups = _backups.AsyncBackupsService(self._requestor)
        self.certificates = _certificates.AsyncCertificatesService(self._requestor)
        self.classic_layout = _classic_layout.AsyncClassicLayoutService(self._requestor)
        self.cloud_providers = _cloud_providers.AsyncCloudProvidersService(self._requestor)
        self.collab = _collab.AsyncCollabService(self._requestor)
        self.credentials = _credentials.AsyncCredentialsService(self._requestor)
        self.cron = _cron.AsyncCronService(self._requestor)
        self.dashboard = _dashboard.AsyncDashboardService(self._requestor)
        self.database = _database.AsyncDatabaseService(self._requestor)
        self.databases = _databases.AsyncDatabasesService(self._requestor)
        self.dns = _dns.AsyncDnsService(self._requestor)
        self.docker = _docker.AsyncDockerService(self._requestor)
        self.encryption = _encryption.AsyncEncryptionService(self._requestor)
        self.file_manager = _file_manager.AsyncFileManagerService(self._requestor)
        self.firewall = _firewall.AsyncFirewallService(self._requestor)
        self.fleets = _fleets.AsyncFleetsService(self._requestor)
        self.git = _git.AsyncGitService(self._requestor)
        self.guacamole = _guacamole.AsyncGuacamoleService(self._requestor)
        self.homepage = _homepage.AsyncHomepageService(self._requestor)
        self.host_file_manager = _host_file_manager.AsyncHostFileManagerService(self._requestor)
        self.hosts = _hosts.AsyncHostsService(self._requestor)
        self.hosts_config = _hosts_config.AsyncHostsConfigService(self._requestor)
        self.import_export = _import_export.AsyncImportExportService(self._requestor)
        self.instance_settings = _instance_settings.AsyncInstanceSettingsService(self._requestor)
        self.ip_kvm = _ip_kvm.AsyncIpKvmService(self._requestor)
        self.kubernetes = _kubernetes.AsyncKubernetesService(self._requestor)
        self.ldap = _ldap.AsyncLdapService(self._requestor)
        self.log_search = _log_search.AsyncLogSearchService(self._requestor)
        self.login_security = _login_security.AsyncLoginSecurityService(self._requestor)
        self.metrics = _metrics.AsyncMetricsService(self._requestor)
        self.network_devices = _network_devices.AsyncNetworkDevicesService(self._requestor)
        self.network_topology = _network_topology.AsyncNetworkTopologyService(self._requestor)
        self.notes = _notes.AsyncNotesService(self._requestor)
        self.object_storage = _object_storage.AsyncObjectStorageService(self._requestor)
        self.open_tabs = _open_tabs.AsyncOpenTabsService(self._requestor)
        self.operations = _operations.AsyncOperationsService(self._requestor)
        self.operations_center = _operations_center.AsyncOperationsCenterService(self._requestor)
        self.out_of_band = _out_of_band.AsyncOutOfBandService(self._requestor)
        self.package_manager = _package_manager.AsyncPackageManagerService(self._requestor)
        self.plugins = _plugins.AsyncPluginsService(self._requestor)
        self.preferences = _preferences.AsyncPreferencesService(self._requestor)
        self.privileged_access = _privileged_access.AsyncPrivilegedAccessService(self._requestor)
        self.process_manager = _process_manager.AsyncProcessManagerService(self._requestor)
        self.proxmox = _proxmox.AsyncProxmoxService(self._requestor)
        self.proxmox_stats = _proxmox_stats.AsyncProxmoxStatsService(self._requestor)
        self.rbac = _rbac.AsyncRbacService(self._requestor)
        self.reverse_proxy = _reverse_proxy.AsyncReverseProxyService(self._requestor)
        self.samba = _samba.AsyncSambaService(self._requestor)
        self.scim = _scim.AsyncScimService(self._requestor)
        self.secret_sources = _secret_sources.AsyncSecretSourcesService(self._requestor)
        self.security_center = _security_center.AsyncSecurityCenterService(self._requestor)
        self.service_manager = _service_manager.AsyncServiceManagerService(self._requestor)
        self.session_logs = _session_logs.AsyncSessionLogsService(self._requestor)
        self.session_sharing = _session_sharing.AsyncSessionSharingService(self._requestor)
        self.snippets = _snippets.AsyncSnippetsService(self._requestor)
        self.sso = _sso.AsyncSsoService(self._requestor)
        self.storage_health = _storage_health.AsyncStorageHealthService(self._requestor)
        self.sync = _sync.AsyncSyncService(self._requestor)
        self.system = _system.AsyncSystemService(self._requestor)
        self.tailscale = _tailscale.AsyncTailscaleService(self._requestor)
        self.telemetry = _telemetry.AsyncTelemetryService(self._requestor)
        self.terminal = _terminal.AsyncTerminalService(self._requestor)
        self.termix_id = _termix_id.AsyncTermixIdService(self._requestor)
        self.tmux = _tmux.AsyncTmuxService(self._requestor)
        self.tunnel = _tunnel.AsyncTunnelService(self._requestor)
        self.tunnel_presets = _tunnel_presets.AsyncTunnelPresetsService(self._requestor)
        self.ups_manager = _ups_manager.AsyncUpsManagerService(self._requestor)
        self.uptime = _uptime.AsyncUptimeService(self._requestor)
        self.user_admin = _user_admin.AsyncUserAdminService(self._requestor)
        self.user_manager = _user_manager.AsyncUserManagerService(self._requestor)
        self.users = _users.AsyncUsersService(self._requestor)
        self.vault = _vault.AsyncVaultService(self._requestor)
        self.virtual_machines = _virtual_machines.AsyncVirtualMachinesService(self._requestor)
        self.wake_on_lan = _wake_on_lan.AsyncWakeOnLanService(self._requestor)
        self.web_endpoint = _web_endpoint.AsyncWebEndpointService(self._requestor)
        self.web_servers = _web_servers.AsyncWebServersService(self._requestor)
        self.webauthn = _webauthn.AsyncWebauthnService(self._requestor)
        self.wireguard = _wireguard.AsyncWireguardService(self._requestor)
        self.workspaces = _workspaces.AsyncWorkspacesService(self._requestor)

        # --- generated resource attributes end ---

    @classmethod
    def _with_options(
        cls, options: ClientOptions, requestor: AsyncAPIRequestor
    ) -> AsyncTermixClient:
        instance = cls.__new__(cls)
        instance._options = options
        instance._requestor = requestor
        instance._init_resources()
        return instance

    @classmethod
    async def login(
        cls,
        *,
        base_url: str,
        username: str,
        password: str,
        remember_me: bool = False,
        service_urls: dict[str, str] | None = None,
        timeout: float = 30.0,
        verify: bool = True,
        max_network_retries: int = 2,
        default_headers: dict[str, str] | None = None,
        server_version: str | None = None,
        _http_client: AsyncHTTPClient | None = None,
    ) -> AsyncTermixClient | AsyncPendingTOTP:
        """Async mirror of `TermixClient.login()` — see its docstring and
        `_auth.py`.
        """
        from ._auth import login_async

        return await login_async(
            base_url=base_url,
            username=username,
            password=password,
            remember_me=remember_me,
            service_urls=service_urls,
            timeout=timeout,
            verify=verify,
            max_network_retries=max_network_retries,
            default_headers=default_headers,
            server_version=server_version,
            _http_client=_http_client,
        )

    async def request(
        self,
        method: str,
        path: str,
        *,
        service: str | None = None,
        query: Mapping[str, Any] | None = None,
        json_body: Any | None = None,
        files: Mapping[str, Any] | None = None,
        options: RequestOptions | None = None,
    ) -> TermixResponse | None:
        return await self._requestor.request(
            method,
            path,
            service=service,
            query=query,
            json_body=json_body,
            files=files,
            options=options,
        )

    async def server_version(self) -> str | None:
        """The server's Termix version: `server_version=` if it was given,
        else asked from the server once and remembered. `None` if the server
        wouldn't say, in which case the newest release is assumed.
        """
        return await self._requestor.server_version()

    async def supports(self, module: str, method_name: str) -> bool:
        """Whether this server's release has `client.<module>.<method_name>()`.

        Meant for hiding what would only raise `UnsupportedOperationError`.
        """
        from .operations import OPERATIONS

        return OPERATIONS[module, method_name].route_for(await self.server_version()) is not None

    async def close(self) -> None:
        await self._requestor.close()

    async def __aenter__(self) -> AsyncTermixClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()
