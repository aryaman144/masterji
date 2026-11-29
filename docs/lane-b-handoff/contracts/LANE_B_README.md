# Lane B contracts (viva_pack, catalogue, verdict, llm)

Written for Rushil's lane by Shubhra + Claude on 28 Nov (Rushil unavailable). Source of truth: `contracts/lane_b.py` (pydantic v2). JSON Schemas are exported to `contracts/schemas/` with `python -m contracts.export_schemas`; TypeScript types are generated from those by the shared Stage 0 tooling.

| Contract | Model | Used by |
|---|---|---|
| `catalogue` | `CatalogueChapter` (one pickable chapter: board, source_board, class, medium, subject, chapter, official URL, licence, quality_score, availability ready/auto_prepared/coming_soon, pack_id) and `BoardSource` (board + classes → whose books) | Chapter picker (Shubhra), preload (Rushil) |
| `viva_pack` | `VivaPack > Topic > Idea` (priority, statement en/hi, terms with en / Devanagari / Roman Hindi / aliases / misheard_as, shown_if, not_enough, misconceptions, changed-situation follow_ups, reteach ≤ 40 s, check_question, short source_span) | Engine (Aryaman), judge, screens |
| `verdict` | `Verdict` (turn_id, per-idea `status` shown/partial/not_shown/misconception + verbatim `quote` + `confidence`, `suspect_terms` for the mishearing repeat-back, off_topic, grader). `quote_verified` is set by the server's quote verifier, never by the LLM | Engine, report |
| `llm` | `LLM` protocol: `async complete_json(prompt, schema)` and `async judge(turn: Turn, pack: VivaPack) -> Verdict`. `Turn` = the accepted transcript for one answer + the idea_ids to assess | Engine and pack generator call models only through this |

Engine-side rules this contract assumes (per plan Q8–Q10): the engine picks the follow-up target from pack priorities (not the LLM); `shown` on a follow-up turn = "explained after a nudge"; control words (`content/control_words.json`) are matched before any LLM call; a `suspect_term` triggers the repeat-back and costs zero follow-ups.

**Keyless:** `fakes/grader.py` `FakeGrader` replays recorded verdicts from `fixtures/verdicts/` (by turn_id or transcript hash), else matches pack terms deterministically. It never touches the network; `complete_json` raises in sample mode.

Tests: `pytest` (6 passing): pack validation, Hinglish and Devanagari credit, verbatim quotes, mishearing flagged not credited, recorded replay, no-key refusal.
