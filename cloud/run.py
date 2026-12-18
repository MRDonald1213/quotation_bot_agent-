"""Free cloud pilot entry point. Local review keeps its existing settings."""
from __future__ import annotations

import hmac
import json
import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from freight_agent.api.app import create_app
from freight_agent.config import Settings, validate_llm_settings
from .store import Checkpoints


def guard(app, checkpoints: Checkpoints, invite: str, hostname: str) -> None:
    if len(invite) < 20:
        raise ValueError("Configure a private pilot invitation")
    previous = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(instance):
        thread = threading.Thread(target=checkpoints.monitor, daemon=True)
        thread.start()
        try:
            async with previous(instance):
                yield
        finally:
            checkpoints.stop.set()
            await run_in_threadpool(thread.join, 20)
            if not checkpoints.retired:
                await run_in_threadpool(checkpoints.save)

    app.router.lifespan_context = lifespan

    @app.middleware("http")
    async def gateway(request: Request, call_next):
        response = await dispatch(request, call_next)
        response.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                                 "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow"})
        if not (request.scope["path"].startswith("/static/") and response.status_code in {200, 304}):
            response.headers["Cache-Control"] = "private, no-store"
        return response

    async def dispatch(request: Request, call_next):
        path = request.scope["path"]
        if path == "/":
            return RedirectResponse("/company", status_code=303)
        if path in {"/api/login", "/static/source.zip", "/static/demo.mp4"}:
            return JSONResponse({"error": "Unavailable"}, status_code=404)
        if not checkpoints.ready:
            return JSONResponse({"error": "Cloud storage unavailable. Please try again later."}, status_code=503)
        write = request.method not in {"GET", "HEAD", "OPTIONS"}
        if write:
            if request.headers.get("origin") not in {None, "https://" + hostname}:
                return JSONResponse({"error": "Cross-origin request refused."}, status_code=403)
            if int(request.headers.get("content-length") or 0) > 26 * 1024 * 1024:
                return JSONResponse({"error": "Upload too large"}, status_code=413)
            if path.rstrip("/") == "/api/company/register":
                supplied = request.headers.get("x-freight-invite", "")
                if not hmac.compare_digest(supplied.encode(), invite.encode()):
                    return JSONResponse({"error": "Enter a valid pilot invitation code."}, status_code=403)
        request.scope["scheme"] = "https"
        response = await call_next(request)
        if (write or path == "/api/gmail/oauth/callback") and response.status_code < 500:
            try:
                await run_in_threadpool(checkpoints.save)
            except Exception as exc:
                logging.error("Checkpoint failed (%s)", type(exc).__name__)
                return JSONResponse({"error": "Save could not be confirmed. Check status before retrying."}, status_code=503)
        return response
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[hostname])


def build():
    os.umask(0o077)
    config = json.loads(Path("/etc/secrets/pilot.json").read_text())
    host = os.environ["RENDER_EXTERNAL_HOSTNAME"]
    if not host.endswith(".onrender.com"):
        raise RuntimeError("Missing public hostname")
    base = Path("/app/data")
    base.mkdir(exist_ok=True)
    credentials = base / "google.json"
    credentials.write_text(json.dumps(config["google"]))
    # A new staging location is unsafe because workspace paths are absolute.
    root = base / "companies"
    db = Checkpoints(root, config["neon"], config["storage_key"])
    db.restore()
    settings = Settings(_env_file=None, COMPANY_PILOT_ENABLED=True, COMPANY_PILOT_DIR=root,
        COMPANY_GMAIL_ENABLED=True, COMPANY_GMAIL_SEND_ENABLED=True, COMPANY_GMAIL_BACKGROUND_ENABLED=True,
        COMPANY_GMAIL_REDIRECT_URI=f"https://{host}/api/gmail/oauth/callback",
        GOOGLE_OAUTH_CREDENTIALS_PATH=str(credentials), COMPANY_GMAIL_TOKEN_KEY=config["gmail_key"],
        GMAIL_BACKGROUND_ENABLED=False, GMAIL_SYNC_INTERVAL_SECONDS=90,
        DATABASE_URL="sqlite:////app/data/bootstrap.db", WORKSPACE_DIR=base / "empty",
        LLM_API_KEY=config["model_key"], LLM_BASE_URL=config["endpoint"], LLM_MODEL=config["model"])
    validate_llm_settings(settings)
    app = create_app(settings)
    db.save()
    guard(app, db, config["invite"], host)
    from freight_agent.services import gmail_send
    gmail_send.before_submission = db.save
    return app


if __name__ == "__main__":
    uvicorn.run(build(), host="0.0.0.0", port=int(os.environ.get("PORT", "10000")),
                access_log=False, proxy_headers=False, log_level="warning")
