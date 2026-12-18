from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from freight_agent.config import Settings
from freight_agent.db import engine as db_engine

FIXTURES = Path(__file__).parent / "fixtures" / "sample_quotes"
BUNDLED_SUPPLIER_MASTER = Path(__file__).parents[1] / "mock_data" / "Supplier_Master_Database.csv"


@pytest.fixture()
def empty_supplier_master(tmp_path: Path) -> Path:
    path = tmp_path / BUNDLED_SUPPLIER_MASTER.name
    with BUNDLED_SUPPLIER_MASTER.open(encoding="utf-8-sig", newline="") as source:
        header = next(csv.reader(source))
    with path.open("w", encoding="utf-8", newline="") as target:
        csv.writer(target).writerow(header)
    return path


@pytest.fixture()
def settings(tmp_path: Path, monkeypatch, empty_supplier_master: Path) -> Settings:
    # Tests use deterministic local fakes and must not inherit a developer's
    # remote model credentials from the process environment.
    for key in ("LLM_API_KEY", "OPENAI_API_KEY", "LLM_BASE_URL", "OPENAI_BASE_URL",
                "LLM_MODEL", "OPENAI_MODEL"):
        monkeypatch.delenv(key, raising=False)
    s = Settings(
        _env_file=None,
        demo_login_enabled=False, legacy_auth_required=False, gmail_background_enabled=False,
        ollama_base_url="http://localhost:11434/v1",
        ollama_model="fake-model",
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        workspace_dir=tmp_path / "workspace",
        supplier_master_csv_path=empty_supplier_master,
        llm_max_retries=0,
    )
    from freight_agent.db.engine import get_session
    from freight_agent.db.migrations import init_schema
    session = get_session(s)
    init_schema(session)
    session.close()
    return s


class FakeLLM:
    """Routes by prompt marker; records every prompt received for assertions."""

    def __init__(self) -> None:
        self.responses: dict[str, object] = {}
        self.prompts: list[str] = []

    def handler(self, messages, ctx):
        text = json.dumps([m.part_kind if hasattr(m, "part_kind") else str(m) for m in messages])
        combined = str(messages)
        self.prompts.append(combined)
        for marker, payload in self.responses.items():
            if marker in combined:
                if isinstance(payload, Exception):
                    raise payload
                return ModelResponse(parts=[TextPart(json.dumps(payload))])
        raise AssertionError(f"FakeLLM has no response for prompt; markers={list(self.responses)}\n{text[:400]}")

    def model(self) -> FunctionModel:
        return FunctionModel(self.handler)


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch) -> FakeLLM:
    fake = FakeLLM()
    monkeypatch.setattr("freight_agent.agents.model.build_ollama_model",
                        lambda settings: fake.model())
    return fake


@pytest.fixture()
def quote_a_file() -> Path:
    return FIXTURES / "quote_a_baltic_lines.txt"


@pytest.fixture()
def newsletter_file() -> Path:
    return FIXTURES / "unrelated_newsletter.txt"


@pytest.fixture()
def master_quote_file(tmp_path: Path, fake_llm: FakeLLM) -> Path:
    valid_until = date.today() + timedelta(days=60)
    path = tmp_path / "master_quote.txt"
    path.write_text(
        "Supplier Name: Baltic Freight\nQuotation Reference: BALTIC-001\n"
        "Origin City: Baku\nOrigin Country: Azerbaijan\n"
        "Destination City: Hamburg\nDestination Country: Germany\n"
        "Transport Mode: Ocean\nCargo Type: General cargo\nQuoted Price: 1200\n"
        "Currency: USD\nPricing Basis: per 40HC container\nDelivery Time: 12 days\n"
        f"Quotation Valid Until: {valid_until}\nPayment Terms: Net 30\n",
        encoding="utf-8",
    )
    fake_llm.responses["You are a document classifier"] = {
        "is_freight_quote": True, "reason": "Freight quote fixture", "confidence": 0.99,
        "needs_human_review": False, "document_type": "carrier_quote",
    }
    fake_llm.responses["DESTINATION_SCHEMA"] = {"fields": [], "issues": []}
    return path
