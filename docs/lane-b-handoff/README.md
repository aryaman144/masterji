# Lane B handoff (Shubhra + Claude, 28–29 Nov) → Rushil

Shubhra covered Lane B for a few hours while Rushil was away. This branch hands that work over. **Only `content/control_words.json` is live**: the engine already loads it in place of its defaults. Everything in this folder is **reference**, kept outside the live packages so it can't break the gate or CI. Pull what you want into your own folders.

## What's here and its status
| Path | What | Status |
|---|---|---|
| `content/control_words.json` (live) | Repeat / Wait / Skip in Hindi (Devanagari), Hinglish, English (Q10); a superset of the engine's defaults | **Live.** Review and extend |
| `contracts/lane_b.py` (+ `schemas/`) | Draft pydantic models for `viva_pack` (Topic > Idea > Term with en / Devanagari / Roman Hindi / aliases / `misheard_as`, shown_if, not_enough, misconceptions, follow-ups, reteach, check question, source span) and `catalogue` (`CatalogueChapter`, `BoardSource`) | **Draft. Must be adapted** (see below) before it goes into `contracts/viva_pack/` and `contracts/catalogue/` |
| `contracts/lane_b.py` (Verdict, Turn, LLM) | Draft verdict / llm models | **Superseded** by Aryaman's `contracts/verdict` (D3, D26: binary shown/not_shown; D27: optional follow-up in `JudgeResult`). Ignore |
| `fakes/grader.py` | Keyless FakeGrader: recorded verdicts by turn_id or transcript hash, else term matching; flags `misheard_as` hits as suspects | **Superseded** (FakeGrader moved to Aryaman, D3). Offer it to him: the recorded-fixture and transcript-hash replay may help the sample viva |
| `server_llm/quote_verify.py` | Quote verifier: NFC + punctuation normalisation, a Devanagari↔Roman Hindi bridge with schwa handling, a fuzzy token window (≥ 85%); downgrades unverifiable credit | **Moved to Aryaman (D3).** Give it to him for his judge; 9 tests in `tests/llm/` |
| `tests/` | 15 passing tests for the drafts above | Reference |
| `server_data_partial/` | DIKSHA client, NCERT listing, boards, matching, quality score: partial port of the bible's `data-layer/masterji_data/`, written by an agent that was stopped mid-way | **Untested.** Start from the bible's `data-layer/` plus these |

## The `viva_pack` contract must fit the engine (D5, D11)
Aryaman's engine already runs on `server/engine/types_provisional.py`. When your contract lands, he only changes imports, so match this shape:
- `VivaPack(chapter_id: str, title: str, ideas: tuple[Idea, ...])` with a `keyterms` property (unique terms, heaviest ideas first, ≤ 50, each ≤ 64 chars) for STT hints (D11).
- `Idea(id, text, weight: int (higher = more important), terms: tuple[str, ...], followups: tuple[str, ...], reteach: str, check_question: str)`.
- `load_pack(chapter_id) -> VivaPack` (D5).

**Suggested path:** keep the provisional fields exactly as they are, and add the richer ones from the draft as optional extras (Hindi text, `misheard_as`, `shown_if`, misconceptions, source span, topics). Flatten the draft's topics into `ideas` with a `topic` field. Map `terms` = English + Devanagari + Roman Hindi + aliases flattened to strings. Map `weight` from priority (higher = more important, the inverse of the draft's 1 = top).

## Not done yet (Rushil's queue)
- `catalogue` contract and loader, ported from the bible `data-layer/`, plus `server_data_partial/`.
- The pack generator (whole chapter → pack, no RAG, Q15).
- The three showcase packs (Q6): Life Processes EN, जैव प्रक्रम HI, one Class 8 Social Science chapter. Chapter text stays outside the repo. An agent had started hand-writing Life Processes; nothing was saved.
- The recorded sample-viva student side and fixtures; the report and parent note; the preload runs (over 20 min needs Aryaman's OK); Oracle hosting; Teach Tanay (stretch).
