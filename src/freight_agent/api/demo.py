"""Credential-free demonstration routes backed only by a synthetic session."""
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..domain.exceptions import ValidationFailureError
from ..services.demo_archive import archive
from ..services.interactive_demo import GuidedDemo, excel

STATIC = Path(__file__).parents[1] / "web" / "static"
COOKIE = "freight_walkthrough"


class DemoAction(BaseModel):
    action: str = Field(max_length=16)
    offer: str | None = Field(default=None, max_length=2)


def attach_guided_demo(app: FastAPI) -> None:
    demo = GuidedDemo()
    app.get("/api/guided-demo/archive")(archive)

    @app.get("/demo", include_in_schema=False)
    def demo_page():
        return FileResponse(STATIC / "guided-demo.html")

    @app.get("/api/guided-demo")
    def read(request: Request):
        return demo.read(request.cookies.get(COOKIE))

    @app.post("/api/guided-demo")
    def advance(request: Request, response: Response, body: DemoAction):
        token, data = demo.advance(request.cookies.get(COOKIE), body.action, body.offer)
        response.set_cookie(COOKIE, token, httponly=True, samesite="lax", path="/api/guided-demo",
                            secure=request.url.scheme == "https", max_age=3600)
        return data

    @app.get("/api/guided-demo/export/{kind}")
    def export(request: Request, kind: str):
        data = demo.read(request.cookies.get(COOKIE))
        if data["stage"] != "accepted":
            raise ValidationFailureError("Finish the simulated selection to download the report.")
        if kind == "pdf":
            from ..services.demo_pdf import export_demo_pdf
            payload, media = export_demo_pdf(data), "application/pdf"
        elif kind == "xlsx":
            payload, media = excel(data), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            raise ValidationFailureError("Choose PDF or Excel.")
        return Response(payload, media_type=media,
                        headers={"Content-Disposition": f'attachment; filename="Freight-AI-Demo.{kind}"'})
