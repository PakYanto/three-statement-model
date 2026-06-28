"""Tests for three-statement model builder, export, and FastAPI endpoints."""
from __future__ import annotations

import sys
from pathlib import Path

import openpyxl
import pytest
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.lib.export import export_model
from backend.lib.three_statement import build_model, load_historicals
import backend.main as main
from backend.main import app

ARTIFACT = ROOT / "backend" / "tests" / "fixtures" / "AAPL_historicals.json"
REAL_CACHE = Path.home() / ".cache" / "3statement-auto" / "facts_0000320193.json"


def test_load_and_build_model():
    hist = load_historicals(ARTIFACT)
    model = build_model(hist)
    assert model["ticker"] == "AAPL"
    assert model["fiscal_years"] == ["2021", "2022", "2023", "2024", "2025"]
    assert model["checks"]["balance_sheet_check_pass"] is True
    assert model["quality"]["calculation_integrity"] == "pass"
    assert model["quality"]["decision_readiness"] == "screen-grade"
    assert "source_basis" in model
    assert "data_availability" in model
    assert "investor_metrics" in model
    for year in model["fiscal_years"]:
        assert abs(model["balance_sheet"][year]["check"]) < 1.0
        assert "cash_reconciliation" in model["cash_flow"][year]
    assert model["checks"]["cash_reconciliation_pass"] is True


def test_income_statement_links_to_net_income():
    hist = load_historicals(ARTIFACT)
    model = build_model(hist)
    for year in model["fiscal_years"]:
        is_ = model["income_statement"][year]
        assert is_["gross_profit"] == is_["revenue"] - is_["cogs"]
        assert is_["ebt"] == is_["operating_income"] - is_["interest_expense"]


def test_balance_sheet_links_assets_and_equity():
    hist = load_historicals(ARTIFACT)
    model = build_model(hist)
    for year in model["fiscal_years"]:
        bs = model["balance_sheet"][year]
        assert bs["check"] == bs["total_assets"] - bs["total_liab"] - bs["equity"]


def test_cash_flow_reconciliation():
    hist = load_historicals(ARTIFACT)
    model = build_model(hist)
    for year in model["fiscal_years"]:
        cf = model["cash_flow"][year]
        assert cf["change_in_cash"] == cf["ocf"] + cf["icf"] + cf["fcf_financing"] + cf["fx_effect"]
        assert cf["free_cash_flow"] == cf["ocf"] + cf["capex"]


def test_export_model(tmp_path):
    hist = load_historicals(ARTIFACT)
    model = build_model(hist)
    xlsx_path = tmp_path / "model.xlsx"
    export_model(model, xlsx_path)
    assert xlsx_path.exists()

    wb = openpyxl.load_workbook(xlsx_path, data_only=False)
    assert set(wb.sheetnames) == {
        "Cover",
        "Income Statement",
        "Balance Sheet",
        "Cash Flow",
        "Assumptions",
        "QC Report",
        "Issue Log",
        "Reconciliation Bridge",
        "Source Gaps",
        "Model Checks",
        "Sources",
    }
    assert wb.sheetnames[0] == "Cover"

    is_sheet = wb["Income Statement"]
    assert is_sheet.cell(row=1, column=2).value == 2021
    assert is_sheet.cell(row=1, column=6).value == 2025
    assert is_sheet.cell(row=4, column=2).value == "=B2-B3"  # Gross Profit formula
    assert is_sheet.cell(row=15, column=2).value == "=B12-B13"  # Net Income formula

    bs_sheet = wb["Balance Sheet"]
    cf_sheet = wb["Cash Flow"]
    assumptions_sheet = wb["Assumptions"]
    qc_sheet = wb["QC Report"]
    cover_sheet = wb["Cover"]
    sources_sheet = wb["Sources"]
    assert bs_sheet.cell(row=13, column=2).value == "=B7-B11-B12"
    assert cf_sheet.cell(row=5, column=2).value == "=B3+B4"
    assert assumptions_sheet.cell(row=3, column=2).value == "='Income Statement'!B5"
    assert qc_sheet.cell(row=2, column=2).value == "PASS"
    assert cover_sheet.cell(row=12, column=2).value == "pass"
    assert cover_sheet.cell(row=13, column=2).value == "screen-grade"
    assert wb["Model Checks"].cell(row=2, column=2).value == "pass"
    assert wb["Reconciliation Bridge"].cell(row=1, column=1).value == "Balance Sheet Identity"
    assert wb["Source Gaps"].cell(row=1, column=1).value == "Line Item"
    assert sources_sheet.cell(row=1, column=1).value == "Line Item"


