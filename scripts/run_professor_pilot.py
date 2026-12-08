"""Run the synthetic supplier pilot against the actual configured model."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory

from pydantic import SecretStr

from freight_agent.config import Settings, validate_llm_settings
from freight_agent.db.engine import get_session
from freight_agent.db.migrations import init_schema


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("openai", "ollama"), default="openai")
    args = parser.parse_args()
    settings = Settings()
    update = {}
    if args.provider == "openai":
        if (settings.active_llm_provider != "openai_compatible"
                or settings.active_llm_base_url != "https://api.openai.com/v1"):
            parser.error("Configure the private OpenAI project key, official endpoint, and model first.")
    else:
        update.update(llm_api_key=SecretStr(""), openai_api_key=SecretStr(""))
    fixture = Path(__file__).resolve().parents[1] / "tests" / "integration" / "test_professor_pilot.py"
    run_pilot = run_path(str(fixture))["run_pilot"]
    with TemporaryDirectory(prefix="freight-professor-pilot-") as folder:
        root = Path(folder)
        pilot = settings.model_copy(update={
            **update, "database_url": f"sqlite:///{root / 'pilot.db'}",
            "workspace_dir": root / "workspace",
            "supplier_master_csv_path": root / "Supplier_Master_Database.csv",
            "gmail_background_enabled": False, "enable_gmail_send": False,
        })
        try:
            validate_llm_settings(pilot)
        except ValueError as exc:
            parser.error(str(exc))
        with get_session(pilot) as session:
            init_schema(session)
        result = run_pilot(pilot)
        print(json.dumps({"provider": args.provider, "model": pilot.active_llm_model, **result}, indent=2))


if __name__ == "__main__":
    main()
