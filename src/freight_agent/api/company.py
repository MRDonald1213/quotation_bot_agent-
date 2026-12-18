"""Authenticated company dispatch for the local pilot."""
from __future__ import annotations

import csv
import re
import json
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field

from ..config import Settings
from ..services import company_desk, performance, commercial
from ..domain.exceptions import ValidationFailureError
from ..services.company_accounts import CompanyProfile, CompanyRegistry

COOKIE = "freight_company"
STATIC = Path(__file__).parents[1] / "web" / "static"


class Registration(CompanyProfile):
    password: str = Field(min_length=12, max_length=128)


class RecoveryAddress(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class ResetPassword(RecoveryAddress):
    code: str = Field(pattern=r"^[0-9]{8}$")
    password: str = Field(min_length=12, max_length=128)


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class CompanyLogin(Credentials):
    company_id: str | None = Field(default=None, max_length=64)


class LanguagePreference(BaseModel):
    language: str = Field(pattern="^(en|az|ru)$")


class Setup(BaseModel):
    strictness: str
    complete: bool = False


def company_permission(method: str, path: str, identity: dict, gmail_enabled: bool, sending: bool = False) -> bool:
    if identity["role"] != "owner":
        return False
    if path.startswith("/api/gmail/"):
        if path in {"/api/gmail/status", "/api/gmail/inbox"} and method == "GET":
            return True
        return gmail_enabled
    if path in {"/api/supplier-databases/from-path", "/api/supplier-databases/preview-path",
                "/api/workspace/quotation-data", "/api/action", "/api/login"}:
        return False
    if method == "POST" and re.fullmatch(r"/api/supplier-email-drafts/[^/]+/(send|reconcile)", path):
        return gmail_enabled and sending
    if path.endswith(("/send", "/mark-sent", "/reconcile")):
        return False
    return True


class CompanyDispatch:
    def __init__(self, app, registry, workspace_app, gmail_enabled, sending):
        self.sending = sending
        self.app = app
        self.registry = registry
        self.workspace_app = workspace_app
        self.gmail_enabled = gmail_enabled

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)
        path = request.url.path
        token = request.cookies.get(COOKIE)
        if (token or path.startswith("/api/company/")) and request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin") or request.headers.get("referer")
            if origin and urlsplit(origin).netloc != request.url.netloc:
                return await JSONResponse({"error": "Cross-origin request refused."}, status_code=403)(scope, receive, send)
        if not token or not (path == "/app" or path.startswith("/api/")) or path.startswith(("/api/company/", "/api/guided-demo")):
            return await self.app(scope, receive, send)
        from starlette.concurrency import run_in_threadpool

        identity = await run_in_threadpool(self.registry.identity, token)
        if not identity:
            response = (RedirectResponse("/company", status_code=303) if path == "/app"
                        else JSONResponse({"error": "Sign in to your company again."}, status_code=401))
        elif path == "/api/session":
            response = JSONResponse({"authenticated": True, "role": "admin",
                                     "company": identity["profile"]["name"],
                                     "membership_id": identity["id"], "business_type": identity["profile"].get("business_type"), "display_name": identity["name"],
                                     "can_review_email": True,
                                     "can_accept_offer": True,
                                     "company_pilot": True, "language": identity["profile"]["language"], "timezone": identity["profile"]["timezone"],
                                     "company_gmail_enabled": self.gmail_enabled, "gmail_send_enabled": self.sending, "public_demo_mode": False})
        elif not self.gmail_enabled and path == "/api/gmail/status" and request.method == "GET":
            response = JSONResponse({"configured": False, "accounts": [], "stored_authorisation": False,
                                     "send_enabled": False, "queue": {"queued": 0, "reading": 0,
                                     "reading_message_id": None, "error": None}, "running": False,
                                     "automatic_status": "disabled", "last_successful_sync_at": None})
        elif not self.gmail_enabled and path == "/api/gmail/inbox" and request.method == "GET":
            response = JSONResponse([])
        elif path == "/api/logout" and request.method == "POST":
            await run_in_threadpool(self.registry.revoke_session, token)
            response = JSONResponse({"ok": True})
            response.delete_cookie(COOKIE)
        elif not company_permission(request.method, path, identity, self.gmail_enabled, self.sending):
            response = JSONResponse({"error": "This action is unavailable for your company."}, status_code=403)
        else:
            state = scope.setdefault("state", {})
            state["company_identity"] = identity
            child = await run_in_threadpool(self.workspace_app, identity)
            return await child(scope, receive, send)
        response.headers["Cache-Control"] = "no-store"
        await response(scope, receive, send)


