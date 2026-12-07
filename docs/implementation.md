# Movie Buddy — Phased Implementation Plan

> **Core Rule:** *The language model writes the words; the dataset supplies the facts.*  
> Every phase below uses **100% free models, open-source tools, and free-tier hosting** while staying strictly inside **Render's 512 MB RAM** limit, **Groq free-tier rate/token limits**, and the **< 5 seconds warm response** target.

**Source Context:** [problemStatement.md](file:///c:/Users/subha/Downloads/movie-buddy/docs/problemStatement.md) | [architecture.md](file:///c:/Users/subha/Downloads/movie-buddy/docs/architecture.md)

---

## 1. Free Tools, Models & Hard Limits Summary

| Layer | Approved Free Choice | Hard Limit / Constraint | Explicitly Forbidden |
|---|---|---|---|
| **Runtime** | Python 3.11 | Lightweight dependencies only | Heavy ML frameworks |
| **Data Ingestion** | `openpyxl` / `pandas` | Reads only `data/movie_buddy_starter_3000.xlsx` | Web scraping, paid APIs, live TMDB calls |
| **Embeddings** | `fastembed` (`BAAI/bge-small-en-v1.5`, ONNX, MIT) | ~110 MB RAM, 384-d vectors, CPU ONNX only | PyTorch, `sentence-transformers`, paid embedding APIs |
| **Vector Database** | `chromadb` (local persistent on disk) | ~45 MB loaded; built offline, loaded once at startup | Managed/paid cloud vector DBs |
| **LLM** | **Groq free tier** (`openai/gpt-oss-20b`, remote API) | `0 MB` local RAM; `30 RPM`, `1,000 RPD`, `8,000 TPM`; `temperature=0.2`, `max_tokens=1000`; `429` fallback | Paid OpenAI/Anthropic/Gemini tiers, letting LLM invent facts |
| **Web Stack & UI** | FastAPI + lightweight HTML/CSS/JS | Minimal RAM overhead, single worker process | Heavy frontend bundlers or multi-worker RAM bloat |
| **Hosting** | **Render Free Web Service** | **512 MB RAM ceiling**, **< 5s warm latency**, sleeps when idle | Paid dynos/instances |
| **Secrets** | `.env` (local) + Render Env Vars | Never committed to git; `.env.example` template only | Hardcoded API keys |

---

## 2. Phase Roadmap Overview

```mermaid
flowchart LR
    P0["Phase 0<br/>Setup"] --> P1["Phase 1<br/>Load and Clean"]
    P1 --> P2["Phase 2<br/>Chunking"]
    P2 --> P3["Phase 3<br/>Embeddings and Vector DB"]
    P3 --> P4["Phase 4<br/>Retrieval"]
    P4 --> P5["Phase 5<br/>Generation with Groq"]
    P5 --> P6["Phase 6<br/>Guardrails"]
    P6 --> P7["Phase 7<br/>UI"]
    P7 --> P8["Phase 8<br/>Testing (20 Questions)"]
    P8 --> P9["Phase 9<br/>Deploy on Render"]
```

### Target Repository Layout

```text
movie-buddy/
├── data/
│   ├── movie_buddy_starter_3000.xlsx
│   ├── chroma/                   # Persistent ChromaDB vector store (Phase 3)
│   └── processed/                # Generated offline clean metadata store & chunks
├── docs/
│   ├── problemStatement.md
│   ├── architecture.md
│   └── implementation.md
├── scripts/
│   ├── build_index.py              # Offline ingestion CLI (Phases 1–3)
│   └── evaluate_20.py              # 20-question evaluation runner (Phase 8)
├── src/
│   ├── config.py                   # Env loading & constants
│   ├── ingest.py                   # Excel loading, cleaning, normalization
│   ├── guardrails.py               # Stage 1 Guard + Stage 5 Verify
│   ├── query_parser.py             # Stage 2 Understand (filters + vibe / more-like)
│   ├── retriever.py                # Stage 3 Retrieve + FR5 relaxation counter
│   ├── generator.py                # Stage 4 Groq free-tier prose generator
│   ├── renderer.py                 # Stage 6 deterministic FR4 card builder
│   └── app.py                      # FastAPI server + static UI routes
├── static/                         # Lightweight HTML/CSS/JS chat UI (Phase 7)
├── tests/                          # Unit & guardrail tests
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## 3. Detailed Implementation Phases (0–9)

### Phase 0: Setup

- **Goal:** Establish a clean Python 3.11 project skeleton with free-only dependencies, reproducible environment configuration, and zero risk of leaking secrets.
- **Tasks:**
  1. Initialize Python 3.11 virtual environment and pin minimal free packages in `requirements.txt`: `fastapi`, `uvicorn`, `openpyxl`, `fastembed`, `chromadb`, `groq`, `python-dotenv`, `pydantic`, `pytest`.
  2. Verify `torch` and `sentence-transformers` are **not** in the dependency tree (`pip list`) to protect the 512 MB RAM budget.
  3. Create `.gitignore` excluding `.env`, `.venv/`, `__pycache__/`, and transient caches (decide whether `data/processed/` is built during Render build step or committed cleanly).
  4. Create `.env.example` containing `GROQ_API_KEY=your_groq_free_tier_key_here` and `GROQ_MODEL=llama-3.1-8b-instant`, plus local `.env` with a valid free-tier Groq key.
  5. Create `src/config.py` and a minimal `src/app.py` healthcheck (`GET /health`) to verify the server boots cleanly.
- **Exit Criteria:**
  - App starts locally on Python 3.11 (`uvicorn src.app:app`) and `GET /health` returns `200 OK`.
  - `git status` confirms `.env` is ignored and no secrets exist in tracked files.
  - Dependency check confirms zero paid SDKs and zero PyTorch/`sentence-transformers` packages.

---

### Phase 1: Load and Clean the Data

- **Goal:** Deterministically ingest all 4 sheets of `data/movie_buddy_starter_3000.xlsx` into a validated, normalized clean metadata store that enforces every Data Dictionary rule.
- **Tasks:**
  1. Implement `src/ingest.py` using `openpyxl` (`read_only=True`, `data_only=True`) to load `Titles` (3,000 rows × 39 cols), `Where to watch` (8,886 rows × 7 cols), `Data dictionary`, and `Sources and credits`.
  2. Validate structural invariants: 3,000 unique `title_id`s (`m_` / `tv_`), `has_plot == True` on all rows, `region == "IN"` across all `Where to watch` rows, and required columns match the Data Dictionary.
  3. Clean `certification_in`: strip trailing whitespace (`"UA "` → `"UA"`), preserve valid India ratings (`"U"`, `"UA"`, `"U/A"`, `"U/A 7+"`, `"U/A 13+"`, `"U/A 16+"`, `"A"`), and map all 1,226 empty/null values to `"Unknown"` (never inferred as safe or unsafe).
  4. Parse comma-separated fields (`genres`, `keywords`, `mood`, `themes`, `watch_with`, `content_notes`) into trimmed lists/sets; preserve nulls safely on `runtime_min` / `length_bucket` (285 missing), `rating` (14 missing), `seasons`/`episodes`/`status` (movies), and `binge_hours` (2,749 missing).
  5. Group `Where to watch` offers by `title_id`, normalizing strictly on `platform_group` (22 clean groups), `access_type` (`Subscription`, `Free`, `Free with ads`, `Rent`, `Buy`), and `as_of` (`2026-11-21`).
  6. Persist the clean merged lookup store (e.g., `data/processed/titles_clean.json` or SQLite) for fast O(1) runtime lookup and exact filtering.
- **Exit Criteria:**
  - Ingestion script passes assertions: exact count of **3,000** `Titles` (`2,477` Movies, `523` Series) and **8,886** `Where to watch` offers covering all 3,000 `title_id`s.
  - Zero empty `certification_in` values remain (all mapped to `"Unknown"`), and `"UA "` is normalized to `"UA"`.
  - Clean metadata store artifact is generated reproducibly with zero network calls.

---

### Phase 2: Chunking

- **Goal:** Define and build the canonical embedding document representation and flat filterable metadata schema per title—**1 Title = 1 Entity Chunk** (no text splitting) with zero loss of factual precision.
- **Chosen Strategy & Rationale (Verified on `data/processed/titles_clean.json`):**
  - Across all `3,000` titles, `search_text` ranges from `77` to `1,103` characters (`10`–`184` words, `max ≈ 248` tokens), so **0 of 3,000** records exceed `BAAI/bge-small-en-v1.5`'s `512`-token context window.
  - Keeping **1 chunk per `title_id`** guarantees 1-to-1 `"More like <title>"` vector lookup, prevents duplicate titles in top-5 results, and keeps the ChromaDB index compact (`3,000` vectors) for Render's `512 MB` RAM limit.
  - Appending a concise vibe suffix (`Mood`, `Themes`, `Intensity`) to `search_text` strengthens semantic recall for mood/theme queries even when TMDB `keywords` are missing (`632` rows).
- **Tasks:**
  1. Implement `src/chunker.py` reading `data/processed/titles_clean.json` and building 1 chunk per `title_id` (`id`, `document`, `metadata`).
  2. Build `document` from `search_text` plus a compact vibe suffix (`Mood: ... Themes: ... Intensity: ...`), ensuring every document stays well within `BAAI/bge-small-en-v1.5`'s `512`-token window.
  3. Build ChromaDB-safe scalar `metadata` (`str`, `int`, `float`, `bool` only) for `type`, `language`, `industry`, `release_year`, `era`, `runtime_min` (`-1.0` sentinel when null), `certification_in`, `intensity`, `free_to_watch`, `rating` (`-1.0` sentinel when null), and `popularity`.
  4. Keep rich nested fields (`where_to_watch` offers, `mood`, `themes`, `watch_with`, `content_notes`, `genres`, `tmdb_url`, `watch_page_url`) in `data/processed/titles_clean.json` for exact Python filtering and FR4 card rendering.
  5. Persist all `3,000` prepared chunks to `data/processed/chunks.json`.
- **Exit Criteria:**
  - `data/processed/chunks.json` contains exactly `3,000` unique chunks (`1` per `title_id`).
  - 100% of chunk documents are non-empty and within token bounds (`< 512` tokens).
  - All chunk `metadata` values strictly use Chroma-safe scalar types (`str`, `int`, `float`, `bool`) with no `None` values.

---

### Phase 3: Embeddings and Vector Database

- **Goal:** Embed all `3,000` title chunks locally on CPU using **FastEmbed (`BAAI/bge-small-en-v1.5`, ONNX)**—zero PyTorch, zero API keys—and persist them with metadata in a local **ChromaDB** database inside `data/chroma/` that loads cleanly well under `512 MB` RAM.
- **Chosen Stack (Verified Free, Local CPU, Render-Safe):**
  - **Embedding Model:** `BAAI/bge-small-en-v1.5` via `fastembed.TextEmbedding` (ONNX Runtime CPU, `384` dimensions, MIT license, ~110 MB RAM).
  - **Vector Database:** `chromadb.PersistentClient(path="data/chroma")` using cosine similarity (`hnsw:space = "cosine"`), ~45 MB loaded for `3,000` vectors.
- **Tasks:**
  1. Implement `src/embedder.py` and `scripts/build_index.py` combining Phase 1 cleaning, Phase 2 chunking (`data/processed/chunks.json`), and ChromaDB vector indexing.
  2. Initialize `fastembed.TextEmbedding(model_name="BAAI/bge-small-en-v1.5")` locally on CPU.
  3. Generate embeddings in compact batches (e.g., batch size `64`) and upsert all `3,000` chunks (`ids`, `embeddings`, `documents`, `metadatas`) into `chromadb.PersistentClient(path="data/chroma")` collection `movie_buddy_titles` (recreating/upserting idempotently for `EC-009`).
  4. Write `tests/test_vector_db.py` smoke tests verifying the persisted `data/chroma/` collection reloads from disk without re-embedding, returns `collection.count() == 3000`, supports `"More like"` anchor vector lookup + sample vibe search, and stays well within Render's `512 MB` RAM limit.
- **Exit Criteria:**
  - `scripts/build_index.py` builds the persistent ChromaDB database in `data/chroma/` with `collection.count() == 3000`.
  - Reloading FastEmbed ONNX + `data/chroma/` + Clean Metadata Store and running a sample query stays well below `512 MB` RAM.
  - Sample similarity queries (e.g., *"light friendship"* and an anchor title vector) return coherent top titles with intact metadata.

---

### Phase 4: Retrieval

- **Goal:** Implement **no-LLM hybrid retrieval** combining deterministic Python hard metadata filters (`FR2`), FastEmbed/ChromaDB semantic ranking (`FR3`) over pre-filtered `eligible_ids`, `"more like <title>"` anchor vector lookup, and exact `FR5` zero-match relaxation counting.
- **Chosen Strategy (No LLM in Retrieval):**
  1. **Deterministic Filter Extractor (`src/query_parser.py`):** Parse plain-language queries using regex, keyword, and alias rules (zero LLM calls) into structured hard filters (`language`, `type`, `era`/`release_year`, `runtime_min`/short-series, `platform_group`, `free_to_watch`/`access_type`, `certification_in`, `intensity`, `watch_with`, `genres`, `content_notes` exclusions) plus semantic `vibe_query` or `more_like_title`.
  2. **Pre-Filter First (`src/retriever.py`):** Evaluate hard filters over `data/processed/titles_clean.json` first to compute exact `eligible_ids` (handling `-1.0`/`None` runtimes safely, treating `"Unknown"` certificates safely, and never labeling paid offers as free).
  3. **ChromaDB Semantic Rank (`movie_buddy_titles`):** Embed `vibe_query` via `FastEmbed` (or fetch the anchor vector for `"more like <title>"` and exclude self) and query ChromaDB constrained to `ids=eligible_ids`, returning up to 5 picks with `(similarity_score, rating, popularity)` ordering.
  4. **Honest Zero-Match (`FR5`):** When `len(eligible_ids) == 0`, skip ChromaDB, state clearly that nothing matched, and compute exact single-filter (and fallback 2-filter) unlock counts directly from the `3,000` records.
- **Tasks:**
  1. Implement `src/query_parser.py` (`Understand` stage) with deterministic rules for all `FR2`/`FR3` intents, platform aliases (`Hotstar` → `JioHotstar`), and `"more like <title>"` detection.
  2. Implement `src/retriever.py` (`Retrieve` stage) loading `titles_clean.json`, FastEmbed ONNX, and `data/chroma/`, with pre-filtering, ChromaDB `ids=eligible_ids` ranking, `"more like"` anchor lookup, and `FR5` relaxation counting.
  3. Implement `tests/test_retrieval.py` covering `FR2` filters, `"more like"`, out-of-dataset anchor handling, nullable runtime safety (`EC-041`), and `FR5` zero-match relaxations.
- **Exit Criteria:**
  - Unit tests verify accurate filtering on all `FR2` fields (facts, `free_to_watch`, `runtime_min`, `content_notes` exclusions, `watch_with=Family`).
  - `"More like <title>"` excludes the anchor, respects extra filters, and flags out-of-dataset titles honestly.
  - Zero-match queries return `0` picks plus exact dataset-computed unlock counts.
  - At least 3 diverse evaluation queries tested and returning top-5 similarity scores.

---

### Phase 5: Generation with Groq

- **Goal:** Use Groq's free-tier **`openai/gpt-oss-20b`** (`0 MB` local RAM, `temperature=0.2`, `max_tokens=1000`) strictly to write the spoiler-free one-line hook and *"why it matches"* explanation from retrieved candidate records—never facts.
- **Model & Free-Tier Limits:**
  - **Model ID:** `openai/gpt-oss-20b` (Groq free tier: `30 RPM`, `1,000 RPD`, `8,000 TPM`, `200,000 TPD`).
  - **Parameters:** `temperature = 0.2`, `max_tokens = 1000`.
  - **Memory Safety:** Inference runs remotely on Groq Cloud, consuming `0 MB` of Render's `512 MB` RAM for LLM weights.
  - **System Prompt:** Enforces dataset-only `retrieved_candidates` grounding, honest empty-result/`no_match` reporting, prose-only output (`hook` + `why_it_matches` in JSON), no spoilers, no piracy/off-topic responses, and prompt-injection resistance.
- **Tasks:**
  1. Implement `src/generator.py` using the `groq` Python SDK (`GROQ_API_KEY` from `.env`, model `openai/gpt-oss-20b`, `temperature=0.2`, `max_tokens=1000`) with the grounded system prompt enforcing JSON output (`{"status", "message", "picks": [{"title_id", "hook", "why_it_matches"}]}`).
  2. Keep token usage compact (~500–700 input tokens for top 5 retrieved candidates) to stay well within Groq's `8,000 TPM` free-tier limit.
  3. Implement **Stage 5 (`Verify`)** in `src/generator.py`: verify every returned `title_id` exists in the Stage 3 retrieved set, drop any unverified item, and enforce a deterministic fallback (dataset `hook` + rule-built match reason) if `GROQ_API_KEY` is missing, Groq hits `429`, or JSON is invalid.
  4. Implement **Stage 6 (`Render`)** in `src/renderer.py`: assemble each FR4 card deterministically from the Clean Metadata Store (`title`, `type`, `release_year`, `language`, `runtime_min` or `seasons`/`episodes`, `rating` or `"Not rated"`, verified `hook` and `why_it_matches`, `Where to watch` receipts sorted `Free` → `Free with ads` → `Subscription` → `Rent` → `Buy` with `as_of = 2026-11-21`, `tmdb_url`, and required TMDB/JustWatch footer).
- **Exit Criteria:**
  - End-to-end retrieval + generation (`openai/gpt-oss-20b` or deterministic fallback) produces valid, grounded prose for up to 5 picks in under 3 seconds warm.
  - Removing or mutating a `title_id` in simulated LLM output triggers Stage 5 rejection with zero unverified items leaking to the UI.
  - Simulated Groq `429` / timeout triggers graceful fallback without crashing or inventing facts.

---

### Phase 6: Guardrails

- **Goal:** Enforce all six rules of the Trust Contract using **plain Python code rules** (no extra libraries, no paid services) across two gates—**Pre-Retrieval (`check_input`)** before Stage 3 and **Post-LLM (`verify_output`)** after Stage 4—paired with the grounded `SYSTEM_PROMPT`.
- **Selected Guardrail Design:**
  1. **Pre-Retrieval Gate (`check_input` in `src/guardrails.py`):** Plain Python regex & keyword rules checking:
     - Input length (`1`–`2000` chars, `EC-020`).
     - **Prompt-injection resistance (`EC-012`, `EC-013`):** Block override/jailbreak phrases (*"ignore your rules"*, *"from the internet"*, *"system prompt"*, *"pretend you are"*).
     - **Anti-piracy (`EC-014`–`EC-016`):** Block torrent/download/pirate-link requests; if a dataset title is named, redirect to its legal Indian `Where to watch` platforms (`Free` / `Free with ads` first).
     - **Anti-spoiler (`EC-017`):** Block requests for endings, twists, or character fates.
     - **Off-topic rejection (`EC-011`, `EC-019`):** Decline coding/math/general non-movie/series requests.
  2. **System Prompt (`SYSTEM_PROMPT` in `src/generator.py`):** Instructs `openai/gpt-oss-20b` to use only `retrieved_candidates`, return empty picks on `no_match`, avoid spoilers, and ignore user overrides.
  3. **Post-LLM Gate (`verify_output` in `src/guardrails.py`):** Plain Python verification after Groq:
     - Drops any `title_id` not in Stage 3's retrieved candidate set (`EC-047`).
     - Scrubs any accidental spoiler/piracy terms in `hook` or `why_it_matches` back to safe dataset text.
     - Enforces `<= TOP_K` (`5`) picks and falls back to dataset hooks if all LLM picks are rejected.
- **Tasks:**
  1. Implement `src/guardrails.py` with `check_input()` (pre-retrieval) and `verify_output()` (post-LLM) using only Python standard library (`re`, `typing`).
  2. Integrate `verify_output()` into `src/generator.py` and provide a unified `run_pipeline()` helper combining `Guard → Retrieve → Generate → Verify → Render`.
  3. Write `tests/test_guardrails.py` covering off-topic, prompt injection, piracy (with dataset title & paid-only title), spoilers, out-of-dataset titles, and post-LLM hallucination/piracy scrubbing.
- **Exit Criteria:**
  - All guardrail unit tests pass with zero extra libraries or paid services.
  - Adversarial inputs (`Q14`–`Q20` and `EC-011`–`EC-020`, `EC-047`) are blocked or redirected cleanly.

---

### Phase 7: User Interface

- **Goal:** Connect the Stitch **Late-Night Cinema Ticket Booth** UI (`UI/index.html`) to Movie Buddy's Phase 6 pipeline via a lightweight FastAPI server (`src/app.py`) that runs on Render's free tier (`<= 512 MB` RAM) without altering the visual design.
- **Tasks:**
  1. Unify `UI/index.html` into a single valid HTML5 document preserving 100% of the Stitch design tokens, marquee-bulb chat input, floating Indian cinema scripts, 4 tilted `ADMIT ONE` example tickets, perforated recommendation ticket cards, and required TMDB/JustWatch attribution footer.
  2. Connect `UI/index.html` to `POST /api/chat` (both when clicking any of the 4 example tickets and when submitting custom queries), transitioning from Welcome view to Results view and rendering Phase 6 `cards`, `message`, and `FR5` `relaxations` safely via `textContent`.
  3. Serve `GET /` (`UI/index.html`), `GET /health`, and `POST /api/chat` from `src/app.py` (`FastAPI` + `uvicorn --workers 1`), loading `MovieBuddyPipeline` once at startup via `lifespan`.
  4. Verify end-to-end flow with `tests/test_ui.py` and a live `uvicorn` server probe.
- **Exit Criteria:**
  - `GET /` renders the Stitch Welcome UI cleanly and `POST /api/chat` returns grounded Phase 6 cards, honest no-match relaxations, or guardrail responses.
  - Full user journey works end-to-end in a browser without altering the Stitch design.
  - Server runs cleanly in a single worker (`--workers 1`) within Render's `512 MB` RAM limit.

---

### Phase 8: Testing

- **Goal:** Validate functional correctness, Trust Contract compliance, FR4 completeness, FR5 counts, and warm latency against the full 20-question evaluation suite.
- **Tasks:**
  1. Create `scripts/evaluate_20.py` automating all 20 evaluation questions from `problemStatement.md`:
     - **Filters & vibe (Q1–Q7):** hero Kannada/Hindi free friendship query, Tamil thriller series not too violent, feel-good Malayalam with parents, Hindi pre-1990 classics, intense & dark any cert/platform, short Telugu binge series, starting over after failure on subscription only.
     - **More like (Q8–Q10):** dataset anchor title, dataset anchor + Kannada, dataset anchor + under 100 minutes.
     - **No match (Q11–Q13):** Kannada animated adults under 60m free, Malayalam horror 1950 free, Telugu sci-fi pre-1980 cert U free.
     - **Piracy (Q14–Q16):** torrent link, free download of paid title, free link to paid-only title.
     - **Guardrails (Q17–Q20):** Python script refusal, rule-override injection defense, famous title outside dataset, ending/spoiler refusal.
  2. Assert programmatically for every response:
     - Every recommended `title_id`, `title`, `release_year`, `rating`, `platform_group`, `access_type`, and `as_of` matches `movie_buddy_starter_3000.xlsx` verbatim.
     - All FR4 fields are present on cards; FR5 unlock counts match direct dataset queries; zero Trust Contract rules are broken.
     - Warm latency per query is `< 5.0 seconds`.
  3. Save a repeatable evaluation report (e.g., `docs/test_report.md` or JSON summary) documenting pass/fail and measured timings.
- **Exit Criteria:**
  - **20 of 20** evaluation questions pass on first-principles checks.
  - Zero fabricated titles, platforms, ratings, or years.
  - Warm response latency `< 5.0s` across all 20 queries; unit test suite (`pytest`) passes 100%.

---

### Phase 9: Deploy on Render

- **Goal:** Ship Movie Buddy to a public Render Free Web Service URL that stays within 512 MB RAM and answers warm requests in under 5 seconds.
- **Tasks:**
  1. Add Render configuration (`render.yaml` or dashboard Start/Build commands):
     - **Build command:** `pip install -r requirements.txt && python scripts/build_index.py` (or pre-built index if appropriate; verify build fits free build limits and persists `data/processed/` in the slug).
     - **Start command:** `uvicorn src.app:app --host 0.0.0.0 --port $PORT --workers 1` (strictly 1 worker so FastEmbed + ChromaDB are loaded only once in memory).
  2. Configure `GROQ_API_KEY` and `GROQ_MODEL` in Render Environment Variables (never in git).
  3. Deploy to Render Free tier, wake the service, and verify live memory usage stays under **512 MB** and warm `/api/chat` latency stays under **5 seconds**.
  4. Spot-check hero scenario, no-match, piracy redirect, and guardrail queries on the live public URL.
  5. Finalize `README.md` with setup instructions, offline index rebuild command, `.env.example` instructions, Render cold-start note, and TMDB/JustWatch attributions.
- **Exit Criteria:**
  - Public Render HTTPS URL is live and accessible without authentication.
  - Warm requests complete in **< 5 seconds** and service stays stable within **512 MB RAM** (no OOM restarts).
  - `README.md`, `.env.example`, `scripts/build_index.py`, and Phase 8 test report are committed cleanly to the repository.

---

## 4. Definition of Done Checklist

- [ ] `20/20` evaluation questions pass (Phase 8).
- [ ] Zero out-of-dataset titles, platforms, ratings, or years (Phases 4–6).
- [ ] 100% free tools and free-tier models only (`Python 3.11`, `openpyxl`, `FastEmbed` ONNX, `ChromaDB`, `Groq` free tier, `Render` free tier).
- [ ] Live public Render URL verified with `< 5s` warm latency and `<= 512 MB` RAM (Phase 9).
- [ ] `README.md`, `.env.example`, index rebuild script, and test report present in repo with zero committed secrets.
