"""Loopback-only HTTP server for the local console.

Design constraints:

* bind ``127.0.0.1`` only -- there is no remote mode in v0.1;
* the browser receives a random bearer token in the URL fragment, stores it in
  ``sessionStorage``, and never puts it in a cookie or a query string;
* every ``/api/v1/*`` request requires that token; the static shell does not;
* every response carries a restrictive CSP and no-store caching;
* only exact, known asset paths are served, so no request can walk the
  filesystem;
* repository views are read-only. Safe writes are the loopback workspace
  registry (``POST /api/v1/workspace/repos`` / ``active``), an explicitly
  previewed local scaffold (``POST .../actions/scaffold``), non-secret App
  registration entries in ``root/apps.yaml`` (``POST .../actions/apps``),
  secret-free setup candidates (``POST .../actions/setup``), reviewer
  plans plus public-key roster entries (``POST .../actions/reviewers``),
  and local per-seat reviewer key generation into the injected SecretStore
  (``POST .../actions/reviewer-keygen``); all
  require the bearer token, a same-origin request, ``application/json``, and a
  bounded body. Every repository write additionally requires the short-lived HMAC
  ``preview_token`` returned by its preview, bound to the repo and the
  previewed write set. Admission environment secret sync is preview-only until
  a matching token is confirmed, then uses the injected local admin transport
  (an already-authorized local ``gh`` credential by default) without returning
  tokens or secret values. App installation, private keys, root, and canary
  remain terminal/operator actions.
"""

from __future__ import annotations

import hmac
import json
import re
import secrets
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qsl, urlsplit

from ..hosts.environment_sync import EnvironmentSyncError
from .repo_source import RepoSourceError, materialize_repo_source, parse_repo_source
from .detection import build_detection
from .ci_binding import default_ci_binding_state_dir
from .identity_provisioner import (
    IdentityProvisioningError,
    LocalIdentityService,
    LocalSecretStore,
    default_identity_state_dir,
)
from .reviewer_keys import ReviewerKeyError, ReviewerKeyService
from .api import (
    apply_root_policy_resign_action,
    apply_settings_action,
    auto_configure_local_reviewers,
    preview_root_policy_resign_action,
    preview_settings_action,
    ERROR_SCHEMA,
    AppRegistrationError,
    CiBindingActionError,
    ConfigRepairError,
    PreviewPlan,
    PreviewTokenError,
    ProtectionRefreshError,
    ReviewerVerifyError,
    UiContext,
    api_routes,
    app_registration_preview_document,
    apply_app_registration_plan,
    apply_scaffold,
    build_admission,
    build_admissions,
    build_adoption,
    build_app_registration_plan,
    build_ci_binding,
    build_ci_guidance,
    build_config,
    build_context,
    build_doctor,
    build_evidence,
    build_overview,
    build_preview_plan,
    build_protection,
    build_r3,
    build_repo_home,
    build_setup,
    build_status,
    _setup_is_consumer,
    build_trust,
    build_workspace_summary,
    ci_binding_preview_plan,
    confirm_ci_binding_action,
    preview_ci_binding_action,
    preview_repair_config_action,
    resolve_ci_binding_action,
    SetupActionError,
    issue_preview_token,
    preview_reviewer_action,
    preview_setup_action,
    refresh_protection_action,
    reviewer_preview_plan,
    run_reviewer_self_test,
    setup_preview_plan,
    start_canary_run_action,
    verify_preview_token,
    write_repair_config_action,
    write_reviewer_action,
    write_setup_action,
)
from .workspace import RepoEntry, Workspace, WorkspaceError