def attach_company_pilot(app: FastAPI, settings: Settings) -> None:
    from .app import create_app

    registry = CompanyRegistry(settings.company_pilot_dir)
    app.state.company_registry = registry
    workspaces = {}
    workspace_lock = Lock()
    attempt_lock = Lock()
    attempts: dict[str, tuple[float, int]] = {}

    def limit_auth_attempts(request: Request) -> None:
        peer = request.client.host if request.client else "unknown"
        now = monotonic()
        with attempt_lock:
            expired = [host for host, (until, _) in attempts.items() if until <= now]
            for host in expired:
                del attempts[host]
            until, count = attempts.get(peer, (now + 60, 0))
            if count >= 30 or (peer not in attempts and len(attempts) >= 2000):
                raise HTTPException(status_code=429, detail="Too many requests. Try again in a minute.")
            attempts[peer] = (until, count + 1)


    sending = settings.company_gmail_enabled and settings.company_gmail_send_enabled and not settings.public_demo_mode

    def workspace_settings(identity: dict) -> Settings:
        folder = registry.root / identity["company_id"]
        folder.mkdir(mode=0o700, exist_ok=True)
        master = folder / "Supplier_Master_Database.csv"
        if not master.exists():
            with settings.project_supplier_master_csv_path.open(encoding="utf-8-sig", newline="") as source:
                headers = next(csv.reader(source))
            with master.open("x", encoding="utf-8", newline="") as target:
                csv.writer(target).writerow(headers)
        return settings.model_copy(update={
            "database_url": f"sqlite:///{folder / 'workspace.db'}", "workspace_dir": folder / "files",
            "supplier_master_csv_path": master, "google_oauth_token_path": str(folder / "gmail.json"),
            "google_oauth_credentials_path": settings.google_oauth_credentials_path if settings.company_gmail_enabled else "",
            "gmail_background_enabled": settings.company_gmail_enabled and settings.company_gmail_background_enabled,
            "enable_gmail_send": sending,
            "company_scope": identity["company_id"], "app_timezone": identity["profile"]["timezone"], "public_demo_mode": False, "demo_login_enabled": False,
        })

    def start_monitor(child: FastAPI) -> None:
        tenant = child.state.settings
        stop_event = getattr(app.state, "gmail_stop_event", None)
        if (not tenant.gmail_background_enabled or not tenant.project_oauth_token_path.is_file()
                or stop_event is None or stop_event.is_set()):
            return
        with workspace_lock:
            monitor = getattr(child.state, "gmail_monitor_thread", None)
            if monitor and monitor.is_alive():
                return
            from ..services.company_gmail import validate_configuration
            from ..domain.exceptions import ConfigurationError
            try:
                validate_configuration(tenant)
            except ConfigurationError:
                return
            from ..services.gmail_sync import start_background_monitor
            child.state.gmail_monitor_thread = start_background_monitor(tenant, stop_event)

    def workspace_app(identity: dict) -> FastAPI:
        with workspace_lock:
            company = identity["company_id"]
            if company not in workspaces:
                child = create_app(workspace_settings(identity), company_child=True)
                child.state.company_registry = registry
                child.state.start_company_mailbox = lambda: start_monitor(child)
                workspaces[company] = child
            child = workspaces[company]
        start_monitor(child)
        return child

    def require(request: Request) -> dict:
        identity = registry.identity(request.cookies.get(COOKIE))
        if not identity:
            raise HTTPException(status_code=401, detail="Sign in to your company.")
        if identity["role"] != "owner":
            raise HTTPException(status_code=403, detail="This operation requires a company owner.")
        return identity

    from .commercial import attach
    attach(app, registry, require, workspace_app)

    def establish(request: Request, response: Response, member: str) -> dict:
        response.set_cookie(COOKIE, registry.issue_session(member), httponly=True, samesite="lax",
                            secure=request.url.scheme == "https", max_age=8*3600)
        return {"ok": True}

    @app.get("/company", include_in_schema=False)
    def company_page():
        return FileResponse(STATIC / "company.html", headers={"Cache-Control": "no-store"})

    @app.get("/api/company/performance")
    def ranking(request: Request, country: str = "", route: str = ""):
        user = require(request)
        return performance.history(workspace_app(user).state.settings, registry.weights(user), country, route)

    @app.post("/api/company/performance/explain")
    def explain(request: Request, body: performance.Explanation):
        user = require(request)
        return performance.explain(workspace_app(user).state.settings, registry.weights(user), body)

    @app.post("/api/company/performance")
    def set_weights(request: Request, body: performance.WeightSetting):
        return {"weights": registry.weights(require(request), body.weights)}

    @app.get("/api/company/desk")
    def desk(request: Request):
        identity = require(request)
        return {**company_desk.approvals(workspace_app(identity).state.settings, identity["strictness"]),
                "commercial": commercial.pending(registry, identity),
                "can_override": True}

    @app.post("/api/company/exceptions/{identifier}")
    def review_exception(request: Request, identifier: str, body: company_desk.ExceptionNote):
        user = require(request)
        company_desk.allow_exception(workspace_app(user).state.settings, identifier, user["id"], body)
        return {"ok": True}

    @app.post("/api/company/reviews/{identifier}")
    def review(request: Request, identifier: str, body: company_desk.ReviewNote):
        owner = require(request)
        company_desk.review(workspace_app(owner).state.settings, identifier, owner["id"], body)
        return {"ok": True}

    @app.get("/api/company/status")
    def company_status(request: Request):
        identity = registry.identity(request.cookies.get(COOKIE))
        return {"enabled": True, "identity": identity}

    @app.post("/api/company/register", status_code=201)
    def register(request: Request, response: Response, body: Registration):
        limit_auth_attempts(request)
        profile = CompanyProfile.model_validate(body.model_dump(exclude={"password"}))
        return establish(request, response, registry.register(profile, body.password))

    @app.post("/api/company/password/request", status_code=202)
    def request_code(request: Request, body: RecoveryAddress, tasks: BackgroundTasks):
        from ..services.password_reset import delivery_mode, request_code as send_code
        limit_auth_attempts(request)
        mode = delivery_mode(settings)
        if mode == "disabled":
            raise HTTPException(503, "Email recovery is disabled on this server.")
        tasks.add_task(send_code, registry, body.email, workspace_settings,
                       sender=settings, mode=mode)
        return {"ok": True}

    @app.post("/api/company/password/reset")
    def reset_password(request: Request, response: Response, body: ResetPassword):
        from ..services.password_reset import reset
        limit_auth_attempts(request)
        if settings.public_demo_mode or not reset(registry, body.email, body.code, body.password):
            raise HTTPException(400, "Invalid or expired code. Request a new code if needed.")
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.post("/api/company/login")
    def login(request: Request, response: Response, body: CompanyLogin):
        limit_auth_attempts(request)
        companies = registry.login(body.email, body.password)
        if body.company_id is not None:
            companies = [company for company in companies if company["id"] == body.company_id]
        if not companies:
            return JSONResponse({"error": "Incorrect email or password."}, status_code=401)
        if len(companies) > 1:
            return {"companies": [{"id": company["id"], "name": company["name"]} for company in companies]}
        return establish(request, response, companies[0]["membership_id"])

    @app.put("/api/company/language")
    def save_language(request: Request, body: LanguagePreference):
        owner = require(request)
        registry.save_language(owner, body.language)
        from ..services.supplier_workflow import localize_pending_drafts
        count = localize_pending_drafts(workspace_app(owner).state.settings, body.language)
        return {"language": body.language, "localized_drafts": count}

    @app.put("/api/company/setup")
    def setup(request: Request, body: Setup):
        registry.save_setup(require(request), body.strictness, body.complete)
        return {"ok": True}

    @app.get("/api/company/imports/{kind}/template")
    def template(kind: str):
        from ..services.company_imports import TEMPLATES
        if kind not in TEMPLATES:
            raise ValidationFailureError("Unknown import type.")
        return PlainTextResponse(TEMPLATES[kind], media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="{kind}.csv"'})

    @app.post("/api/company/imports/{kind}")
    def import_records(request: Request, kind: str, file: UploadFile = File(...), apply: bool = False):
        from ..services.company_imports import apply_import, preview

        owner = require(request)
        payload = file.file.read(2_000_001)
        if len(payload) > 2_000_000:
            raise ValidationFailureError("The import exceeds the 2 MB pilot limit.")
        filename = Path(file.filename or "").name
        rows, errors = preview(filename, payload, kind)
        if apply and errors:
            raise ValidationFailureError("Fix the preview errors before applying the import.")
        result = {"rows": rows[:10], "count": len(rows), "errors": errors[:30]}
        if apply:
            scoped_settings = workspace_app(owner).state.settings
            result["version"] = apply_import(registry, owner, kind, filename, rows, scoped_settings)
        return result

    @app.get("/api/company/imports")
    def import_history(request: Request):
        owner = require(request)
        return registry.import_history(owner["company_id"])

    def restore_mailboxes():
        if not (settings.company_gmail_enabled and settings.company_gmail_background_enabled):
            return
        for row in registry.companies():
            if (registry.root / row["id"] / "gmail.json").is_file():
                workspace_app({"company_id": row["id"], "profile": json.loads(row["profile"])})

    app.state.restore_company_mailboxes = restore_mailboxes
    app.add_middleware(CompanyDispatch, registry=registry, workspace_app=workspace_app,
                       gmail_enabled=settings.company_gmail_enabled, sending=sending)
