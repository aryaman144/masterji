"""The single LLM client, judge, quote verifier and re-teach prompts, behind contracts/llm.

Owner: Aryaman (moved from Lane B while Rushil is away, D3). Only the owner edits this package.
Database tables: prefix `llm_`. This package creates its own tables and declares its own
settings class; there is no central registry to edit.
"""
