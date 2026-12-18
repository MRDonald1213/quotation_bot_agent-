from __future__ import annotations

from typing import Optional

import typer

from ..services.common import with_session
from ..services.quotation_naming import name_for_intake, names_for_intakes
from .common import Table, console, err_console, settings_or_exit, typed_errors


@typed_errors
def classify_(intake_id: str, dry_run: bool = typer.Option(False, "--dry-run",
               help="Print the proposed classification without persisting it.")) -> None:
    from ..services.classification import classify_intake
    settings = settings_or_exit()
    item, result = classify_intake(settings, intake_id, dry_run=dry_run)
    console.print(f"classification: [bold]{item.classification_status}[/bold] "
                  f"(confidence {result.confidence:.2f})")
    console.print(f"reason: {result.reason}")
    if result.carrier_name:
        console.print(f"carrier: {result.carrier_name}")
    if result.shipment_reference:
        console.print(f"shipment reference: {result.shipment_reference}")
    if dry_run:
        err_console.print("[yellow]dry-run: nothing persisted[/yellow]")


@typed_errors
def process(
    intake_id: str,
    dry_run: bool = typer.Option(False, "--dry-run", help="Show proposed changes without persisting."),
    force: bool = typer.Option(False, "--force", help="Override an irrelevant/needs_review gate (audited)."),
    shipment: Optional[str] = typer.Option(None, "--shipment", help="Link an unassigned intake to this shipment ID or reference."),
) -> None:
    """Classify, extract, validate, resolve the shipment route automatically, save quotation/evidence/gaps."""
    from ..services.extraction import extract_and_store_quote
    settings = settings_or_exit()
    summary = extract_and_store_quote(
        settings, intake_id, dry_run=dry_run, force=force, shipment_reference=shipment,
    )
    _print_summary(summary, dry_run)


def _print_summary(summary, dry_run: bool) -> None:
    if summary.classification is not None:
        console.print(f"classified: {summary.classification.document_type} "
                      f"(quote={summary.classification.is_freight_quote}, "
                      f"conf={summary.classification.confidence:.2f})")
    if summary.shipment_id is not None:
        status = str(summary.shipment_status)
        color = "yellow" if status == "needs_review" else "green"
        console.print(f"shipment: [{color}]{summary.shipment_id} ({status})[/{color}]")
    if summary.quotation_id:
        console.print(f"[green]quotation created[/green] id={summary.quotation_id} "
                      f"status={summary.comparison_status}")
    console.print(f"gaps: {summary.gap_count} ({summary.critical_gap_count} critical)")
    for note in summary.notes:
        console.print(f"  • {note}")
    if dry_run:
        err_console.print("[yellow]dry-run: nothing persisted[/yellow]")


@typed_errors
def list_(
    shipment_id: Optional[str] = typer.Option(None, "--shipment-id"),
    status: Optional[str] = typer.Option(None, "--status"),
) -> None:
    settings = settings_or_exit()
    with with_session(settings) as repos:
        items = repos.list_intakes(shipment_id, status)
        names = names_for_intakes(repos.session, (str(i.id) for i in items))
    table = Table(title="intake items")
    for col in ("id", "quotation", "file", "source", "sha256", "classification", "confidence", "processing"):
        table.add_column(col)
    for i in items:
        table.add_row(str(i.id)[:8], names.get(str(i.id), "Quotation"), i.original_filename, str(i.source_type),
                      i.content_sha256[:10], str(i.classification_status),
                      f"{i.classification_confidence:.2f}" if i.classification_confidence is not None else "-",
                      str(i.processing_status))
    console.print(table)


@typed_errors
def show(intake_id: str) -> None:
    settings = settings_or_exit()
    with with_session(settings) as repos:
        item = repos.get_intake(intake_id)
        name = name_for_intake(repos.session, str(item.id))
    console.print(f"[bold]{name}[/bold] ({item.content_sha256[:16]}…)")
    console.print(f"file={item.original_filename}")
    console.print(f"source={item.source_type} status={item.classification_status}/{item.processing_status}")
    if item.classification_reason:
        console.print(f"reason: {item.classification_reason}")
    preview = item.raw_text[:600].replace("\n", " ")
    console.print(f"[dim]text preview: {preview}…[/dim]")


@typed_errors
def delete(intake_id: str) -> None:
    """Delete an intake item and all associated quotations, evidence, gaps, and drafts."""
    settings = settings_or_exit()
    with with_session(settings) as repos:
        item = repos.get_intake(intake_id)
        filename = item.original_filename
        repos.delete_intake_cascade(intake_id)
    console.print(f"[green]deleted[/green] intake {intake_id} ({filename}) and all associated data")