ASSETS = Path(__file__).with_name("assets")
STATIC_ASSETS: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/assets/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/assets/styles.css": ("styles.css", "text/css; charset=utf-8"),
}
REPO_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)(?:/(status|home|overview|setup|evidence|protection|readiness|trust|admissions|config|r3|adoption|detection|ci-guidance|ci-binding|repair-plan))?$"
)
ACTION_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/actions/(scaffold|setup|apps|ci-binding|reviewers|reviewer-keygen|provider-credentials|repair-config)$"
)
REVIEWER_KEYGEN_NESTED_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/actions/reviewers/keygen$"
)
PROVIDER_CREDENTIALS_NESTED_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/actions/providers/credentials$"
)
PROTECTION_REFRESH_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/actions/protection/refresh$"
)
CANARY_RUN_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/actions/canary/run$"
)
REVIEWER_VERIFY_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/actions/reviewers/verify$"
)
REVIEWER_AUTO_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/actions/reviewers/auto$"
)
SETTINGS_APPLY_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/actions/settings/apply$"
)
ROOT_POLICY_RESIGN_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/actions/root-policy/resign$"
)
IDENTITY_BEGIN_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/identity/begin$"
)
IDENTITY_RECOVER_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/actions/identity/recover$"
)
IDENTITY_RECONCILE_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/identity/reconcile$"
)
IDENTITY_ENVIRONMENT_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/identity/environment$"
)
IDENTITY_ENVIRONMENT_SYNC_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/identity/environment/sync$"
)
IDENTITY_CALLBACK_PATH = "/identity/callback"
ADMISSION_ROUTE = re.compile(
    r"^/api/v1/repos/([A-Za-z0-9_.-]+)/admissions/([A-Za-z0-9_.-]+)$"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; connect-src 'self'; base-uri 'none'; "
        "form-action 'self' https://github.com; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}


class UiServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 16

    def __init__(
        self,
        address: tuple[str, int],
        root: Path,
        repo: str | None,
        token: str,
        *,
        workspace_path: Path | str | None = None,
        register: bool = True,
        identity_state_dir: Path | str | None = None,
        identity_secret_store: Any = None,
        identity_transport: Any = None,
        identity_inspector: Any = None,
        identity_clock: Any = None,
        reviewer_keygen: Any = None,
        reviewer_secret_store: Any = None,
        reviewer_state_dir: Path | str | None = None,
        ci_state_dir: Path | str | None = None,
        ci_transport: Any = None,
        ci_token_provider: Any = None,
        ci_observer: Any = None,
        environment_admin_transport: Any = None,
        environment_signing_secret_references: Any = None,
        environment_provider_secret_references: Any = None,
    ) -> None:
        super().__init__(address, UiHandler)
        self.root = root
        self.repo = repo
        self.token = token
        # Preview confirmation tokens are stateless HMACs keyed by this
        # per-process secret; nothing is persisted to the workspace registry.
        self.preview_secret = secrets.token_bytes(32)
        self.workspace = Workspace(workspace_path)
        if register:
            try:
                self.workspace.add(root, repo)
            except WorkspaceError:
                # The legacy single-repo view still works even if the registry
                # cannot be persisted (for example a read-only home directory).
                pass
        state_dir = (
            Path(identity_state_dir).expanduser()
            if identity_state_dir is not None
            else default_identity_state_dir(workspace_path)
        )
        port = self.server_address[1]
        reviewer_state = (
            Path(reviewer_state_dir).expanduser()
            if reviewer_state_dir is not None
            else state_dir
        )
        if reviewer_secret_store is not None:
            reviewer_store = reviewer_secret_store
        elif reviewer_state_dir is not None:
            reviewer_store = LocalSecretStore(reviewer_state / "secrets")
        else:
            reviewer_store = None
        self.identity = LocalIdentityService(
            self.workspace,
            state_dir=state_dir,
            callback_uri=f"http://127.0.0.1:{port}{IDENTITY_CALLBACK_PATH}",
            secret_store=identity_secret_store,
            transport=identity_transport,
            inspector=identity_inspector,
            clock=identity_clock,
            environment_admin_transport=environment_admin_transport,
            environment_signing_secret_references=environment_signing_secret_references,
            environment_provider_secret_references=environment_provider_secret_references,
            reviewer_secret_store=reviewer_store,
        )
        if reviewer_store is None:
            reviewer_store = self.identity.secrets
        self.reviewer_keys = ReviewerKeyService(
            state_dir=reviewer_state,
            secret_store=reviewer_store,
            keygen=reviewer_keygen,
        )
        self.ci_state_dir = (
            Path(ci_state_dir).expanduser()
            if ci_state_dir is not None
            else default_ci_binding_state_dir(workspace_path)
        )
        self.ci_transport = ci_transport
        self.ci_token_provider = ci_token_provider
        self.ci_observer = ci_observer
        self.ci_pending_bindings: dict[str, dict[str, Any]] = {}
        self.ci_pending_lock = threading.Lock()
        self._context_lock = threading.Lock()
        self._context: UiContext = self._legacy_context()

    def identity_records(self, entry: RepoEntry) -> dict[str, Any]:
        return self.identity.records_for(entry)

    def environment_sync_status(self, entry: RepoEntry) -> dict[str, Any]:
        return self.identity.environment_sync_status(entry)

    def _legacy_context(self) -> UiContext:
        entry = self.workspace.active()
        if entry is not None:
            return build_context(Path(entry.path), entry.full_name)
        return build_context(self.root, self.repo)

    @property
    def context(self) -> UiContext:
        return self._context

    def refresh_context(self) -> UiContext:
        """Re-read the active repo and its config for every legacy request."""

        with self._context_lock:
            self._context = self._legacy_context()
            return self._context

    def context_for(self, repo_id: str) -> tuple[UiContext, RepoEntry]:
        entry = self.workspace.get(repo_id)
        if entry is None:
            raise KeyError(repo_id)
        return build_context(Path(entry.path), entry.full_name), entry

    def workspace_summary(self) -> dict[str, Any]:
        return build_workspace_summary(self.workspace)


class UiHandler(BaseHTTPRequestHandler):
    server_version = "change-harness-ui"
    sys_version = ""
    timeout = 10

    @property
    def ui_server(self) -> UiServer:
        return cast(UiServer, self.server)

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        if not self._host_allowed():
            return
        parsed = urlsplit(self.path)
        path = parsed.path
        if path == IDENTITY_CALLBACK_PATH:
            self._get_identity_callback(parsed.query)
            return
        if path == "/favicon.ico":
            self._send_bytes(HTTPStatus.NO_CONTENT, "image/x-icon", b"")
            return
        if path in STATIC_ASSETS:
            self._send_asset(path)
            return
        if path.startswith("/api/"):
            if not self._authorized():
                return
            try:
                document, status = self._api_document(path, parsed.query)
            except Exception as exc:  # noqa: BLE001 - never leak a traceback to the browser
                sys.stderr.write(f"ch ui: route failed: {exc.__class__.__name__}\n")
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    self._error(
                        "ui.route.failed",
                        "the local builder failed; run the CLI for the full diagnostic",
                    ),
                )
                return
            self._send_json(status, document)
            return
        self._send_json(
            HTTPStatus.NOT_FOUND,
            {
                "schema": "change-harness/ui-error/v0.1",
                "error": {"code": "ui.route.not_found", "message": path},
            },
        )

    def _get_identity_callback(self, query: str) -> None:
        try:
            outcome = self.ui_server.identity.handle_callback(query)
        except IdentityProvisioningError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - never leak callback details
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.identity.callback_failed",
                    "identity callback could not be completed",
                ),
            )
            return
        repo_id = str(outcome.get("repo_id") or "")
        self._send_redirect(
            f"/#token={self.ui_server.token}"
            f"&next=/r/{repo_id}/setup?step=identity"
        )

    def _send_redirect(self, location: str) -> None:
        self._send_bytes(
            HTTPStatus.FOUND,
            "text/plain; charset=utf-8",
            b"",
            extra_headers={"Location": location},
        )

    def _api_document(
        self, path: str, query: str = ""
    ) -> tuple[dict[str, Any], HTTPStatus]:
        if path in {"/api/v1/workspace", "/api/v1/repos"}:
            return self.ui_server.workspace_summary(), HTTPStatus.OK
        exact = api_routes().get(path)
        if exact is not None:
            document = exact(self.ui_server.refresh_context())
            return document, self._status_for(document)
        admission = ADMISSION_ROUTE.fullmatch(path)
        if admission is not None:
            repo_id, seq = admission.groups()
            try:
                context, _entry = self.ui_server.context_for(repo_id)
            except KeyError:
                return self._error("ui.repo.not_found", "no such repo in the workspace"), HTTPStatus.NOT_FOUND
            admission_document = build_admission(context, seq)
            if admission_document is None:
                return self._error("ui.admission.not_found", "no such ledger event"), HTTPStatus.NOT_FOUND
            return admission_document, HTTPStatus.OK
        environment = IDENTITY_ENVIRONMENT_ROUTE.fullmatch(path)
        if environment is not None:
            repo_id = environment.group(1)
            try:
                entry = self.ui_server.workspace.get(repo_id)
            except WorkspaceError:
                entry = None
            if entry is None:
                return self._error("ui.repo.not_found", "no such repo in the workspace"), HTTPStatus.NOT_FOUND
            return self.ui_server.environment_sync_status(entry), HTTPStatus.OK
        match = REPO_ROUTE.fullmatch(path)
        if match is None:
            return self._error("ui.route.not_found", path), HTTPStatus.NOT_FOUND
        repo_id, section = match.groups()
        try:
            context, entry = self.ui_server.context_for(repo_id)
        except KeyError:
            return self._error("ui.repo.not_found", "no such repo in the workspace"), HTTPStatus.NOT_FOUND
        section = section or "status"
        if section == "status":
            document = build_status(context)
        elif section == "home":
            document = build_repo_home(entry)
        elif section == "overview":
            document = build_overview(
                entry,
                setup=build_setup(
                    entry,
                    identity_records=self.ui_server.identity_records(entry),
                    environment_sync=self.ui_server.environment_sync_status(entry),
                ),
            )
        elif section == "setup":
            document = build_setup(
                entry,
                identity_records=self.ui_server.identity_records(entry),
                environment_sync=self.ui_server.environment_sync_status(entry),
            )
        elif section == "evidence":
            document = build_evidence(entry)
        elif section == "protection":
            document = build_protection(entry)
        elif section == "readiness":
            document = build_doctor(context)
        elif section == "trust":
            document = build_trust(context)
        elif section == "admissions":
            document = build_admissions(context)
        elif section == "config":
            document = build_config(context)
        elif section == "r3":
            document = build_r3(entry)
        elif section == "adoption":
            document = build_adoption(entry)
        elif section == "detection":
            document = build_detection(context, entry)
        elif section == "ci-guidance":
            document = build_ci_guidance(entry)
        elif section == "ci-binding":
            head_sha: str | None = None
            if query:
                pairs = parse_qsl(query, keep_blank_values=True)
                for key, value in pairs:
                    if key != "head_sha" or head_sha is not None:
                        return (
                            self._error(
                                "ui.ci_binding.invalid_query",
                                "only a single head_sha query parameter is accepted",
                            ),
                            HTTPStatus.BAD_REQUEST,
                        )
                    head_sha = value
            document = build_ci_binding(
                entry,
                state_dir=self.ui_server.ci_state_dir,
                transport=self.ui_server.ci_transport,
                token_provider=self.ui_server.ci_token_provider,
                head_sha=head_sha,
                observer=self.ui_server.ci_observer,
                context=context,
            )
        elif section == "repair-plan":
            if query:
                return (
                    self._error(
                        "ui.repair.invalid_query",
                        "repair-plan accepts no query parameters",
                    ),
                    HTTPStatus.BAD_REQUEST,
                )
            try:
                document, plan = preview_repair_config_action(entry, context)
            except (ConfigRepairError, PreviewTokenError) as exc:
                return self._error(exc.code, exc.message), HTTPStatus.BAD_REQUEST
            except Exception:  # noqa: BLE001 - report a safe action failure
                return (
                    self._error("ui.repair.failed", "config repair preview failed"),
                    HTTPStatus.BAD_REQUEST,
                )
            if document.get("confirmable") and plan is not None:
                token, expires_at = issue_preview_token(
                    self.ui_server.preview_secret,
                    entry.repo_id,
                    plan,
                )
                document["preview_token"] = token
                document["preview_expires_at"] = expires_at
            return document, HTTPStatus.OK
        else:
            return self._error("ui.route.not_found", path), HTTPStatus.NOT_FOUND
        return document, self._status_for(document)

    @staticmethod
    def _status_for(document: dict[str, Any]) -> HTTPStatus:
        return (
            HTTPStatus.INTERNAL_SERVER_ERROR
            if isinstance(document, dict) and document.get("schema") == ERROR_SCHEMA
            else HTTPStatus.OK
        )

    @staticmethod
    def _error(code: str, message: str) -> dict[str, Any]:
        return {
            "schema": "change-harness/ui-error/v0.1",
            "error": {"code": code, "message": message},
        }

    def do_HEAD(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        if not self._host_allowed():
            return
        if not self._authorized():
            return
        self._send_json(
            HTTPStatus.METHOD_NOT_ALLOWED,
            {
                "schema": "change-harness/ui-error/v0.1",
                "error": {
                    "code": "ui.method.not_allowed",
                    "message": "This console is read-only; use GET.",
                },
            },
            extra_headers={"Allow": "GET"},
            body=False,
        )

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        if not self._host_allowed():
            return
        if not self._authorized():
            return
        path = urlsplit(self.path).path
        if path == "/api/v1/workspace/repos":
            self._post_add_repo()
            return
        if path == "/api/v1/workspace/active":
            self._post_active_repo()
            return
        if path == "/api/v1/workspace/prune":
            self._post_prune()
            return
        if path == "/api/v1/workspace/forget":
            self._post_forget()
            return
        identity_begin = IDENTITY_BEGIN_ROUTE.fullmatch(path)
        if identity_begin is not None:
            self._post_identity_begin(identity_begin.group(1))
            return
        identity_reconcile = IDENTITY_RECONCILE_ROUTE.fullmatch(path)
        if identity_reconcile is not None:
            self._post_identity_reconcile(identity_reconcile.group(1))
            return
        environment_sync = IDENTITY_ENVIRONMENT_SYNC_ROUTE.fullmatch(path)
        if environment_sync is not None:
            self._post_environment_sync(environment_sync.group(1))
            return
        nested_keygen = REVIEWER_KEYGEN_NESTED_ROUTE.fullmatch(path)
        if nested_keygen is not None:
            self._post_reviewer_keygen(nested_keygen.group(1))
            return
        nested_credentials = PROVIDER_CREDENTIALS_NESTED_ROUTE.fullmatch(path)
        if nested_credentials is not None:
            self._post_provider_credentials(nested_credentials.group(1))
            return
        identity_recover = IDENTITY_RECOVER_ROUTE.fullmatch(path)
        if identity_recover is not None:
            self._post_identity_recover(identity_recover.group(1))
            return
        protection_refresh = PROTECTION_REFRESH_ROUTE.fullmatch(path)
        if protection_refresh is not None:
            self._post_protection_refresh(protection_refresh.group(1))
            return
        canary_run = CANARY_RUN_ROUTE.fullmatch(path)
        if canary_run is not None:
            self._post_canary_run(canary_run.group(1))
            return
        root_resign = ROOT_POLICY_RESIGN_ROUTE.fullmatch(path)
        if root_resign is not None:
            self._post_root_policy_resign(root_resign.group(1))
            return
        settings_apply = SETTINGS_APPLY_ROUTE.fullmatch(path)
        if settings_apply is not None:
            self._post_settings_apply(settings_apply.group(1))
            return
        reviewer_auto = REVIEWER_AUTO_ROUTE.fullmatch(path)
        if reviewer_auto is not None:
            self._post_reviewer_auto(reviewer_auto.group(1))
            return
        reviewer_verify = REVIEWER_VERIFY_ROUTE.fullmatch(path)
        if reviewer_verify is not None:
            self._post_reviewer_verify(reviewer_verify.group(1))
            return
        action = ACTION_ROUTE.fullmatch(path)
        if action is not None:
            if action.group(2) == "setup":
                self._post_setup(action.group(1))
            elif action.group(2) == "apps":
                self._post_apps(action.group(1))
            elif action.group(2) == "ci-binding":
                self._post_ci_binding(action.group(1))
            elif action.group(2) == "reviewers":
                self._post_reviewers(action.group(1))
            elif action.group(2) == "reviewer-keygen":
                self._post_reviewer_keygen(action.group(1))
            elif action.group(2) == "provider-credentials":
                self._post_provider_credentials(action.group(1))
            elif action.group(2) == "repair-config":
                self._post_repair_config(action.group(1))
            else:
                self._post_scaffold(action.group(1))
            return
        self._read_only()

    def _post_identity_recover(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.identity.invalid_body",
                    "identity recovery body must be a JSON object",
                ),
            )
            return
        unknown = set(body) - {"commit"}
        if unknown:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.identity.invalid",
                    "unsupported identity recovery fields: " + ", ".join(sorted(unknown)),
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        commit = body.get("commit", "HEAD")
        try:
            document = self.ui_server.identity.recover_committed_apps(
                entry, commit=commit if isinstance(commit, str) else "HEAD"
            )
        except IdentityProvisioningError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - report a safe action failure
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.identity.recover_failed",
                    "could not recover committed App registrations",
                ),
            )
            return
        self._send_json(HTTPStatus.OK, document)

    def _post_canary_run(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict) or body:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.canary.invalid",
                    "canary run accepts only an empty JSON object",
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        context = build_context(Path(entry.path), entry.full_name)
        try:
            document = start_canary_run_action(context)
        except SetupActionError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - never echo token material
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.canary.start_failed", "无法启动 canary 验证。"),
            )
            return
        self._send_json(HTTPStatus.OK, document)

    def _post_protection_refresh(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.protection.invalid_body",
                    "protection refresh body must be a JSON object",
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        try:
            document = refresh_protection_action(entry)
        except ProtectionRefreshError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - report a safe action failure
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.protection.refresh_failed",
                    "protection refresh failed",
                ),
            )
            return
        self._send_json(HTTPStatus.OK, document)

    def _post_root_policy_resign(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict) or not isinstance(body.get("preview"), bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.root_policy.invalid_preview",
                    "root policy request must include a JSON boolean preview",
                ),
            )
            return
        unknown = set(body) - {"preview", "preview_token"}
        if unknown:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.root_policy.invalid",
                    "unsupported root policy fields: " + ", ".join(sorted(unknown)),
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        context = build_context(Path(entry.path), entry.full_name)
        try:
            document, preview = preview_root_policy_resign_action(entry, context)
        except SetupActionError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - never expose key/passphrase or paths
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.root_policy.failed",
                    "无法准备 root policy 签名交接。",
                ),
            )
            return
        if body["preview"]:
            token, expires_at = issue_preview_token(
                self.ui_server.preview_secret, entry.repo_id, preview
            )
            document["preview_token"] = token
            document["preview_expires_at"] = expires_at
            self._send_json(HTTPStatus.OK, document)
            return
        supplied = body.get("preview_token")
        if not isinstance(supplied, str) or not supplied:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.root_policy.preview_required",
                    "root policy 签名前需要先预览并获得 preview_token。",
                ),
            )
            return
        try:
            verify_preview_token(
                self.ui_server.preview_secret,
                supplied,
                entry.repo_id,
                preview,
            )
        except PreviewTokenError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.action.preview_invalid", str(exc)),
            )
            return
        try:
            applied = apply_root_policy_resign_action(entry, context)
        except SetupActionError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - never expose key/passphrase or paths
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.root_policy.failed",
                    "root policy 签名失败；未写回任何文件。",
                ),
            )
            return
        self._send_json(HTTPStatus.OK, applied)

    def _post_settings_apply(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict) or not isinstance(body.get("preview"), bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.settings.invalid_preview",
                    "settings request must include a JSON boolean preview",
                ),
            )
            return
        unknown = set(body) - {"preview", "preview_token"}
        if unknown:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.settings.invalid",
                    "unsupported settings action fields: " + ", ".join(sorted(unknown)),
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        context = build_context(Path(entry.path), entry.full_name)
        try:
            document, plan_preview = preview_settings_action(entry, context)
        except SetupActionError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - never expose token or request details
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.settings.failed",
                    "无法生成 GitHub 设置计划；未修改任何 GitHub 设置。",
                ),
            )
            return
        if body["preview"]:
            token, expires_at = issue_preview_token(
                self.ui_server.preview_secret, entry.repo_id, plan_preview
            )
            document["preview_token"] = token
            document["preview_expires_at"] = expires_at
            self._send_json(HTTPStatus.OK, document)
            return
        supplied = body.get("preview_token")
        if not isinstance(supplied, str) or not supplied:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.settings.preview_required",
                    "应用 GitHub 设置前需要先预览并获得 preview_token。",
                ),
            )
            return
        try:
            verify_preview_token(
                self.ui_server.preview_secret,
                supplied,
                entry.repo_id,
                plan_preview,
            )
        except PreviewTokenError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.action.preview_invalid", str(exc)),
            )
            return
        try:
            applied = apply_settings_action(entry, context)
        except SetupActionError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - never echo GitHub responses or tokens
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.settings.failed",
                    "应用 GitHub 设置失败；请检查本机 GitHub 凭据权限后重试。",
                ),
            )
            return
        self._send_json(HTTPStatus.OK, applied)

    def _post_reviewer_auto(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict) or body:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.reviewer.invalid",
                    "auto reviewer setup accepts only an empty JSON object",
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        context = build_context(Path(entry.path), entry.full_name)
        try:
            document = auto_configure_local_reviewers(
                entry, context, self.ui_server.reviewer_keys
            )
        except SetupActionError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except ReviewerKeyError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - never echo key material or paths
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.reviewer.auto_failed",
                    "自动生成 reviewer 配置失败，未返回或写入任何私钥。",
                ),
            )
            return
        self._send_json(HTTPStatus.OK, document)

    def _post_reviewer_verify(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict) or set(body) != {"seat"}:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.reviewer.invalid_body",
                    "reviewer verify body must be {seat}",
                ),
            )
            return
        seat = body.get("seat")
        if (
            not isinstance(seat, str)
            or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", seat)
        ):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.reviewer.invalid_seat",
                    "seat must be a reviewer seat identifier",
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        try:
            document = run_reviewer_self_test(
                entry,
                seat=seat,
                secret_store=self.ui_server.reviewer_keys.secret_store,
                reviewer_keys=self.ui_server.reviewer_keys,
                identity_secret_store=self.ui_server.identity.secrets,
            )
        except ReviewerVerifyError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - safe browser boundary
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.reviewer.verify_failed",
                    "reviewer verification failed",
                ),
            )
            return
        self._send_json(HTTPStatus.OK, document)

    def _post_prune(self) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        removed = self.ui_server.workspace.prune_missing()
        self._send_json(
            HTTPStatus.OK,
            {
                "schema": "change-harness/workspace-prune/v0.1",
                "removed": removed,
                "workspace": self.ui_server.workspace.summary(),
            },
        )

    def _post_forget(self) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        repo_id = body.get("repo_id")
        if not isinstance(repo_id, str) or not repo_id:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.workspace.repo_required", "repo_id is required"),
            )
            return
        removed = self.ui_server.workspace.remove(repo_id)
        if not removed:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.workspace.repo_not_found", "no such repo in the workspace"),
            )
            return
        self._send_json(
            HTTPStatus.OK,
            {
                "schema": "change-harness/workspace-forget/v0.1",
                "repo_id": repo_id,
                "workspace": self.ui_server.workspace.summary(),
            },
        )

    def _post_add_repo(self) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        source_value = body.get("source")
        if source_value is None:
            source_value = body.get("path")
        full_name = body.get("full_name")
        try:
            source = parse_repo_source(source_value)
        except RepoSourceError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        try:
            checkout = materialize_repo_source(source)
        except RepoSourceError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        try:
            entry = self.ui_server.workspace.add(
                checkout,
                source.full_name
                or (
                    full_name
                    if isinstance(full_name, str) and full_name.strip()
                    else None
                ),
            )
        except WorkspaceError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.workspace.add_failed", str(exc)),
            )
            return
        except (OSError, ValueError):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.workspace.add_failed", "invalid repository path"),
            )
            return
        self._send_json(
            HTTPStatus.CREATED,
            {
                "schema": "change-harness/workspace-repo/v0.1",
                "source": {
                    "kind": source.kind,
                    "full_name": source.full_name,
                    "host": source.host,
                },
                "repo": entry.to_document(redact_path=True),
                "workspace": self.ui_server.workspace.summary(),
            },
        )

    def _post_active_repo(self) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        repo_id = body.get("repo_id")
        if not isinstance(repo_id, str) or not repo_id:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.workspace.repo_required", "repo_id is required"),
            )
            return
        try:
            entry = self.ui_server.workspace.set_active(repo_id)
        except WorkspaceError as exc:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.workspace.repo_not_found", str(exc)),
            )
            return
        self._send_json(
            HTTPStatus.OK,
            {
                "schema": "change-harness/workspace-active/v0.1",
                "repo": entry.to_document(redact_path=True),
            },
        )

    def _post_scaffold(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict) or not isinstance(body.get("preview"), bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.action.invalid_preview",
                    "scaffold preview must be a JSON boolean",
                ),
            )
            return
        preview = body["preview"]
        branch = body.get("branch")
        if isinstance(branch, str) and not branch.strip():
            branch = None
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        if preview:
            try:
                plan = build_preview_plan(entry, branch=branch)
                document = apply_scaffold(entry, preview=True)
            except PreviewTokenError as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(exc.code, exc.message),
                )
                return
            except Exception as exc:  # noqa: BLE001 - report a safe action failure
                self._scaffold_failed(exc)
                return
            document["protected_branch"] = plan.branch
            document["would_write"] = list(plan.would_write)
            token, expires_at = issue_preview_token(
                self.ui_server.preview_secret,
                entry.repo_id,
                plan,
            )
            document["preview_token"] = token
            document["preview_expires_at"] = expires_at
            self._send_json(HTTPStatus.OK, document)
            return
        supplied = body.get("preview_token")
        if not isinstance(supplied, str) or not supplied:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.action.preview_required",
                    "confirming a write requires a preview token; run preview first",
                ),
            )
            return
        # Rebuild the rendered plan on write so the token only authorizes the
        # exact bytes the operator saw; the verified plan is then written.
        try:
            plan = build_preview_plan(entry, branch=branch)
        except PreviewTokenError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception as exc:  # noqa: BLE001 - report a safe action failure
            self._scaffold_failed(exc)
            return
        try:
            verify_preview_token(
                self.ui_server.preview_secret,
                supplied,
                entry.repo_id,
                plan,
            )
        except PreviewTokenError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        try:
            document = apply_scaffold(entry, preview=False, plan=plan)
        except PreviewTokenError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception as exc:  # noqa: BLE001 - report a safe action failure
            self._scaffold_failed(exc)
            return
        document["protected_branch"] = plan.branch
        self._send_json(HTTPStatus.OK, document)

    def _reject_non_consumer(self, repo_id: str) -> bool:
        try:
            context, _ = self.ui_server.context_for(repo_id)
        except Exception:
            return False
        if _setup_is_consumer(context):
            return False
        self._send_json(
            HTTPStatus.CONFLICT,
            self._error(
                "ui.setup.unavailable",
                "setup is available only for consumer repositories; this deployment instance is read-only",
            ),
        )
        return True

    def _post_identity_reconcile(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        if self._reject_non_consumer(repo_id):
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.identity.invalid", "identity request must be an object"),
            )
            return
        for key in body:
            lowered = str(key).lower()
            if any(
                marker in lowered
                for marker in ("private", "secret", "password", "credential", "token")
            ):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(
                        "ui.identity.secret_material",
                        "identity requests never accept secret material",
                    ),
                )
                return
        if set(body) - {"role"}:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.identity.invalid", "unsupported identity request fields"),
            )
            return
        role = body.get("role")
        if not isinstance(role, str) or role not in {"adjudicator", "merger"}:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.identity.invalid_role", "role must be adjudicator or merger"
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        try:
            document = self.ui_server.identity.reconcile_installation(entry, role)
        except IdentityProvisioningError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - safe operator-facing failure
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.identity.reconcile_failed",
                    "could not check the GitHub installation state",
                ),
            )
            return
        self._send_json(HTTPStatus.OK, document)

    def _post_identity_begin(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        if self._reject_non_consumer(repo_id):
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.identity.invalid", "identity request must be an object"),
            )
            return
        for key in body:
            lowered = str(key).lower()
            if any(
                marker in lowered
                for marker in (
                    "private",
                    "secret",
                    "password",
                    "credential",
                    "token",
                )
            ):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(
                        "ui.identity.secret_material",
                        "identity requests never accept secret material",
                    ),
                )
                return
        unknown = set(body) - {"role", "owner", "owner_kind"}
        if unknown:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.identity.invalid",
                    "unsupported identity request fields: " + ", ".join(sorted(unknown)),
                ),
            )
            return
        role = body.get("role")
        if not isinstance(role, str) or role not in {"adjudicator", "merger"}:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.identity.invalid_role", "role must be adjudicator or merger"
                ),
            )
            return
        owner = body.get("owner")
        if owner is not None and (not isinstance(owner, str) or not owner.strip()):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.identity.invalid", "owner must be a non-empty string"),
            )
            return
        owner_kind = body.get("owner_kind", "user")
        if owner_kind not in {"user", "organization"}:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.identity.invalid",
                    "owner_kind must be user or organization",
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        try:
            document = self.ui_server.identity.begin(
                entry,
                role,
                owner=owner.strip() if isinstance(owner, str) else None,
                owner_kind=str(owner_kind),
            )
        except IdentityProvisioningError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - report a safe action failure
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.identity.failed", "identity provisioning could not start"
                ),
            )
            return
        self._send_json(HTTPStatus.OK, document)

    def _environment_error_response(self, exc: EnvironmentSyncError) -> None:
        code = exc.code
        if not code.startswith("ui."):
            code = "ui." + code if code.startswith("environment.") else f"ui.environment.{code}"
        self._send_json(
            HTTPStatus.BAD_REQUEST,
            self._error(code, exc.message),
        )

    def _post_environment_sync(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        if self._reject_non_consumer(repo_id):
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.environment.invalid",
                    "environment sync request must be a JSON object",
                ),
            )
            return
        for key in body:
            lowered = str(key).lower()
            if lowered == "preview_token":
                continue
            if any(
                marker in lowered
                for marker in (
                    "private",
                    "secret",
                    "password",
                    "credential",
                    "token",
                )
            ):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(
                        "ui.environment.secret_material",
                        "environment sync requests never accept secret material",
                    ),
                )
                return
        unknown = set(body) - {"preview", "preview_token", "branch"}
        if unknown:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.environment.invalid",
                    "unsupported environment sync request fields: "
                    + ", ".join(sorted(unknown)),
                ),
            )
            return
        if not isinstance(body.get("preview"), bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.environment.invalid_preview",
                    "environment sync preview must be a JSON boolean",
                ),
            )
            return
        branch = body.get("branch")
        if branch is not None and (
            not isinstance(branch, str) or not branch.strip()
        ):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.environment.branch_mismatch",
                    "branch must be a non-empty string",
                ),
            )
            return
        branch = branch.strip() if isinstance(branch, str) else None
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        if body["preview"]:
            try:
                document = self.ui_server.identity.environment_sync_preview(
                    entry, branch=branch
                )
            except EnvironmentSyncError as exc:
                self._environment_error_response(exc)
                return
            except Exception:  # noqa: BLE001 - report a safe action failure
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(
                        "ui.environment.failed",
                        "environment sync preview failed",
                    ),
                )
                return
            token, expires_at = issue_preview_token(
                self.ui_server.preview_secret,
                entry.repo_id,
                PreviewPlan(
                    writes=(),
                    digest=str(document.get("plan_digest") or ""),
                ),
            )
            document["preview_token"] = token
            document["preview_expires_at"] = expires_at
            self._send_json(HTTPStatus.OK, document)
            return
        supplied = body.get("preview_token")
        if not isinstance(supplied, str) or not supplied:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.environment.preview_required",
                    "confirming environment sync requires a preview token; run preview first",
                ),
            )
            return
        try:
            fresh = self.ui_server.identity.environment_sync_preview(
                entry, branch=branch
            )
        except EnvironmentSyncError as exc:
            self._environment_error_response(exc)
            return
        except Exception:  # noqa: BLE001 - report a safe action failure
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.environment.failed",
                    "environment sync preview failed",
                ),
            )
            return
        digest = str(fresh.get("plan_digest") or "")
        try:
            verify_preview_token(
                self.ui_server.preview_secret,
                supplied,
                entry.repo_id,
                PreviewPlan(writes=(), digest=digest),
            )
        except PreviewTokenError as exc:
            code = exc.code
            if code == "ui.action.preview_required":
                code = "ui.environment.preview_required"
            elif code == "ui.action.preview_invalid":
                code = "ui.environment.preview_invalid"
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(code, exc.message),
            )
            return
        try:
            document = self.ui_server.identity.environment_sync_confirm(
                entry, branch=branch, expected_digest=digest
            )
        except EnvironmentSyncError as exc:
            self._environment_error_response(exc)
            return
        except Exception:  # noqa: BLE001 - report a safe action failure
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.environment.failed",
                    "environment sync failed",
                ),
            )
            return
        self._send_json(HTTPStatus.OK, document)

    def _post_apps(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict) or not isinstance(body.get("preview"), bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.apps.invalid_preview",
                    "apps preview must be a JSON boolean",
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        context = build_context(Path(entry.path), entry.full_name)
        try:
            plan, request = build_app_registration_plan(context, body)
        except AppRegistrationError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except PreviewTokenError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - report a safe action failure
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.apps.failed", "App registration preparation failed"),
            )
            return
        if body["preview"]:
            document = app_registration_preview_document(
                entry, context, plan, request
            )
            token, expires_at = issue_preview_token(
                self.ui_server.preview_secret,
                entry.repo_id,
                plan,
            )
            document["preview_token"] = token
            document["preview_expires_at"] = expires_at
            self._send_json(HTTPStatus.OK, document)
            return
        supplied = body.get("preview_token")
        if not isinstance(supplied, str) or not supplied:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.action.preview_required",
                    "confirming an App registration write requires a preview token; run preview first",
                ),
            )
            return
        try:
            verify_preview_token(
                self.ui_server.preview_secret,
                supplied,
                entry.repo_id,
                plan,
            )
        except PreviewTokenError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        try:
            document = apply_app_registration_plan(entry, context, plan, request)
        except PreviewTokenError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - report a safe action failure
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.apps.failed", "App registration write failed"),
            )
            return
        self._send_json(HTTPStatus.OK, document)

    def _post_ci_binding(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        if self._reject_non_consumer(repo_id):
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict) or not isinstance(body.get("preview"), bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.ci_binding.invalid_preview",
                    "CI binding preview must be a JSON boolean",
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        if body["preview"]:
            try:
                document = preview_ci_binding_action(
                    entry,
                    body,
                    state_dir=self.ui_server.ci_state_dir,
                )
                plan = ci_binding_preview_plan(document["binding"])
            except CiBindingActionError as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(exc.code, exc.message),
                )
                return
            except Exception:  # noqa: BLE001 - report a safe action failure
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(
                        "ui.ci_binding.failed",
                        "CI binding preview preparation failed",
                    ),
                )
                return
            token, expires_at = issue_preview_token(
                self.ui_server.preview_secret,
                entry.repo_id,
                plan,
            )
            document["preview_token"] = token
            document["preview_expires_at"] = expires_at
            with self.ui_server.ci_pending_lock:
                if len(self.ui_server.ci_pending_bindings) >= 64:
                    self.ui_server.ci_pending_bindings.clear()
                self.ui_server.ci_pending_bindings[token] = dict(
                    document["binding"]
                )
            self._send_json(HTTPStatus.OK, document)
            return
        supplied = body.get("preview_token")
        if not isinstance(supplied, str) or not supplied:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.action.preview_required",
                    "confirming a CI binding requires a preview token; run preview first",
                ),
            )
            return
        has_target = any(
            key in body
            for key in (
                "binding",
                "workflow",
                "job",
                "expected_check_names",
                "check_names",
            )
        )
        binding: dict[str, Any] | None = None
        if not has_target:
            with self.ui_server.ci_pending_lock:
                pending = self.ui_server.ci_pending_bindings.get(supplied)
            if pending is not None:
                binding = dict(pending)
        try:
            if binding is None:
                binding = resolve_ci_binding_action(entry, body)
            plan = ci_binding_preview_plan(binding)
        except CiBindingActionError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        try:
            verify_preview_token(
                self.ui_server.preview_secret,
                supplied,
                entry.repo_id,
                plan,
            )
        except PreviewTokenError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        with self.ui_server.ci_pending_lock:
            self.ui_server.ci_pending_bindings.pop(supplied, None)
        try:
            document = confirm_ci_binding_action(
                entry,
                binding,
                state_dir=self.ui_server.ci_state_dir,
            )
        except CiBindingActionError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - report a safe action failure
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.ci_binding.failed",
                    "CI binding write failed",
                ),
            )
            return
        self._send_json(HTTPStatus.OK, document)

    def _post_setup(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict) or not isinstance(body.get("preview"), bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.setup.invalid_preview",
                    "setup preview must be a JSON boolean",
                ),
            )
            return
        preview = bool(body["preview"])
        force = body.get("force", False)
        if not isinstance(force, bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.setup.invalid_force", "force must be a JSON boolean"),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        context = build_context(Path(entry.path), entry.full_name)
        try:
            document, normalized_plan = preview_setup_action(
                entry, context, body.get("plan"), force=force
            )
        except SetupActionError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        if preview:
            token, expires_at = issue_preview_token(
                self.ui_server.preview_secret,
                entry.repo_id,
                setup_preview_plan(normalized_plan, force=force),
            )
            document["preview_token"] = token
            document["preview_expires_at"] = expires_at
            self._send_json(HTTPStatus.OK, document)
            return
        supplied = body.get("preview_token")
        if not isinstance(supplied, str) or not supplied:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.action.preview_required",
                    "confirming a setup write requires a preview token; run preview first",
                ),
            )
            return
        try:
            verify_preview_token(
                self.ui_server.preview_secret,
                supplied,
                entry.repo_id,
                setup_preview_plan(normalized_plan, force=force),
            )
        except PreviewTokenError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        try:
            document = write_setup_action(
                entry, context, body.get("plan"), force=force
            )
        except SetupActionError as exc:
            if exc.partial_write:
                error_body = self._error(exc.code, exc.message)
                error_body["partial_write"] = True
                error_body["written"] = list(exc.written)
                error_body["writes_repository"] = True
                self._send_json(HTTPStatus.CONFLICT, error_body)
            else:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(exc.code, exc.message),
                )
            return
        self._send_json(HTTPStatus.OK, document)

    def _post_reviewers(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        if not isinstance(body, dict) or not isinstance(body.get("preview"), bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.reviewer.invalid_preview",
                    "reviewer preview must be a JSON boolean",
                ),
            )
            return
        preview = bool(body["preview"])
        force = body.get("force", False)
        if not isinstance(force, bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.reviewer.invalid_force", "force must be a JSON boolean"
                ),
            )
            return
        for key in body:
            key_text = str(key)
            if key_text in {"preview", "force", "plan", "public_keys", "preview_token"}:
                continue
            lowered = key_text.lower()
            if any(
                marker in lowered
                for marker in ("private", "secret", "password", "credential")
            ):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(
                        "ui.reviewer.secret_material",
                        "reviewer registration never accepts private or secret material",
                    ),
                )
                return
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.reviewer.invalid",
                    "unsupported reviewer registration request fields",
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        context = build_context(Path(entry.path), entry.full_name)
        try:
            document, normalized_plan, normalized_keys = preview_reviewer_action(
                entry,
                context,
                body.get("plan"),
                body.get("public_keys"),
                force=force,
            )
        except SetupActionError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        if preview:
            token, expires_at = issue_preview_token(
                self.ui_server.preview_secret,
                entry.repo_id,
                reviewer_preview_plan(normalized_plan, normalized_keys, force=force),
            )
            document["preview_token"] = token
            document["preview_expires_at"] = expires_at
            self._send_json(HTTPStatus.OK, document)
            return
        supplied = body.get("preview_token")
        if not isinstance(supplied, str) or not supplied:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.action.preview_required",
                    "confirming a reviewer registration write requires a preview token; run preview first",
                ),
            )
            return
        try:
            verify_preview_token(
                self.ui_server.preview_secret,
                supplied,
                entry.repo_id,
                reviewer_preview_plan(normalized_plan, normalized_keys, force=force),
            )
        except PreviewTokenError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        try:
            document = write_reviewer_action(
                entry,
                context,
                body.get("plan"),
                body.get("public_keys"),
                force=force,
            )
        except SetupActionError as exc:
            if exc.partial_write:
                error_body = self._error(exc.code, exc.message)
                error_body["partial_write"] = True
                error_body["written"] = list(exc.written)
                error_body["writes_repository"] = True
                self._send_json(HTTPStatus.CONFLICT, error_body)
            else:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(exc.code, exc.message),
                )
            return
        self._send_json(HTTPStatus.OK, document)

    def _post_reviewer_keygen(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        for key in body:
            key_text = str(key)
            if key_text in {"seat", "replace"}:
                continue
            lowered = key_text.lower()
            if any(
                marker in lowered
                for marker in ("private", "secret", "password", "credential", "token")
            ):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(
                        "ui.reviewer.secret_material",
                        "本机 reviewer 密钥生成不接受私钥、口令或令牌字段；私钥只由后端生成并写入本机 SecretStore。",
                    ),
                )
                return
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.reviewer.invalid",
                    "不支持的 reviewer 密钥生成请求字段，未生成任何密钥。",
                ),
            )
            return
        seat = body.get("seat")
        if not isinstance(seat, str) or not seat.strip():
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.reviewer.invalid", "缺少评审席名称（seat），未生成任何密钥。"),
            )
            return
        replace = body.get("replace", False)
        if not isinstance(replace, bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.reviewer.invalid_replace",
                    "replace 必须是 JSON 布尔值，未生成任何密钥。",
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        try:
            document = self.ui_server.reviewer_keys.generate(
                repo_id,
                Path(entry.path),
                seat,
                replace=replace,
            )
        except ReviewerKeyError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        self._send_json(HTTPStatus.OK, document)

    def _post_provider_credentials(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        body = self._read_json_body()
        if body is None:
            return
        unknown = set(body) - {"provider", "api_key"}
        if unknown:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.provider_credentials.invalid",
                    "provider credential requests accept only provider and api_key",
                ),
            )
            return
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        try:
            document = self.ui_server.identity.store_provider_api_key(
                body.get("provider"), body.get("api_key")
            )
        except IdentityProvisioningError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - never echo credential details
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.provider_credentials.failed",
                    "provider API key could not be stored locally",
                ),
            )
            return
        self._send_json(HTTPStatus.OK, document)

    def _post_repair_config(self, repo_id: str) -> None:
        if not self._origin_allowed():
            return
        if self._reject_non_consumer(repo_id):
            return
        body = self._read_json_body()
        if body is None:
            return
        for key in body:
            key_text = str(key)
            if key_text == "preview_token":
                continue
            lowered = key_text.lower()
            if any(
                marker in lowered
                for marker in (
                    "private",
                    "secret",
                    "password",
                    "credential",
                    "token",
                )
            ):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(
                        "ui.repair.secret_material",
                        "config repair requests never accept secret material",
                    ),
                )
                return
        unknown = set(body) - {
            "preview",
            "preview_token",
            "profile",
            "profile_path",
            "path",
        }
        if unknown:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.repair.invalid",
                    "unsupported config repair request fields: "
                    + ", ".join(sorted(str(key) for key in unknown)),
                ),
            )
            return
        requested_profile: str | None = None
        for key in ("profile", "profile_path", "path"):
            if key not in body:
                continue
            value = body.get(key)
            if not isinstance(value, str) or not value.strip():
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(
                        "ui.repair.invalid",
                        "config repair profile path must be a non-empty string",
                    ),
                )
                return
            normalized = value.strip().replace("\\", "/")
            while normalized.startswith("./"):
                normalized = normalized[2:]
            if (
                not normalized
                or normalized.startswith("/")
                or re.match(r"^[A-Za-z]:/", normalized)
                or any(part == ".." for part in normalized.split("/"))
            ):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(
                        "ui.action.unsafe_path",
                        "profile path must stay inside the repository",
                    ),
                )
                return
            if requested_profile is not None and normalized != requested_profile:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(
                        "ui.repair.invalid",
                        "conflicting config repair profile paths",
                    ),
                )
                return
            requested_profile = normalized
        if "preview" in body and not isinstance(body.get("preview"), bool):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.repair.invalid_preview",
                    "config repair preview must be a JSON boolean",
                ),
            )
            return
        if "preview" not in body and "preview_token" not in body:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.repair.invalid_preview",
                    "config repair preview must be a JSON boolean",
                ),
            )
            return
        preview = body.get("preview") is True
        try:
            entry = self.ui_server.workspace.get(repo_id)
        except WorkspaceError:
            entry = None
        if entry is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                self._error("ui.repo.not_found", "no such repo in the workspace"),
            )
            return
        context = build_context(Path(entry.path), entry.full_name)
        if preview:
            try:
                document, plan = preview_repair_config_action(entry, context)
            except (ConfigRepairError, PreviewTokenError) as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(exc.code, exc.message),
                )
                return
            except Exception:  # noqa: BLE001 - report a safe action failure
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error("ui.repair.failed", "config repair preview failed"),
                )
                return
            if (
                requested_profile is not None
                and requested_profile != document.get("profile")
            ):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    self._error(
                        "ui.repair.unsupported_profile",
                        "config repair only targets the supported verification profile path",
                    ),
                )
                return
            if document.get("confirmable") and plan is not None:
                token, expires_at = issue_preview_token(
                    self.ui_server.preview_secret,
                    entry.repo_id,
                    plan,
                )
                document["preview_token"] = token
                document["preview_expires_at"] = expires_at
            self._send_json(HTTPStatus.OK, document)
            return
        supplied = body.get("preview_token")
        if not isinstance(supplied, str) or not supplied:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.action.preview_required",
                    "confirming a config repair requires a preview token; run preview first",
                ),
            )
            return
        try:
            document, plan = preview_repair_config_action(entry, context)
        except (ConfigRepairError, PreviewTokenError) as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - report a safe action failure
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.repair.failed", "config repair preview failed"),
            )
            return
        if (
            requested_profile is not None
            and requested_profile != document.get("profile")
        ):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.repair.unsupported_profile",
                    "config repair only targets the supported verification profile path",
                ),
            )
            return
        try:
            verify_preview_token(
                self.ui_server.preview_secret,
                supplied,
                entry.repo_id,
                plan,
            )
        except PreviewTokenError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        if not document.get("confirmable"):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(
                    "ui.repair.blocked",
                    "config repair is blocked by manual placeholders or secret-like content",
                ),
            )
            return
        try:
            applied = write_repair_config_action(entry, context, plan=plan)
        except (ConfigRepairError, PreviewTokenError) as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error(exc.code, exc.message),
            )
            return
        except Exception:  # noqa: BLE001 - report a safe action failure
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.repair.failed", "config repair write failed"),
            )
            return
        self._send_json(HTTPStatus.OK, applied)

    def _scaffold_failed(self, exc: Exception) -> None:
        self._send_json(
            HTTPStatus.BAD_REQUEST,
            self._error(
                "ui.action.scaffold_failed",
                f"{exc.__class__.__name__}: scaffold failed",
            ),
        )

    def _origin_allowed(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            fetch_site = (self.headers.get("Sec-Fetch-Site") or "").lower()
            if fetch_site in {"cross-site", "same-site"}:
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    self._error("ui.origin.rejected", "cross-site write request rejected"),
                )
                return False
            return True
        port = self.ui_server.server_address[1]
        allowed = {
            f"http://127.0.0.1:{port}",
            f"http://localhost:{port}",
        }
        if origin in allowed:
            return True
        self._send_json(
            HTTPStatus.FORBIDDEN,
            self._error("ui.origin.rejected", "only the local console origin may write"),
        )
        return False

    def _read_json_body(self) -> dict[str, Any] | None:
        content_type = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if content_type != "application/json":
            self._send_json(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                self._error("ui.content_type.required", "Content-Type must be application/json"),
            )
            return None
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            self._send_json(
                HTTPStatus.LENGTH_REQUIRED,
                self._error("ui.length.required", "Content-Length is required"),
            )
            return None
        try:
            length = int(raw_length)
        except ValueError:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.length.invalid", "invalid Content-Length"),
            )
            return None
        if length <= 0:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.body.required", "a JSON object is required"),
            )
            return None
        if length > 65536:
            self._send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                self._error("ui.body.too_large", "request body is too large"),
            )
            return None
        payload = self.rfile.read(length)
        try:
            document = json.loads(payload)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.body.invalid", "request body is not valid JSON"),
            )
            return None
        if not isinstance(document, dict):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                self._error("ui.body.object_required", "request body must be a JSON object"),
            )
            return None
        return document

    def do_PUT(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._read_only()

    def do_PATCH(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._read_only()

    def do_DELETE(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._read_only()

    def do_OPTIONS(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._read_only()

    def send_error(
        self,
        code: int,
        message: str | None = None,
        explain: str | None = None,
    ) -> None:
        """Replace http.server's HTML error page with the JSON envelope.

        ``parse_request`` calls this for malformed request lines before
        ``self.path``/``self.command`` exist, so the response must not depend on
        them and must still carry the console's security headers.
        """

        try:
            status = HTTPStatus(code)
        except ValueError:
            status = HTTPStatus.BAD_REQUEST
        detail = message or explain or "invalid request"
        # A malformed request line can leave request_version at HTTP/0.9,
        # which suppresses headers entirely. Force a normal response.
        self.request_version = "HTTP/1.0"
        try:
            self._send_json(
                status,
                {
                    "schema": "change-harness/ui-error/v0.1",
                    "error": {"code": "ui.http.invalid", "message": detail},
                },
            )
        except Exception:  # noqa: BLE001 - the socket may already be gone
            self.close_connection = True

    def _read_only(self) -> None:
        if not self._host_allowed():
            return
        self._send_json(
            HTTPStatus.METHOD_NOT_ALLOWED,
            {
                "schema": "change-harness/ui-error/v0.1",
                "error": {
                    "code": "ui.method.not_allowed",
                    "message": "This console is read-only; use GET.",
                },
            },
            extra_headers={"Allow": "GET"},
        )

    def _host_allowed(self) -> bool:
        host = self.headers.get("Host", "").strip().lower().rstrip(".")
        port = self.ui_server.server_address[1]
        allowed = {
            f"127.0.0.1:{port}",
            f"localhost:{port}",
            "127.0.0.1",
            "localhost",
        }
        if host in allowed:
            return True
        self._send_json(
            HTTPStatus.FORBIDDEN,
            {
                "schema": "change-harness/ui-error/v0.1",
                "error": {
                    "code": "ui.host.rejected",
                    "message": "This console only serves 127.0.0.1.",
                },
            },
        )
        return False

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        prefix = "Bearer "
        if not header.startswith(prefix):
            self._unauthorized("missing bearer token")
            return False
        supplied = header[len(prefix):]
        try:
            matches = hmac.compare_digest(
                supplied.encode("utf-8"), self.ui_server.token.encode("utf-8")
            )
        except UnicodeEncodeError:
            matches = False
        if not matches:
            self._unauthorized("bearer token rejected")
            return False
        return True

    def _unauthorized(self, message: str) -> None:
        self._send_json(
            HTTPStatus.UNAUTHORIZED,
            {
                "schema": "change-harness/ui-error/v0.1",
                "error": {"code": "ui.auth.rejected", "message": message},
            },
            extra_headers={"WWW-Authenticate": "Bearer"},
        )

    def _send_asset(self, path: str) -> None:
        name, content_type = STATIC_ASSETS[path]
        try:
            body = (ASSETS / name).read_bytes()
        except OSError:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {
                    "schema": "change-harness/ui-error/v0.1",
                    "error": {
                        "code": "ui.asset.missing",
                        "message": f"packaged asset is missing: {name}",
                    },
                },
            )
            return
        self._send_bytes(HTTPStatus.OK, content_type, body)

    def _send_json(
        self,
        status: HTTPStatus,
        document: Any,
        *,
        extra_headers: dict[str, str] | None = None,
        body: bool = True,
    ) -> None:
        payload = json.dumps(document, indent=2, sort_keys=True).encode("utf-8")
        self._send_bytes(
            status,
            "application/json; charset=utf-8",
            payload,
            extra_headers=extra_headers,
            body=body,
        )

    def _send_bytes(
        self,
        status: HTTPStatus,
        content_type: str,
        payload: bytes,
        *,
        extra_headers: dict[str, str] | None = None,
        body: bool = True,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        if extra_headers:
            for name, value in extra_headers.items():
                self.send_header(name, value)
        self.end_headers()
        self.close_connection = True
        if body:
            self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:
        # The default logger writes the raw request line, which would include a
        # query string. The only secret this server handles is a bearer token,
        # and it lives in a header, but suppressing the default logger keeps the
        # rule simple: the console never logs request details.
        return

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        # ``parse_request`` can call send_error before path/command are set.
        path = urlsplit(getattr(self, "path", "") or "").path or "/"
        command = getattr(self, "command", "-") or "-"
        sys.stderr.write(f"ch ui: {command} {path} {code}\n")


def create_server(
    root: Path | str,
    repo: str | None = None,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    token: str | None = None,
    workspace_path: Path | str | None = None,
    register: bool = True,
    identity_state_dir: Path | str | None = None,
    identity_secret_store: Any = None,
    identity_transport: Any = None,
    identity_inspector: Any = None,
    identity_clock: Any = None,
    reviewer_keygen: Any = None,
    reviewer_secret_store: Any = None,
    reviewer_state_dir: Path | str | None = None,
    ci_state_dir: Path | str | None = None,
    ci_transport: Any = None,
    ci_token_provider: Any = None,
    ci_observer: Any = None,
    environment_admin_transport: Any = None,
    environment_signing_secret_references: Any = None,
    environment_provider_secret_references: Any = None,
) -> UiServer:
    """Create (but do not start) a loopback-only console server."""

    if host != "127.0.0.1":
        raise ValueError("the local console binds 127.0.0.1 only")
    effective_token = token or secrets.token_urlsafe(32)
    return UiServer(
        (host, port),
        Path(root).resolve(),
        repo,
        effective_token,
        workspace_path=workspace_path,
        register=register,
        identity_state_dir=identity_state_dir,
        identity_secret_store=identity_secret_store,
        identity_transport=identity_transport,
        identity_inspector=identity_inspector,
        identity_clock=identity_clock,
        reviewer_keygen=reviewer_keygen,
        reviewer_secret_store=reviewer_secret_store,
        reviewer_state_dir=reviewer_state_dir,
        ci_state_dir=ci_state_dir,
        ci_transport=ci_transport,
        ci_token_provider=ci_token_provider,
        ci_observer=ci_observer,
        environment_admin_transport=environment_admin_transport,
        environment_signing_secret_references=environment_signing_secret_references,
        environment_provider_secret_references=environment_provider_secret_references,
    )


def serve(
    root: Path | str,
    repo: str | None = None,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    open_browser: bool = True,
    workspace_path: Path | str | None = None,
) -> int:
    """Run the console until interrupted, printing the tokenized local URL."""

    server = create_server(
        root, repo, host=host, port=port, workspace_path=workspace_path
    )
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}/#token={server.token}"
    print(f"ch ui: {url}", flush=True)
    print(
        "ch ui: local-only; repository reads are read-only; press Ctrl+C to stop",
        file=sys.stderr,
        flush=True,
    )
    if open_browser:
        try:
            opened = webbrowser.open(url)
        except Exception:  # noqa: BLE001 - a missing browser is not fatal
            opened = False
        if not opened:
            print(
                "ch ui: could not open a browser; use the URL above",
                file=sys.stderr,
            )
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        print("ch ui: stopped", file=sys.stderr)
    finally:
        server.server_close()
    return 0