def test_critical_check_failures_become_diagnostic_status():
    hist = load_historicals(ARTIFACT)
    hist["line_items"]["total_assets"]["2025"] = hist["line_items"]["total_assets"]["2025"] + 100_000_000
    model = build_model(hist)

    assert model["checks"]["balance_sheet_check_pass"] is False
    assert model["checks"]["calculation_integrity"] == "fail"
    assert model["quality"]["decision_readiness"] == "not ready"
    assert model["quality"]["model_status"] == "completed_with_critical_issues"
    assert model["quality"]["use_case"] == "Diagnostic only"
    assert model["checks"]["critical_issue_count"] >= 1
    assert model["checks"]["largest_unreconciled_difference"]["check"] == "balance_sheet_identity"
    assert "balance_sheet_identity" in model["checks"]["reconciliation_bridge"]


def test_missing_ppe_is_source_gap_not_crash():
    hist = load_historicals(ARTIFACT)
    hist["line_items"].pop("ppe_net", None)
    model = build_model(hist)

    ppe_gaps = [gap for gap in model["source_gaps"] if gap.get("line_item") == "ppe_net"]
    assert ppe_gaps
    assert ppe_gaps[0]["evidence_label"] == "missing_required_source"
    assert model["quality"]["calculation_integrity"] in {"pass", "fail"}


def test_health():
    client = TestClient(app)
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_model_version_assumption_and_recalculate_endpoints(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "ARTIFACTS", tmp_path / "artifacts")
    store = main.JobStore(tmp_path / "artifacts" / "jobs.sqlite3")
    monkeypatch.setattr(main, "JOB_STORE", store)

    hist = load_historicals(ARTIFACT)

    async def fake_build(ticker: str, years: int = 5):
        return build_model(hist, ticker=ticker)

    monkeypatch.setattr(main, "build_model_for_ticker", fake_build)
    client = TestClient(app)
    response = client.post("/api/models/build", json={"ticker": "AAPL", "years": 5})
    assert response.status_code == 200
    job_id = response.json()["job_id"]

    summary = client.get(f"/models/{job_id}/summary")
    assert summary.status_code == 200
    assert summary.json()["version_label"] == "base_model"
    assert summary.json()["status"] == "Ready for screen"

    assumptions = client.get(f"/models/{job_id}/assumptions")
    assert assumptions.status_code == 200
    payload = assumptions.json()["assumptions"]
    payload["revenue_growth"] = 0.12
    payload["operating_margin"] = 0.30

    saved = client.post(f"/models/{job_id}/assumptions", json=payload)
    assert saved.status_code == 200
    assert saved.json()["assumptions"]["revenue_growth"] == 0.12

    recalculated = client.post(f"/models/{job_id}/recalculate", json=payload)
    assert recalculated.status_code == 200
    adjusted = recalculated.json()
    assert adjusted["version_label"] == "user_adjusted_v1"
    assert adjusted["summary"]["forecast"]["historical_actuals_locked"] is True
    assert adjusted["summary"]["assumptions"]["revenue_growth"] == 0.12

    versions = client.get(f"/models/{job_id}/versions")
    assert versions.status_code == 200
    labels = [item["version_label"] for item in versions.json()["versions"]]
    assert labels == ["base_model", "user_adjusted_v1"]

    download = client.get(f"/api/models/{job_id}/download?version=user_adjusted_v1")
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.mark.skipif(
    not REAL_CACHE.exists(),
    reason="real AAPL EDGAR cache not present",
)
def test_build_aapl_endpoint(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "ARTIFACTS", tmp_path / "artifacts")
    client = TestClient(app)

    r = client.post("/api/models/build", json={"ticker": "AAPL", "years": 5})
    assert r.status_code == 200
    data = r.json()
    assert data["ticker"] == "AAPL"
    assert data["years"] == 5
    assert data["status"] == "completed"
    assert data["checks"]["balance_sheet_check_pass"] is True
    assert data["checks"]["cash_reconciliation_pass"] is True

    job_id = data["job_id"]
    job_dir = tmp_path / "artifacts" / job_id
    assert (job_dir / "model.json").exists()
    assert (job_dir / "model.xlsx").exists()

    # GET model JSON
    r2 = client.get(f"/api/models/{job_id}")
    assert r2.status_code == 200
    model = r2.json()
    assert model["ticker"] == "AAPL"
    assert model["fiscal_years"] == ["2021", "2022", "2023", "2024", "2025"]

    # Download XLSX
    r3 = client.get(f"/api/models/{job_id}/download")
    assert r3.status_code == 200
    assert (
        r3.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


