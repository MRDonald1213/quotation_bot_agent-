"""Company-only commercial workspace routes."""
from fastapi import FastAPI, Request

from ..services import commercial as service, rfq
from ..agents import rfq as agent
from ..services.company_accounts import CompanyRegistry


def attach(app: FastAPI, registry: CompanyRegistry, require, workspace_app) -> None:
    path = "/api/company/commercial"

    @app.get(path)
    def overview(request: Request):
        user = require(request)
        with registry.transaction() as db:
            drafts = [service.visible(user, d) for d in service.documents(db, user)]
        return dict(drafts=drafts, simulate=True)

    @app.post(path + "/extract")
    def extract(request: Request, body: agent.Brief):
        return rfq.extract(workspace_app(require(request)).state.settings, body)

    @app.post(path + "/rfq")
    def generate(request: Request, body: rfq.RequestDetails):
        user = require(request)
        return rfq.prepare(registry, user, workspace_app(user).state.settings, body)

    @app.post(path + "/{identifier}")
    def change(request: Request, identifier: str, body: service.Decision):
        user = require(request)
        return service.change(registry, user, workspace_app(user).state.settings, identifier, body)
