"""Unified end-to-end pipeline: Guard -> Retrieve -> Generate -> Verify -> Render."""

from __future__ import annotations

from typing import Any

from src.config import TOP_K
from src.generator import GroqGenerator
from src.guardrails import blocked_response, check_input, verify_output
from src.renderer import render_response
from src.retriever import MovieBuddyRetriever


class MovieBuddyPipeline:
    """Orchestrates all 6 online stages with pre- and post-guardrails."""

    def __init__(
        self,
        retriever: MovieBuddyRetriever | None = None,
        generator: GroqGenerator | None = None,
    ) -> None:
        self.retriever = retriever or MovieBuddyRetriever()
        self.generator = generator or GroqGenerator()

    def ask(self, query: str, top_k: int = TOP_K) -> dict[str, Any]:
        """Run Pre-Retrieval Guard -> Retrieve -> Generate -> Post-LLM Verify -> Render."""
        guard = check_input(query, titles_list=self.retriever.titles_list)
        if not guard["allowed"]:
            return blocked_response(guard, render_card_fn=render_response)

        retrieval_result = self.retriever.retrieve(query, top_k=top_k)
        generation_result = self.generator.generate(query, retrieval_result)
        verified_result = verify_output(generation_result, retrieval_result)
        return render_response(retrieval_result, verified_result)
