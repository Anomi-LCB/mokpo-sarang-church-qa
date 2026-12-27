# LEXIA (렉시아) Level 12 → 15 Enterprise Master Architecture

> **Program Charter**: Transform LEXIA from a capable v12.1 knowledge app (~Lv.11) into a true enterprise-grade, multi-modal Christian/institutional intelligence platform (**Lv.15**) engineered against **18+ global Tier-1 reference benchmarks**.

---

## 1. Current Baseline Audit (Lv.11, 2026-12-27)

- **Codebase Size**: 107,398 LOC across 178 files (`core`: 35,080 LOC, `server`: 16,115 LOC, `frontend/src`: 42,753 LOC, `tests`: 13,450 LOC).
- **Live Capabilities Discovered**:
  - Gemini API active models: **Multi-speaker TTS** (`gemini-3.8-flash-tts`, `gemini-2.5-flash-preview-tts`), **Images** (`gemini-3.1-flash-image`, `gemini-3-pro-image`), **Embeddings** (`gemini-embedding-2`).
  - Core Python stack: FastAPI, SQLite WAL + FTS5 + Kiwi Korean NLP, `python-pptx` 1.0.2, Pillow 13.0, `qrcode`, `networkx`, `numpy`.
- **Top Structural Bottlenecks Identified by 3 Principal-Engineer Audits**:
  1. `server/main.py` (3,644 LOC), `StandardizationWorkspace.tsx` (3,838 LOC), `AdminModal.tsx` (3,327 LOC), `LibraryFolderManager.tsx` (3,117 LOC), `App.tsx` (2,438 LOC).
  2. Production CSP blocked external webfonts (`cdn.jsdelivr.net`, `fonts.googleapis.com`, `fonts.gstatic.com`).
  3. Cross-provider model pollution bug in `core/llm.py:run_ai_json_task` forwarding `cfg.cli_model` in API mode.
  4. Uncalibrated hybrid reranking, hardcoded hierarchy notes, global-corpus number verification allowing cross-doc Franken-numbers, RAM-only answer cache, and broken inline `[1]` citation loop.
  5. 5 of 9 Studio tools (`timeline`, `matrix`, `audio_overview`, `mindmap`, `governance_brief`) bypassed Stage-2 AI and ignored customize options.
  6. Standardization 3,000-file intake spawned 20 orphan jobs, bypassed `std_optimizer` on re-analyze, and suffered from a `blast_radius` UI contract mismatch.
  7. Lecture Studio lacked rich block authoring, Korean speaking-time pacing, persistent source highlights, pop-out synced teleprompter stage, and unified `ppt_architect` deck sync.
  8. Frontend lacked `LxModal` focus trap, per-workspace `ErrorBoundary`, 4-theme (`parchment`/`high-contrast`) bridge parity, keyboard-first palette, LRU blob eviction in `AuthImg`, and CI workflow.

---

## 2. Global Tier-1 Reference Benchmarks (18+ Systems)

