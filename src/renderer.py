"""Phase 5 (Render): Deterministic FR4 card assembly directly from dataset fields."""

from __future__ import annotations

from typing import Any

from src.config import REQUIRED_FOOTER
from src.ingest import ACCESS_PRIORITY


def _format_runtime(record: dict[str, Any]) -> str:
    if record.get("type") == "Series":
        seasons = record.get("seasons")
        episodes = record.get("episodes")
        parts: list[str] = []
        if seasons is not None:
            parts.append(f"{seasons} season{'s' if seasons != 1 else ''}")
        if episodes is not None:
            parts.append(f"{episodes} ep{'s' if episodes != 1 else ''}")
        if record.get("runtime_min") is not None:
            parts.append(f"{int(round(record['runtime_min']))} min/ep")
        return " · ".join(parts) if parts else "Series"

    rt = record.get("runtime_min")
    if rt is not None:
        return f"{int(round(rt))} min"
    return "Runtime unknown"


def _dedupe_and_sort_offers(offers: list[dict[str, Any]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    cleaned: list[dict[str, str]] = []
    sorted_offers = sorted(
        offers,
        key=lambda o: (
            ACCESS_PRIORITY.get(o.get("access_type") or "", 99),
            o.get("platform_group") or "",
        ),
    )
    for offer in sorted_offers:
        pg = str(offer.get("platform_group") or "Other")
        at = str(offer.get("access_type") or "Unknown")
        key = (pg, at)
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(
            {
                "platform_group": pg,
                "access_type": at,
                "as_of": str(offer.get("as_of") or ""),
            }
        )
    return cleaned


def render_response(
    retrieval_result: dict[str, Any],
    generation_result: dict[str, Any],
) -> dict[str, Any]:
    """Stage 6: Merge verified LLM prose with code-owned dataset facts and receipts."""
    by_id = {rec["title_id"]: rec for rec in retrieval_result.get("results", [])}
    cards: list[dict[str, Any]] = []

    for pick in generation_result.get("picks", []):
        tid = pick["title_id"]
        rec = by_id.get(tid)
        if rec is None:
            continue

        rating = rec.get("rating")
        cards.append(
            {
                "title_id": tid,
                "title": rec.get("title"),
                "original_title": rec.get("original_title"),
                "type": rec.get("type"),
                "release_year": rec.get("release_year"),
                "language": rec.get("language"),
                "runtime_display": _format_runtime(rec),
                "rating_display": f"{rating:.1f} / 10" if rating is not None else "Not rated",
                "certification_in": rec.get("certification_in") or "Unknown",
                "hook": pick["hook"],
                "why_it_matches": pick["why_it_matches"],
                "where_to_watch": _dedupe_and_sort_offers(rec.get("where_to_watch", [])),
                "tmdb_url": rec.get("tmdb_url"),
                "watch_page_url": rec.get("watch_page_url"),
                "poster_url": rec.get("poster_url"),
                "similarity_score": rec.get("similarity_score"),
            }
        )

    return {
        "status": generation_result.get("status", retrieval_result.get("status", "ok")),
        "message": generation_result.get("message", retrieval_result.get("message", "")),
        "generation_source": generation_result.get("generation_source", "deterministic"),
        "cards": cards,
        "relaxations": retrieval_result.get("relaxations", []),
        "footer": REQUIRED_FOOTER,
    }
