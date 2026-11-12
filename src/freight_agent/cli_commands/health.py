from __future__ import annotations

import shutil
from pathlib import Path

import typer
from sqlalchemy import text

from .common import Table, console, err_console, settings_or_exit, typed_errors


@typed_errors
def cmd_init() -> None:
    """Create workspace folders, .env template, and the SQLite schema."""
    settings = settings_or_exit()
    settings.workspace_dir.mkdir(parents=True, exist_ok=True)
    (settings.workspace_dir / "imported").mkdir(parents=True, exist_ok=True)
    (settings.workspace_dir / "exports").mkdir(parents=True, exist_ok=True)

    env = Path(".env")
    template = Path(__file__).resolve().parents[2].parent / ".env.example"
    if not env.exists() and template.exists():
        shutil.copy2(template, env)
        console.print(f"[green]created[/green] {env} (set LLM_API_KEY for remote mode, or OLLAMA_MODEL for local mode)")
    elif not env.exists():
        console.print("[yellow]no .env and no template found; set environment variables manually[/yellow]")

    from ..db.engine import get_session
    from ..db.migrations import init_schema
    session = get_session(settings)
    try:
        applied = init_schema(session)
    finally:
        session.close()
    console.print(f"[green]database ready[/green] {settings.database_url}"
                  + (f" (applied {', '.join(applied)})" if applied else " (already current)"))
    console.print(f"[dim]absolute path: {settings.database_path}[/dim]")


@typed_errors
def cmd_health() -> None:
    """Check SQLite, the selected model provider, configured model, and parser capabilities.
    The health probe sends no document text to any endpoint."""
    settings = settings_or_exit()
    table = Table(title="freight health")
    table.add_column("check")
    table.add_column("status")
    table.add_column("detail")

    ok = True

    # SQLite read/write
    from ..db.engine import get_session
    from ..db.migrations import schema_status
    try:
        session = get_session(settings)
        try:
            session.execute(text("SELECT 1"))
            initialized, version = schema_status(session)
            table.add_row("sqlite", "[green]ok[/green]" if initialized else "[red]missing schema[/red]",
                          f"{settings.database_path} (schema v{version})" if initialized
                          else f"{settings.database_path} — run `freight init`")
            ok = ok and initialized
        finally:
            session.close()
    except Exception as exc:  # noqa: BLE001
        ok = False
        table.add_row("sqlite", "[red]fail[/red]", str(exc)[:120])

    # Selected model provider and model catalog. Some compatible endpoints do
    # not expose /models, so reachability remains distinct from catalog visibility.
    from ..agents.model import check_model_provider
    reachable, detail, models = check_model_provider(settings)
    provider = "Ollama" if settings.active_llm_provider == "ollama" else "OpenAI-compatible"
    if not settings.active_llm_model:
        ok = False
        table.add_row("model config", "[red]missing[/red]", f"Configure a model for {provider}")
    else:
        table.add_row("model config", "[green]ok[/green]", settings.active_llm_model)
    table.add_row(f"{provider} provider", "[green]ok[/green]" if reachable else "[red]unavailable[/red]", detail)
    if reachable and models:
        model_listed = settings.active_llm_model in models
        table.add_row("model catalog", "[green]listed[/green]" if model_listed else "[yellow]not listed[/yellow]",
                      f"available: {', '.join(models)}")
        if settings.active_llm_provider == "ollama":
            ok = ok and model_listed
    ok = ok and reachable

    # parser capabilities
    caps = []
    for name, mod in (("pdf", "pypdf"), ("docx", "docx"), ("xlsx", "openpyxl")):
        try:
            __import__(mod)
            caps.append(f"{name}:yes")
        except ImportError:
            caps.append(f"{name}:[red]no[/red]")
    table.add_row("parsers", "txt,eml always", ", ".join(caps))

    console.print(table)
    if not ok:
        err_console.print("[yellow]fix the issues above before running quotation or clarification processing.[/yellow]")
        raise typer.Exit(code=3)
