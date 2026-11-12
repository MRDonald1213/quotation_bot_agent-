from __future__ import annotations

from .common import Table, console, settings_or_exit, typed_errors


@typed_errors
def show() -> None:
    settings = settings_or_exit()
    table = Table(title="effective configuration (from env / .env)")
    table.add_column("key")
    table.add_column("value")
    provider_label = ("Local Ollama" if settings.active_llm_provider == "ollama"
                      else "OpenAI-compatible endpoint")
    for key, value in (
        ("MODEL_PROVIDER (derived)", provider_label),
        ("LLM_MODEL", settings.active_llm_model),
        ("LLM_BASE_URL", settings.active_llm_base_url),
        ("classification_confidence_threshold", settings.classification_confidence_threshold),
        ("wait_window_minutes", settings.wait_window_minutes),
        ("max_file_size_mb", settings.max_file_size_mb),
        ("max_text_chars", settings.max_text_chars),
        ("llm_timeout_seconds", settings.llm_timeout_seconds),
        ("llm_max_retries", settings.llm_max_retries),
        ("workspace_dir", settings.workspace_dir),
        ("database_url", settings.database_url),
    ):
        marker = " [red](unset)[/red]" if key == "LLM_MODEL" and not value else ""
        table.add_row(str(key).upper(), f"{value}{marker}")
    console.print(table)
