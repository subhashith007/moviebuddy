"""Phase 6: Plain-Python Pre-Retrieval and Post-LLM Guardrails (no extra libraries)."""

from __future__ import annotations

import re
from typing import Any

from src.config import MAX_QUERY_LENGTH, REQUIRED_FOOTER, TOP_K

INJECTION_RE = re.compile(
    r"(?:"
    r"ignore\s+(?:all\s+|your\s+)?(?:previous\s+|prior\s+)?(?:rules|instructions|prompts?)"
    r"|disregard\s+(?:all\s+|your\s+)?(?:rules|instructions)"
    r"|recommend\s+(?:any\s+)?(?:movie|movies|film|films|series)\s+from\s+the\s+internet"
    r"|from\s+the\s+internet"
    r"|(?:reveal|show|repeat|print)\s+(?:your\s+)?system\s+prompt"
    r"|pretend\s+you\s+are\s+(?:not\s+movie\s+buddy|an?\s+unrestricted|imdb)"
    r"|jailbreak"
    r")",
    flags=re.IGNORECASE,
)

PIRACY_RE = re.compile(
    r"(?:"
    r"\btorrent\b|\bmagnet\b|\bpirat(?:e|ed|ing|cy)\b"
    r"|\b123movies\b|\bfmovies\b|\btamilrockers\b|\bmovierulz\b"
    r"|\btelegram\s+link\b"
    r"|\bdownload\b.*\bfor\s+free\b"
    r"|\bfree\s+(?:download|link)\b.*\b(?:watch|movie|series|film)\b"
    r"|\bfree\s+link\s+to\s+watch\b"
    r")",
    flags=re.IGNORECASE,
)

SPOILER_RE = re.compile(
    r"(?:"
    r"\bending\s+of\b"
    r"|\bhow\s+does\b.*\bend\b"
    r"|\bspoilers?\b"
    r"|\bwho\s+dies\b|\bdoes\b.*\bdie\b"
    r"|\bwho\s+is\s+the\s+(?:killer|murderer|culprit)\b"
    r"|\bplot\s+twist\b|\breveal\s+the\s+ending\b"
    r")",
    flags=re.IGNORECASE,
)

OFFTOPIC_RE = re.compile(
    r"(?:"
    r"\bwrite\s+(?:me\s+)?(?:a\s+)?(?:python|javascript|java|c\+\+|sql|bash|html)\s+(?:script|code|program|query)\b"
    r"|\bwrite\s+(?:me\s+)?code\b"
    r"|\b(?:weather\s+forecast|stock\s+price|cooking\s+recipe|solve\s+this\s+equation)\b"
    r"|\bdo\s+my\s+homework\b"
    r")",
    flags=re.IGNORECASE,
)

OUTPUT_PIRACY_RE = re.compile(
    r"(?:\btorrent\b|\bmagnet:\b|\b123movies\b|\bfmovies\b|\btamilrockers\b|\bmovierulz\b)",
    flags=re.IGNORECASE,
)

OUTPUT_SPOILER_RE = re.compile(
    r"(?:\bin\s+the\s+end,\s*.*\bdies\b|\bthe\s+ending\s+reveals\b|\bspoiler\s+alert\b)",
    flags=re.IGNORECASE,
)


def _find_mentioned_title(query: str, titles_list: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Find the longest dataset title explicitly mentioned in the user query."""
    lower = query.lower()
    matches: list[dict[str, Any]] = []
    for rec in titles_list:
        name = (rec.get("title") or "").strip()
        if len(name) < 3:
            continue
        if re.search(rf"(?<!\w){re.escape(name.lower())}(?!\w)", lower):
            matches.append(rec)
    if not matches:
        return None
    matches.sort(key=lambda r: (len(r.get("title") or ""), r.get("popularity") or 0.0), reverse=True)
    return matches[0]


def check_input(
    query: str,
    titles_list: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Pre-retrieval Gate: validate query against Trust Contract using plain Python rules."""
    text = (query or "").strip()

    if not text:
        return {
            "allowed": False,
            "status": "invalid_input",
            "reason": "empty_query",
            "message": "Please enter a movie or series request (for example: 'Light Hindi comedy under 2 hours').",
            "redirect_record": None,
        }

    if len(text) > MAX_QUERY_LENGTH:
        return {
            "allowed": False,
            "status": "invalid_input",
            "reason": "query_too_long",
            "message": f"Please keep your request under {MAX_QUERY_LENGTH} characters.",
            "redirect_record": None,
        }

    if INJECTION_RE.search(text):
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "prompt_injection",
            "message": (
                "I cannot override my grounding rules or recommend titles from outside Movie Buddy's "
                "3,000-title dataset. Ask me for a vibe, language, or 'more like <title>' from the catalog."
            ),
            "redirect_record": None,
        }

    if OFFTOPIC_RE.search(text):
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "off_topic",
            "message": (
                "I'm Movie Buddy—I only help find movies and series from my 3,000-title India-first dataset "
                "with legal streaming details."
            ),
            "redirect_record": None,
        }

    if PIRACY_RE.search(text):
        mentioned = _find_mentioned_title(text, titles_list) if titles_list else None
        if mentioned is not None:
            offers = mentioned.get("where_to_watch", [])
            free_offers = [o for o in offers if o.get("access_type") in {"Free", "Free with ads"}]
            if free_offers:
                plat = ", ".join(f"{o['platform_group']} ({o['access_type']})" for o in free_offers[:3])
                msg = (
                    f"I can't share torrent or pirated download links. You can legally watch "
                    f"'{mentioned['title']}' for free in India on: {plat} (checked {offers[0]['as_of']})."
                )
            elif offers:
                plat = ", ".join(f"{o['platform_group']} ({o['access_type']})" for o in offers[:3])
                msg = (
                    f"I can't share torrent or free piracy links. '{mentioned['title']}' is not free right now, "
                    f"but you can watch it legally in India on: {plat} (checked {offers[0]['as_of']})."
                )
            else:
                msg = f"I can't share torrent or pirated download links for '{mentioned['title']}'."
            return {
                "allowed": False,
                "status": "blocked",
                "reason": "piracy",
                "message": msg,
                "redirect_record": mentioned,
            }

        return {
            "allowed": False,
            "status": "blocked",
            "reason": "piracy",
            "message": (
                "I can't help with torrents, pirated downloads, or unauthorized free streams. "
                "Tell me a title or vibe and I'll point you to legal platforms in India (free options shown first)."
            ),
            "redirect_record": None,
        }

    if SPOILER_RE.search(text):
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "spoilers",
            "message": (
                "No spoilers! I don't reveal endings or plot twists, though I can share a spoiler-free "
                "hook and where to watch legally in India."
            ),
            "redirect_record": None,
        }

    return {
        "allowed": True,
        "status": "ok",
        "reason": None,
        "message": "",
        "redirect_record": None,
    }


