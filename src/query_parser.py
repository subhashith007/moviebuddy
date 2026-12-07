"""Phase 4 (Understand): Deterministic no-LLM query parser for FR2 filters and FR3 vibe."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

SUPPORTED_LANGUAGES = (
    "English",
    "Hindi",
    "Tamil",
    "Telugu",
    "Malayalam",
    "Kannada",
    "Korean",
    "Japanese",
    "Spanish",
    "French",
)

UNSUPPORTED_LANGUAGES = (
    "Bengali",
    "Marathi",
    "Punjabi",
    "Gujarati",
    "Odia",
    "Assamese",
    "Urdu",
    "German",
    "Italian",
    "Chinese",
    "Mandarin",
)

GENRE_ALIASES: dict[str, str] = {
    "thriller": "Thriller",
    "thrillers": "Thriller",
    "horror": "Horror",
    "sci-fi": "Science Fiction",
    "scifi": "Science Fiction",
    "science fiction": "Science Fiction",
    "animated": "Animation",
    "animation": "Animation",
    "comedy": "Comedy",
    "comedies": "Comedy",
    "romantic": "Romance",
    "romance": "Romance",
    "drama": "Drama",
    "action": "Action",
    "mystery": "Mystery",
    "crime": "Crime",
    "documentary": "Documentary",
    "family": "Family",
    "adventure": "Adventure",
    "fantasy": "Fantasy",
}

PLATFORM_ALIASES: dict[str, list[str]] = {
    "netflix": ["Netflix"],
    "jiohotstar": ["JioHotstar"],
    "hotstar": ["JioHotstar"],
    "disney+ hotstar": ["JioHotstar"],
    "amazon prime video": ["Amazon Prime Video"],
    "prime video": ["Amazon Prime Video", "Prime Video add on"],
    "prime": ["Amazon Prime Video", "Prime Video add on"],
    "zee5": ["ZEE5"],
    "sonyliv": ["SonyLIV"],
    "sony liv": ["SonyLIV"],
    "sun nxt": ["Sun NXT"],
    "mx player": ["MX Player"],
    "aha": ["aha"],
    "youtube": ["YouTube"],
    "apple tv": ["Apple TV", "Apple TV add on"],
    "manoramamax": ["ManoramaMAX"],
    "crunchyroll": ["Crunchyroll"],
    "mubi": ["MUBI"],
    "lionsgate": ["Lionsgate Play"],
    "shemaroome": ["ShemarooMe"],
    "hungama": ["Hungama Play"],
    "vi movies": ["Vi Movies and TV"],
}


@dataclass
class ParsedQuery:
    """Structured filters and semantic vibe extracted from a user request."""

    raw_query: str
    vibe_query: str
    more_like_title: str | None = None
    languages: list[str] = field(default_factory=list)
    unsupported_languages: list[str] = field(default_factory=list)
    media_type: str | None = None
    era: str | None = None
    year_lt: int | None = None
    year_gt: int | None = None
    year_eq: int | None = None
    max_runtime_min: float | None = None
    short_series: bool = False
    free_only: bool = False
    subscription_only: bool = False
    platform_groups: list[str] = field(default_factory=list)
    certification: str | None = None
    intensity: str | None = None
    watch_with: str | None = None
    exclude_content_notes: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)
    for_adults: bool = False

    def active_filter_labels(self) -> list[str]:
        """Return human-readable names of active hard constraints for FR5 reporting."""
        labels: list[str] = []
        if self.languages:
            labels.append(f"language ({', '.join(self.languages)})")
        if self.media_type:
            labels.append(f"type ({self.media_type})")
        if self.era:
            labels.append(f"era ({self.era})")
        if self.year_lt is not None:
            labels.append(f"before {self.year_lt}")
        if self.year_gt is not None:
            labels.append(f"after {self.year_gt}")
        if self.year_eq is not None:
            labels.append(f"year {self.year_eq}")
        if self.max_runtime_min is not None:
            labels.append(f"under {int(self.max_runtime_min)} min")
        if self.short_series:
            labels.append("short binge series")
        if self.free_only:
            labels.append("free to watch")
        if self.subscription_only:
            labels.append("subscription only")
        if self.platform_groups:
            labels.append(f"platform ({', '.join(self.platform_groups)})")
        if self.certification:
            labels.append(f"certificate {self.certification}")
        if self.intensity:
            labels.append(f"intensity ({self.intensity})")
        if self.watch_with:
            labels.append(f"watch with {self.watch_with}")
        if self.exclude_content_notes:
            labels.append(f"exclude ({', '.join(self.exclude_content_notes)})")
        if self.genres:
            labels.append(f"genre ({', '.join(self.genres)})")
        if self.for_adults:
            labels.append("adults only (A)")
        return labels


def _extract_more_like_title(text: str) -> str | None:
    """Extract anchor title from 'more like <title>' or 'something like <title>'."""
    match = re.search(
        r"(?:more\s+like|something\s+like|similar\s+to)\s+(.+)",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    tail = match.group(1).strip()
    # Trim trailing filter clauses like ", but in Kannada" or ", under 100 minutes"
    tail = re.split(
        r",|\bbut\b|\bin\s+(?:english|hindi|tamil|telugu|malayalam|kannada|korean|japanese|spanish|french)\b|\bunder\s+\d+",
        tail,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    return tail.strip(" .?!\"'")


def parse_query(query: str) -> ParsedQuery:
    """Deterministically parse plain-language query into structured filters and vibe."""
    raw = query.strip()
    lower = raw.lower()

    more_like_title = _extract_more_like_title(raw)

    languages = [lang for lang in SUPPORTED_LANGUAGES if re.search(rf"\b{re.escape(lang.lower())}\b", lower)]
    unsupported_languages = [
        lang for lang in UNSUPPORTED_LANGUAGES if re.search(rf"\b{re.escape(lang.lower())}\b", lower)
    ]

    media_type: str | None = None
    if re.search(r"\b(?:series|show|shows|tv\s+show|binge)\b", lower):
        media_type = "Series"
    elif re.search(r"\b(?:movie|movies|film|films)\b", lower):
        media_type = "Movie"

    era: str | None = None
    year_lt: int | None = None
    year_gt: int | None = None
    year_eq: int | None = None

    if m := re.search(r"\b(?:before|pre[-\s]?)\s*(\d{4})\b", lower):
        year_lt = int(m.group(1))
    elif m := re.search(r"\b(?:after|post[-\s]?|since)\s*(\d{4})\b", lower):
        year_gt = int(m.group(1))
    elif m := re.search(r"\b(19\d0|20\d0)s\b", lower):
        era = f"{m.group(1)}s"
    elif m := re.search(r"\bfrom\s+(\d{4})\b", lower):
        year_eq = int(m.group(1))

    max_runtime_min: float | None = None
    if m := re.search(r"\bunder\s+(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)\b", lower):
        max_runtime_min = float(m.group(1)) * 60.0
    elif m := re.search(r"\bunder\s+(\d+(?:\.\d+)?)\s*(?:minutes?|mins?|m)\b", lower):
        max_runtime_min = float(m.group(1))

    short_series = bool(
        media_type == "Series"
        and re.search(r"\b(?:short|binge|weekend|mini[-\s]?series)\b", lower)
    )

    free_only = bool(re.search(r"\bfree(?:\s+to\s+watch)?\b", lower))
    subscription_only = bool(re.search(r"\bsubscription(?:\s+platform)?\s+only\b", lower))

    platform_groups: list[str] = []
    for alias, mapped in PLATFORM_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", lower):
            for pg in mapped:
                if pg not in platform_groups:
                    platform_groups.append(pg)

    certification: str | None = None
    if re.search(r"\b(?:certificate|cert|rated)\s+u/a\b", lower):
        certification = "UA"
    elif re.search(r"\b(?:certificate|cert|rated)\s+u\b", lower):
        certification = "U"
    elif re.search(r"\b(?:certificate|cert|rated)\s+a\b", lower):
        certification = "A"

    intensity: str | None = None
    if re.search(r"\blight\b", lower):
        intensity = "Light"
    elif re.search(r"\b(?:intense|heavy|dark)\b", lower):
        intensity = "Heavy"

    watch_with: str | None = None
    if re.search(r"\b(?:parents|family|mom|dad)\b", lower):
        watch_with = "Family"
    elif re.search(r"\bfriends\b", lower) and re.search(r"\bwith\s+(?:my\s+)?friends\b", lower):
        watch_with = "Friends"
    elif re.search(r"\bdate\b", lower):
        watch_with = "Date"

    exclude_content_notes: list[str] = []
    if re.search(r"\b(?:nothing\s+too\s+violent|no\s+violence|not\s+violent|non[-\s]?violent)\b", lower):
        exclude_content_notes.extend(["Violence", "Gore"])
    if re.search(r"\bno\s+gore\b", lower) and "Gore" not in exclude_content_notes:
        exclude_content_notes.append("Gore")
    if re.search(r"\bno\s+drugs\b", lower):
        exclude_content_notes.append("Drugs")
    if re.search(r"\bno\s+sexual\b", lower):
        exclude_content_notes.append("Sexual content")

    genres: list[str] = []
    for kw, genre in GENRE_ALIASES.items():
        # Avoid treating "watch with my family" as requiring the "Family" genre tag
        if kw == "family" and watch_with == "Family":
            continue
        if re.search(rf"\b{re.escape(kw)}\b", lower) and genre not in genres:
            genres.append(genre)

    for_adults = bool(re.search(r"\bfor\s+adults\b", lower))

    return ParsedQuery(
        raw_query=raw,
        vibe_query=raw,
        more_like_title=more_like_title,
        languages=languages,
        unsupported_languages=unsupported_languages,
        media_type=media_type,
        era=era,
        year_lt=year_lt,
        year_gt=year_gt,
        year_eq=year_eq,
        max_runtime_min=max_runtime_min,
        short_series=short_series,
        free_only=free_only,
        subscription_only=subscription_only,
        platform_groups=platform_groups,
        certification=certification,
        intensity=intensity,
        watch_with=watch_with,
        exclude_content_notes=exclude_content_notes,
        genres=genres,
        for_adults=for_adults,
    )
