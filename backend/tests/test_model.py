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

ARTIFACT = ROOT / "backend" / "artifacts" / "AAPL_historicals.json"
REAL_CACHE = Path.home() / ".cache" / "3statement-auto" / "facts_0000320193.json"


def test_load_and_build_model():
    hist = load_historicals(ARTIFACT)
    model = build_model(hist)
    assert model["ticker"] == "AAPL"
    assert model["fiscal_years"] == ["2021", "2022", "2023", "2024", "2025"]
    assert model["checks"]["balance_sheet_check_pass"] is True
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
    assert set(wb.sheetnames) == {"Income Statement", "Balance Sheet", "Cash Flow", "Assumptions", "QC Report"}

    is_sheet = wb["Income Statement"]
    assert is_sheet.cell(row=1, column=2).value == 2021
    assert is_sheet.cell(row=1, column=6).value == 2025
    assert is_sheet.cell(row=4, column=2).value == "=B2-B3"  # Gross Profit formula
    assert is_sheet.cell(row=15, column=2).value == "=B12-B13"  # Net Income formula

    bs_sheet = wb["Balance Sheet"]
    cf_sheet = wb["Cash Flow"]
    assumptions_sheet = wb["Assumptions"]
    qc_sheet = wb["QC Report"]
    assert bs_sheet.cell(row=13, column=2).value == "=B7-B11-B12"
    assert cf_sheet.cell(row=5, column=2).value == "=B3+B4"
    assert assumptions_sheet.cell(row=3, column=2).value == "='Income Statement'!B5"
    assert qc_sheet.cell(row=2, column=2).value == "PASS"


def test_health():
    client = TestClient(app)
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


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