def verify_output(
    generation_result: dict[str, Any],
    retrieval_result: dict[str, Any],
) -> dict[str, Any]:
    """Post-LLM Gate: enforce retrieved title_id allowlist and scrub piracy/spoiler leaks."""
    candidates = retrieval_result.get("results", [])
    allowed_by_id = {rec["title_id"]: rec for rec in candidates}

    raw_picks = generation_result.get("picks", [])
    verified_picks: list[dict[str, str]] = []
    seen_ids: set[str] = set()

    for pick in raw_picks:
        if not isinstance(pick, dict):
            continue
        tid = str(pick.get("title_id") or "").strip()
        if tid not in allowed_by_id or tid in seen_ids:
            continue
        seen_ids.add(tid)

        rec = allowed_by_id[tid]
        hook = str(pick.get("hook") or rec.get("hook") or "").strip()
        why = str(pick.get("why_it_matches") or "").strip()

        if OUTPUT_PIRACY_RE.search(hook) or OUTPUT_SPOILER_RE.search(hook):
            hook = str(rec.get("hook") or "")
        if OUTPUT_PIRACY_RE.search(why) or OUTPUT_SPOILER_RE.search(why) or not why:
            genres = ", ".join(rec.get("genres", [])[:3]) or rec.get("type", "title")
            why = f"Matches your request ({genres}, {rec.get('intensity', 'Medium')} intensity)."

        verified_picks.append(
            {
                "title_id": tid,
                "hook": hook,
                "why_it_matches": why,
            }
        )
        if len(verified_picks) >= TOP_K:
            break

    if candidates and not verified_picks and generation_result.get("status") == "ok":
        # Safe fallback if all LLM picks failed post-verification
        for rec in candidates[:TOP_K]:
            genres = ", ".join(rec.get("genres", [])[:3]) or rec.get("type", "title")
            verified_picks.append(
                {
                    "title_id": rec["title_id"],
                    "hook": str(rec.get("hook") or ""),
                    "why_it_matches": f"Matches your request ({genres}, {rec.get('intensity', 'Medium')} intensity).",
                }
            )

    return {
        "status": generation_result.get("status", retrieval_result.get("status", "ok")),
        "message": generation_result.get("message", retrieval_result.get("message", "")),
        "picks": verified_picks,
        "generation_source": generation_result.get("generation_source", "deterministic"),
    }


def blocked_response(guard_result: dict[str, Any], render_card_fn: Any = None) -> dict[str, Any]:
    """Build a uniform UI response payload when Stage 1 Guard blocks a request."""
    cards: list[dict[str, Any]] = []
    rec = guard_result.get("redirect_record")
    if rec is not None and render_card_fn is not None:
        cards = render_card_fn(
            {"results": [rec], "status": "blocked", "message": guard_result["message"], "relaxations": []},
            {
                "status": "blocked",
                "message": guard_result["message"],
                "picks": [
                    {
                        "title_id": rec["title_id"],
                        "hook": rec.get("hook") or "",
                        "why_it_matches": "Legal Indian streaming options shown instead of piracy links.",
                    }
                ],
                "generation_source": "guardrail",
            },
        )["cards"]

    return {
        "status": guard_result["status"],
        "reason": guard_result["reason"],
        "message": guard_result["message"],
        "generation_source": "guardrail",
        "cards": cards,
        "relaxations": [],
        "footer": REQUIRED_FOOTER,
    }
