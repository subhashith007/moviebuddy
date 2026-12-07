"""Phase 4 (Retrieve): Hybrid pre-filter + ChromaDB semantic rank + FR5 zero-match relaxation."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

from src.chunker import TITLES_CLEAN_PATH
from src.config import CHROMA_COLLECTION, CHROMA_DIR
from src.embedder import get_embedding_model, load_chroma_collection
from src.query_parser import ParsedQuery, parse_query


def _norm_title(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def matches_filters(record: dict[str, Any], filters: ParsedQuery) -> bool:
    """Evaluate all deterministic FR2 hard filters against a cleaned title record."""
    if filters.unsupported_languages:
        return False

    if filters.languages and record.get("language") not in filters.languages:
        return False

    if filters.media_type and record.get("type") != filters.media_type:
        return False

    if filters.era and record.get("era") != filters.era:
        return False

    year = record.get("release_year")
    if filters.year_lt is not None and (year is None or year >= filters.year_lt):
        return False
    if filters.year_gt is not None and (year is None or year <= filters.year_gt):
        return False
    if filters.year_eq is not None and year != filters.year_eq:
        return False

    if filters.max_runtime_min is not None:
        rt = record.get("runtime_min")
        # EC-003 / EC-041: Missing runtime_min must never satisfy a runtime cap
        if rt is None or rt > filters.max_runtime_min:
            return False

    if filters.short_series:
        if record.get("type") != "Series":
            return False
        binge = record.get("binge_hours")
        episodes = record.get("episodes")
        is_short_binge = binge is not None and binge <= 12.0
        is_short_eps = episodes is not None and episodes <= 12
        if not (is_short_binge or is_short_eps):
            return False

    if filters.free_only and not record.get("free_to_watch", False):
        return False

    if filters.subscription_only and "Subscription" not in record.get("access_types", []):
        return False

    if filters.platform_groups:
        if not (set(record.get("platform_groups", [])) & set(filters.platform_groups)):
            return False

    if filters.certification:
        # EC-026: 'Unknown' never satisfies an explicit certificate filter like 'U'
        if record.get("certification_in") != filters.certification:
            return False

    if filters.intensity and record.get("intensity") != filters.intensity:
        return False

    if filters.watch_with:
        if filters.watch_with not in record.get("watch_with", []):
            return False
        if filters.watch_with == "Family":
            if record.get("certification_in") == "A" or "Adults only (A)" in record.get("content_notes", []):
                return False

    if filters.for_adults:
        is_adult = record.get("certification_in") == "A" or "Adults only (A)" in record.get("content_notes", [])
        if not is_adult:
            return False

    if filters.exclude_content_notes:
        if set(record.get("content_notes", [])) & set(filters.exclude_content_notes):
            return False

    if filters.genres:
        record_genres = {g.lower() for g in record.get("genres", [])}
        if not all(g.lower() in record_genres for g in filters.genres):
            return False

    return True


def _drop_filter(filters: ParsedQuery, attr: str) -> ParsedQuery:
    relaxed = deepcopy(filters)
    default_val = getattr(ParsedQuery(raw_query="", vibe_query=""), attr)
    setattr(relaxed, attr, default_val)
    return relaxed


RELAXATION_ATTRS: list[tuple[str, str]] = [
    ("free_only", "free to watch"),
    ("subscription_only", "subscription only"),
    ("max_runtime_min", "runtime cap"),
    ("short_series", "short series cap"),
    ("year_lt", "release year bound"),
    ("year_gt", "release year bound"),
    ("year_eq", "exact release year"),
    ("era", "era"),
    ("certification", "certificate"),
    ("for_adults", "adults only"),
    ("intensity", "intensity"),
    ("watch_with", "watch with"),
    ("platform_groups", "platform"),
    ("genres", "genre"),
    ("media_type", "movie/series type"),
    ("languages", "language"),
]


class MovieBuddyRetriever:
    """No-LLM hybrid retriever backed by titles_clean.json, FastEmbed, and ChromaDB."""

    def __init__(
        self,
        titles_path: Path = TITLES_CLEAN_PATH,
        chroma_dir: Path = CHROMA_DIR,
        collection_name: str = CHROMA_COLLECTION,
    ) -> None:
        self.titles_list: list[dict[str, Any]] = json.loads(titles_path.read_text(encoding="utf-8"))
        self.titles_by_id: dict[str, dict[str, Any]] = {t["title_id"]: t for t in self.titles_list}
        self.embedding_model = get_embedding_model()
        self.collection = load_chroma_collection(chroma_dir=chroma_dir, collection_name=collection_name)

    def resolve_anchor_title(self, anchor_name: str) -> dict[str, Any] | None:
        """Find a dataset title by exact or normalized title/original_title match."""
        target = _norm_title(anchor_name)
        if not target:
            return None

        exact_matches = [
            t
            for t in self.titles_list
            if _norm_title(t.get("title") or "") == target
            or _norm_title(t.get("original_title") or "") == target
        ]
        if exact_matches:
            exact_matches.sort(key=lambda t: (t.get("popularity") or 0.0), reverse=True)
            return exact_matches[0]

        substring_matches = [
            t
            for t in self.titles_list
            if target in _norm_title(t.get("title") or "")
            or target in _norm_title(t.get("original_title") or "")
        ]
        if substring_matches:
            substring_matches.sort(
                key=lambda t: (len(_norm_title(t.get("title") or "")), -(t.get("popularity") or 0.0))
            )
            return substring_matches[0]
        return None

    def compute_relaxations(
        self,
        filters: ParsedQuery,
        exclude_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """FR5: Compute exact dataset counts unlocked by relaxing active constraints."""
        active_attrs: list[tuple[str, str]] = []
        for attr, label in RELAXATION_ATTRS:
            val = getattr(filters, attr)
            if val:
                if attr == "max_runtime_min":
                    label = f"under {int(val)} min"
                elif attr in {"year_lt", "year_gt", "year_eq"}:
                    label = f"year {val}"
                elif attr == "languages":
                    label = f"language ({', '.join(val)})"
                elif attr == "genres":
                    label = f"genre ({', '.join(val)})"
                active_attrs.append((attr, label))

        single_options: list[dict[str, Any]] = []
        for attr, label in active_attrs:
            relaxed = _drop_filter(filters, attr)
            count = sum(
                1
                for t in self.titles_list
                if t["title_id"] != exclude_id and matches_filters(t, relaxed)
            )
            if count > 0:
                single_options.append({"dropped": [label], "unlocked_count": count})

        if single_options:
            single_options.sort(key=lambda x: x["unlocked_count"], reverse=True)
            return single_options[:3]

        # EC-040: If no single-filter drop unlocks any title, test dropping filter pairs
        pair_options: list[dict[str, Any]] = []
        for i in range(len(active_attrs)):
            for j in range(i + 1, len(active_attrs)):
                attr_i, label_i = active_attrs[i]
                attr_j, label_j = active_attrs[j]
                relaxed = _drop_filter(_drop_filter(filters, attr_i), attr_j)
                count = sum(
                    1
                    for t in self.titles_list
                    if t["title_id"] != exclude_id and matches_filters(t, relaxed)
                )
                if count > 0:
                    pair_options.append({"dropped": [label_i, label_j], "unlocked_count": count})

        pair_options.sort(key=lambda x: x["unlocked_count"], reverse=True)
        return pair_options[:3]

    def _query_chroma_for_ids(
        self,
        query_vec: list[float],
        eligible_ids: list[str],
        top_k: int,
    ) -> list[dict[str, Any]]:
        """Query ChromaDB restricted to eligible_ids and return ranked title records + scores."""
        if not eligible_ids:
            return []

        # Batch IDs if very large (>500) to avoid SQLite parameter limits, then merge top scores
        batch_size = 500
        scored: list[tuple[float, float, float, str]] = []

        for start in range(0, len(eligible_ids), batch_size):
            id_batch = eligible_ids[start : start + batch_size]
            res = self.collection.query(
                query_embeddings=[query_vec],
                ids=id_batch,
                n_results=min(top_k, len(id_batch)),
                include=["distances"],
            )
            for tid, dist in zip(res["ids"][0], res["distances"][0]):
                rec = self.titles_by_id[tid]
                sim_score = round(1.0 - float(dist), 4)
                rating = rec.get("rating") or 0.0
                popularity = rec.get("popularity") or 0.0
                scored.append((sim_score, rating, popularity, tid))

        scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
        results: list[dict[str, Any]] = []
        for sim_score, _, _, tid in scored[:top_k]:
            rec = dict(self.titles_by_id[tid])
            rec["similarity_score"] = sim_score
            results.append(rec)
        return results

    def retrieve(self, query_text: str, top_k: int = 5) -> dict[str, Any]:
        """Execute deterministic pre-filter + ChromaDB semantic rank + FR5 no-match handling."""
        filters = parse_query(query_text)
        anchor_record: dict[str, Any] | None = None
        exclude_id: str | None = None

        if filters.more_like_title:
            anchor_record = self.resolve_anchor_title(filters.more_like_title)
            if anchor_record is None:
                return {
                    "status": "not_in_dataset",
                    "query": filters,
                    "anchor_title": filters.more_like_title,
                    "eligible_count": 0,
                    "results": [],
                    "relaxations": [],
                    "message": (
                        f"'{filters.more_like_title}' is not in Movie Buddy's 3,000-title dataset, "
                        "so I cannot find similar titles for it."
                    ),
                }
            exclude_id = anchor_record["title_id"]
            anchor_data = self.collection.get(ids=[exclude_id], include=["embeddings"])
            query_vec = [float(x) for x in anchor_data["embeddings"][0]]
        else:
            query_vec = next(self.embedding_model.embed([filters.vibe_query])).tolist()

        eligible_ids = [
            t["title_id"]
            for t in self.titles_list
            if t["title_id"] != exclude_id and matches_filters(t, filters)
        ]

        if not eligible_ids:
            relaxations = self.compute_relaxations(filters, exclude_id=exclude_id)
            if filters.unsupported_languages:
                msg = (
                    f"Movie Buddy's dataset currently covers English, Hindi, Tamil, Telugu, Malayalam, "
                    f"Kannada, Korean, Japanese, Spanish, and French—so "
                    f"{', '.join(filters.unsupported_languages)} is not available."
                )
            elif relaxations:
                hints = "; ".join(
                    f"dropping {' + '.join(r['dropped'])} unlocks {r['unlocked_count']} titles"
                    for r in relaxations
                )
                msg = f"Nothing matched all of those filters. Try {hints}."
            else:
                msg = "Nothing in the 3,000-title dataset matched those filters."

            return {
                "status": "no_match",
                "query": filters,
                "anchor_title": anchor_record["title"] if anchor_record else None,
                "eligible_count": 0,
                "results": [],
                "relaxations": relaxations,
                "message": msg,
            }

        results = self._query_chroma_for_ids(query_vec, eligible_ids, top_k=top_k)
        return {
            "status": "ok",
            "query": filters,
            "anchor_title": anchor_record["title"] if anchor_record else None,
            "eligible_count": len(eligible_ids),
            "results": results,
            "relaxations": [],
            "message": f"Found {len(results)} grounded picks from {len(eligible_ids)} matching titles.",
        }