| Level | Domain | Reference Systems | Adopted Patterns |
| --- | --- | --- | --- |
| **Lv.12** | Platform, UX & Evidence Core | **Linear**, **Apple HIG**, **Stripe**, **Vercel**, **Perplexity Enterprise**, **Harvey AI**, **Hebbia Matrix** | Strict CSP & `/api/readyz`, per-route p50/p95 histograms, `X-Request-Id`, calibrated RRF+rerank, dynamic conflict resolver, claim-scoped number verification, Hebbia synthesis matrix, side-by-side live evidence reader, persistent SQLite answer cache, `LxModal` focus trap, zero-FOUC 4-theme parity, keyboard-first palette, CI gate. |
| **Lv.13** | One-Click Studio v16 | **Google NotebookLM**, **ElevenLabs**, **Gamma.app**, **Pitch**, **Beautiful.ai**, **Miro**, **Heptabase** | Real multi-speaker neural podcast TTS (`gemini-3.8-flash-tts`) + waveform scrub player, interactive pan/zoom mindmap canvas, true pivot comparison matrix with diff highlight, chronological swimlane timeline, formal A4 executive governance brief with PDF export, inline slide editing/reordering & HTML/PDF export. |
| **Lv.14** | Standardization Lab 3,000-File CLM | **Ironclad CLM**, **Harvey Vault**, **GitHub Pull Request**, **Notion Databases** | Single-session resumable 3,000-file intake, MinHash/LSH O(1) dedup, FTS5 + server-side pagination, `.md.gz` archive offloading, 3-way GitHub-PR clause merge workbench, explicit `normative_tier` (`헌법>정관>세칙>내규`) conflict engine, split-pane live A4 publication preview. |
| **Lv.15** | Lecture Studio & Certification | **Craft**, **Notion**, **Logos Bible Software**, **Obsidian**, **Keynote Presenter** | Rich block editor with caret-anchored slash menu & touch DnD, real-time Korean speaking-time cadence meter, persistent PDF/text highlights & margin notes with OCR bbox overlay, pop-out `/stage/:planId` SSE teleprompter (fixing `private_note` index desync), 1-click Lecture ↔ PPT/Handout/ZIP pack sync, full Playwright E2E + axe-core + soak test certification. |

---

## 3. Architectural Decision Records (ADRs)

- **ADR-001 (Incremental Router Extraction)**: Decompose `server/main.py` cleanly into `server/middleware.py`, `server/routers/health.py`, and subsequent domain routers without breaking existing URL contracts or SQLite schemas.
- **ADR-002 (Claim-Scoped Grounding & Dynamic Hierarchy)**: Verify factual quantities per claim against matched chunks first (blocking cross-doc Franken-numbers), and compute conflict resolution from notebook `hierarchy_json` + document priority rather than hardcoded title substrings.
- **ADR-003 (Zero-External-Leak Telemetry)**: Keep latency histograms, error counters, and `X-Request-Id` diagnostics strictly inside `/api/internal/perf-stats` (loopback or admin only).
- **ADR-004 (Native Neural Multimodal Stack)**: Leverage the already-provisioned Gemini models (`gemini-3.8-flash-tts`, `gemini-3.1-flash-image`, `gemini-embedding-2`) behind deterministic offline fallbacks so every workflow works cleanly both online and air-gapped.
- **ADR-005 (Strict Semantic Design Tokens)**: Enforce 4-theme parity (`ivory`, `midnight`, `parchment`, `high-contrast`), zero-FOUC boot via `church_search_theme_id`, WCAG focus trapping in `LxModal`, and `>= 11.5px` Korean legibility.

---

## 4. Level Release Gates (KPIs)

- **Lv.12 Gate**: CSP allows webfonts; `/api/readyz` 200 OK with WAL/FTS5/disk checks; `run_ai_json_task` API mode bug fixed; `resolve_hierarchy_conflicts` + claim-scoped verification pass unit tests; SQLite answer cache survives restart; `tsc=0`, `vite build=0`, all pytest suites green, `.github/workflows/ci.yml` added, live server healthy.
- **Lv.13 Gate**: All 9 Studio tools execute real format/tone/length + Stage-2 AI synthesis; Audio Overview plays real multi-speaker audio with waveform scrub; Mindmap pans/zooms/collapses; Governance Brief exports A4 PDF; PPTX slides edit/reorder/persist & export HTML/PDF.
- **Lv.14 Gate**: 3,000-file mock benchmark ingests under 1 session with MinHash/LSH dedup and server pagination; PR 3-way clause merge works; live split-pane A4 publication preview renders unsaved edits; zero `blast_radius` field mismatches.
- **Lv.15 Gate**: Rich block editor + Korean pacing meter + persistent highlights + synced pop-out teleprompter stage (no `private_note` desync) + unified `ppt_architect` lecture export pack; Playwright E2E + axe-core + concurrent soak suite green.
