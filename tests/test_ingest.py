"""Phase 1 unit tests for Excel ingestion, cleaning, and Data Dictionary invariants."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

from src.config import EXCEL_PATH, PROCESSED_DIR
from src.ingest import load_and_clean, save_processed_data


@pytest.fixture(scope="module")
def cleaned_dataset() -> dict:
    return load_and_clean(EXCEL_PATH)


def test_sheet_counts_and_types(cleaned_dataset: dict) -> None:
    """Verify exact counts across all 4 sheets."""
    summary = cleaned_dataset["summary"]
    assert summary["titles_count"] == 3000
    assert summary["where_to_watch_count"] == 8886
    assert summary["data_dictionary_count"] == 46
    assert summary["sources_and_credits_count"] == 5
    assert summary["type_counts"] == {"Movie": 2477, "Series": 523}
    assert summary["platform_group_count"] == 22


def test_ec001_ec002_certification_cleaning(cleaned_dataset: dict) -> None:
    """EC-001 & EC-002: Empty certifications become 'Unknown' and 'UA ' is trimmed."""
    certs = [t["certification_in"] for t in cleaned_dataset["titles"]]
    assert all(c and c == c.strip() for c in certs)
    assert certs.count("Unknown") == 1226
    assert "UA " not in certs
    assert certs.count("UA") == 541  # 537 + 4 trimmed


def test_ec003_ec004_nullable_numeric_fields(cleaned_dataset: dict) -> None:
    """EC-003 & EC-004: Missing runtime_min and rating remain None (never 0)."""
    titles = cleaned_dataset["titles"]
    null_runtimes = [t for t in titles if t["runtime_min"] is None]
    null_ratings = [t for t in titles if t["rating"] is None]
    assert len(null_runtimes) == 285
    assert len(null_ratings) == 14


def test_ec006_ec007_movie_series_and_where_to_watch_join(cleaned_dataset: dict) -> None:
    """EC-006 & EC-007: Movies lack seasons; Series have seasons; offers join cleanly."""
    titles = cleaned_dataset["titles"]
    movies = [t for t in titles if t["type"] == "Movie"]
    series = [t for t in titles if t["type"] == "Series"]
    assert all(m["seasons"] is None and m["episodes"] is None for m in movies)
    assert all(s["seasons"] is not None and s["episodes"] is not None for s in series)
    assert all(len(t["where_to_watch"]) >= 1 for t in titles)


def test_ec008_missing_sheet_fails_fast(tmp_path: Path) -> None:
    """EC-008: Workbook missing a required sheet raises ValueError."""
    bad_xlsx = tmp_path / "bad.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Titles"
    ws.append(["title_id"])
    wb.save(bad_xlsx)
    with pytest.raises(ValueError, match="Missing required Excel sheets"):
        load_and_clean(bad_xlsx)


def test_save_processed_data_creates_files(cleaned_dataset: dict, tmp_path: Path) -> None:
    """Persist cleaned JSON artifacts cleanly."""
    paths = save_processed_data(cleaned_dataset, output_dir=tmp_path)
    assert paths["titles"].exists()
    assert paths["where_to_watch"].exists()
    assert paths["summary"].exists()
    assert PROCESSED_DIR.exists()
