# Contracts

Lanes meet only through these. Each is a JSON Schema plus generated Python and TypeScript types. Frozen after Stage 0: a change only adds fields, is tagged `contract`, and needs approval from the owners of both lanes it connects.

| Folder | Owner | What it defines |
|---|---|---|
| `ws_events/` | Aryaman | Every browser <-> server WebSocket message. Binary frames carry PCM: mic 16 kHz, examiner audio 24 kHz |
| `config/` | Aryaman | Every environment variable, its default and its effect; mirrored in `.env.example` |
| `viva_pack/` | Rushil | One chapter's ideas, terms per language, misconceptions, follow-up questions, re-teach scripts, short source spans |
| `catalogue/` | Rushil | board x class x medium x subject -> book -> chapter -> official URL, plus extraction quality score |
| `verdict/` | Aryaman (D3) | The judge's JSON for one answer: `idea_id`, `status`, `quote`, `turn_id`, `confidence` |
| `llm/` | Aryaman (D3) | `complete_json(prompt, schema)` and `judge(turn, pack) -> list[Verdict]` (D4). The engine and pack generator call the LLM only through this |
| `session_record/` | Aryaman | What a finished viva leaves for the report (D6) |
