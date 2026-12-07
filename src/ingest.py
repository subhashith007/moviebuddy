"""Phase 1: Load, validate, clean, and persist the Movie Buddy Excel dataset."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import openpyxl

from src.config import EXCEL_PATH, PROCESSED_DIR

REQUIRED_SHEETS = ("Titles", "Where to watch", "Data dictionary", "Sources and credits")

ACCESS_PRIORITY = {
    "Free": 0,
    "Free with ads": 1,
    "Subscription": 2,
    "Rent": 3,
    "Buy": 4,
}

LIST_FIELDS = (
    "genres",
    "keywords",
    "mood",
    "themes",
    "watch_with",
    "content_notes",
    "streaming_in",
    "director_or_creator",
    "top_cast",
)

INT_FIELDS = ("release_year", "seasons", "episodes", "vote_count")
FLOAT_FIELDS = ("runtime_min", "binge_hours", "rating", "popularity")
BOOL_FIELDS = ("free_to_watch", "has_plot")


def _clean_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def _parse_csv_list(value: Any) -> list[str]:
    text = _clean_str(value)
    if not text:
        return []
    return [item.strip() for item in text.split(",") if item.strip()]


def _to_int(value: Any) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    return int(round(float(value)))


def _to_float(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    return float(value)


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"true", "1", "yes"}


def _clean_certification(value: Any) -> str:
    text = _clean_str(value)
    return text if text else "Unknown"


def _read_sheet_dicts(ws: openpyxl.worksheet.worksheet.Worksheet) -> tuple[list[str], list[dict[str, Any]]]:
    rows_iter = ws.iter_rows(values_only=True)
    try:
        raw_headers = next(rows_iter)
    except StopIteration:
        return [], []
    headers = [str(h).strip() for h in raw_headers if h is not None]
    records: list[dict[str, Any]] = []
    for row in rows_iter:
        if not any(cell is not None and str(cell).strip() != "" for cell in row):
            continue
        records.append({headers[i]: row[i] if i < len(row) else None for i in range(len(headers))})
    return headers, records


def load_and_clean(excel_path: Path = EXCEL_PATH) -> dict[str, Any]:
    """Load all 4 sheets from the Excel workbook, validate invariants, and clean records."""
    if not excel_path.exists():
        raise FileNotFoundError(f"Dataset workbook not found: {excel_path}")

    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    try:
        missing_sheets = [s for s in REQUIRED_SHEETS if s not in wb.sheetnames]
        if missing_sheets:
            raise ValueError(f"Missing required Excel sheets: {missing_sheets}")

        titles_headers, raw_titles = _read_sheet_dicts(wb["Titles"])
        watch_headers, raw_watch = _read_sheet_dicts(wb["Where to watch"])
        _, raw_dict = _read_sheet_dicts(wb["Data dictionary"])
        _, raw_sources = _read_sheet_dicts(wb["Sources and credits"])
    finally:
        wb.close()

    data_dictionary = [
        {
            "sheet": _clean_str(r.get("sheet")),
            "column": _clean_str(r.get("column")),
            "meaning": _clean_str(r.get("meaning")),
            "source": _clean_str(r.get("source")),
            "used_for": _clean_str(r.get("used_for")),
        }
        for r in raw_dict
    ]

    sources_and_credits = [
        {"item": _clean_str(r.get("item")), "credit": _clean_str(r.get("credit"))}
        for r in raw_sources
    ]

    required_title_cols = {
        entry["column"] for entry in data_dictionary if entry["sheet"] == "Titles" and entry["column"]
    }
    required_watch_cols = {
        entry["column"]
        for entry in data_dictionary
        if entry["sheet"] == "Where to watch" and entry["column"]
    }

    missing_title_cols = sorted(required_title_cols - set(titles_headers))
    if missing_title_cols:
        raise ValueError(f"Missing Titles columns required by Data dictionary: {missing_title_cols}")

    missing_watch_cols = sorted(required_watch_cols - set(watch_headers))
    if missing_watch_cols:
        raise ValueError(f"Missing Where to watch columns required by Data dictionary: {missing_watch_cols}")

    # Clean Where to watch rows and group by title_id
    clean_watch_rows: list[dict[str, Any]] = []
    offers_by_title: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for row in raw_watch:
        title_id = _clean_str(row.get("title_id"))
        region = _clean_str(row.get("region"))
        if not title_id:
            raise ValueError("Found Where to watch row with empty title_id")
        if region != "IN":
            raise ValueError(f"Unexpected region {region!r} for {title_id}; expected 'IN'")

        offer = {
            "title_id": title_id,
            "title": _clean_str(row.get("title")),
            "platform": _clean_str(row.get("platform")),
            "platform_group": _clean_str(row.get("platform_group")) or "Other",
            "access_type": _clean_str(row.get("access_type")),
            "region": region,
            "as_of": _clean_str(row.get("as_of")),
        }
        clean_watch_rows.append(offer)
        offers_by_title[title_id].append(
            {
                "platform": offer["platform"],
                "platform_group": offer["platform_group"],
                "access_type": offer["access_type"],
                "region": offer["region"],
                "as_of": offer["as_of"],
            }
        )

    # Sort each title's offers deterministically: Free -> Free with ads -> Subscription -> Rent -> Buy
    for tid, offers in offers_by_title.items():
        offers.sort(
            key=lambda o: (
                ACCESS_PRIORITY.get(o["access_type"] or "", 99),
                o["platform_group"] or "",
                o["platform"] or "",
            )
        )

    # Clean Titles rows
    clean_titles: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for row in raw_titles:
        title_id = _clean_str(row.get("title_id"))
        if not title_id or not (title_id.startswith("m_") or title_id.startswith("tv_")):
            raise ValueError(f"Invalid title_id: {title_id!r}")
        if title_id in seen_ids:
            raise ValueError(f"Duplicate title_id found: {title_id!r}")
        seen_ids.add(title_id)

        cleaned: dict[str, Any] = {
            "title_id": title_id,
            "type": _clean_str(row.get("type")),
            "title": _clean_str(row.get("title")),
            "original_title": _clean_str(row.get("original_title")),
            "language": _clean_str(row.get("language")),
            "industry": _clean_str(row.get("industry")),
            "origin_country": _clean_str(row.get("origin_country")),
            "era": _clean_str(row.get("era")),
            "length_bucket": _clean_str(row.get("length_bucket")),
            "status": _clean_str(row.get("status")),
            "certification_in": _clean_certification(row.get("certification_in")),
            "intensity": _clean_str(row.get("intensity")),
            "hook": _clean_str(row.get("hook")),
            "overview": _clean_str(row.get("overview")),
            "watch_page_url": _clean_str(row.get("watch_page_url")),
            "poster_url": _clean_str(row.get("poster_url")),
            "tmdb_url": _clean_str(row.get("tmdb_url")),
            "imdb_url": _clean_str(row.get("imdb_url")),
            "search_text": _clean_str(row.get("search_text")),
            "data_as_of": _clean_str(row.get("data_as_of")),
        }

        for field in INT_FIELDS:
            cleaned[field] = _to_int(row.get(field))
        for field in FLOAT_FIELDS:
            cleaned[field] = _to_float(row.get(field))
        for field in BOOL_FIELDS:
            cleaned[field] = _to_bool(row.get(field))
        for field in LIST_FIELDS:
            cleaned[field] = _parse_csv_list(row.get(field))

        if not cleaned["has_plot"]:
            raise ValueError(f"Row {title_id} has has_plot=False")
        if not cleaned["search_text"]:
            raise ValueError(f"Row {title_id} has empty search_text")

        title_offers = offers_by_title.get(title_id, [])
        cleaned["where_to_watch"] = title_offers
        cleaned["platform_groups"] = sorted(
            {o["platform_group"] for o in title_offers if o["platform_group"]}
        )
        cleaned["access_types"] = sorted(
            {o["access_type"] for o in title_offers if o["access_type"]},
            key=lambda a: ACCESS_PRIORITY.get(a, 99),
        )
        clean_titles.append(cleaned)

    # Validate referential integrity between Where to watch and Titles
    orphan_watch_ids = set(offers_by_title.keys()) - seen_ids
    if orphan_watch_ids:
        raise ValueError(f"Where to watch has title_ids missing from Titles: {sorted(orphan_watch_ids)[:5]}")

    summary = {
        "titles_count": len(clean_titles),
        "where_to_watch_count": len(clean_watch_rows),
        "data_dictionary_count": len(data_dictionary),
        "sources_and_credits_count": len(sources_and_credits),
        "type_counts": dict(Counter(t["type"] for t in clean_titles)),
        "certification_counts": dict(Counter(t["certification_in"] for t in clean_titles)),
        "language_counts": dict(Counter(t["language"] for t in clean_titles)),
        "platform_group_count": len({o["platform_group"] for o in clean_watch_rows}),
        "access_type_counts": dict(Counter(o["access_type"] for o in clean_watch_rows)),
        "data_dictionary": data_dictionary,
        "sources_and_credits": sources_and_credits,
    }

    return {
        "titles": clean_titles,
        "where_to_watch": clean_watch_rows,
        "summary": summary,
    }


def save_processed_data(
    dataset: dict[str, Any],
    output_dir: Path = PROCESSED_DIR,
) -> dict[str, Path]:
    """Persist cleaned dataset artifacts to data/processed/."""
    output_dir.mkdir(parents=True, exist_ok=True)
    titles_path = output_dir / "titles_clean.json"
    watch_path = output_dir / "where_to_watch_clean.json"
    summary_path = output_dir / "metadata_summary.json"

    titles_path.write_text(json.dumps(dataset["titles"], ensure_ascii=False, indent=2), encoding="utf-8")
    watch_path.write_text(json.dumps(dataset["where_to_watch"], ensure_ascii=False, indent=2), encoding="utf-8")
    summary_path.write_text(json.dumps(dataset["summary"], ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "titles": titles_path,
        "where_to_watch": watch_path,
        "summary": summary_path,
    }


def main() -> None:
    dataset = load_and_clean()
    paths = save_processed_data(dataset)
    summary = dataset["summary"]
    print(f"Titles cleaned: {summary['titles_count']} ({summary['type_counts']})")
    print(f"Where to watch cleaned: {summary['where_to_watch_count']} rows")
    print(f"Data dictionary entries: {summary['data_dictionary_count']}")
    print(f"Sources and credits entries: {summary['sources_and_credits_count']}")
    print(f"Certifications: {summary['certification_counts']}")
    print(f"Saved artifacts: {[str(p) for p in paths.values()]}")


if __name__ == "__main__":
    main()
