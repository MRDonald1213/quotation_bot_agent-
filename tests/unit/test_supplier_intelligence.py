from __future__ import annotations

import csv
from pathlib import Path

from freight_agent.services.supplier_intelligence import DATA_FILE, list_suppliers, query


def test_supplier_master_has_required_identity_columns() -> None:
    assert DATA_FILE.name == "Supplier_Master_Database.csv"
    with DATA_FILE.open(encoding="utf-8-sig", newline="") as handle:
        header = next(csv.reader(handle))
    assert len(header) == len(set(header))
    assert {"Supplier_ID", "Supplier_Name", "Quotation_ID", "Quotation_Reference"} <= set(header)


def test_empty_supplier_directory_and_route_query_do_not_invent_records(empty_supplier_master: Path) -> None:
    result = list_suppliers(category="Ocean Carrier", origin="Shenzhen", destination="Hamburg",
                            csv_path=empty_supplier_master)
    assert result["suppliers"] == []
    assert result["data_note"]

    answer = query("Find ocean suppliers operating between Shenzhen and Hamburg", empty_supplier_master)
    assert answer["exact_matches"] == []
    assert answer["partial_matches"] == []
    assert answer["supplier_comparison"] == []
    assert answer["ranking"] is None


def test_performance_data_is_not_ranked(empty_supplier_master: Path) -> None:
    result = query("Which suppliers have the best OTD performance?", empty_supplier_master)
    assert result["ranking"] is None
    assert not result["exact_matches"] and not result["partial_matches"]
    assert "excluded from active quotation extraction and comparison" in result["explanation"]


def test_named_supplier_comparison_does_not_use_hidden_seed_rows(empty_supplier_master: Path) -> None:
    result = query("Compare Maersk Line and CMA CGM across quotations", empty_supplier_master)
    assert result["supplier_comparison"] == []
    assert result["ranking"] is None


