// Mirror of contracts/ws_events (server -> client). Owner: Aryaman. Keep in step with
// contracts/ws_events/ws_events.schema.json (checked by tests/gate/test_gate_web.py).
export type IdeaStateWire = "not_assessed" | "not_shown_yet" | "shown_after_prompt" | "shown_unaided";
export type ServerEvent =
  | { type: "state"; phase: string; listening: boolean; your_turn: boolean; floor: string; turn_id: string; section_index: number; max_secs: number | null }
  | { type: "caption"; role: "student" | "examiner"; text: string; final: boolean; generation_id: number; turn_id: string; kind: string }
  | { type: "idea_status"; idea_id: string; status: IdeaStateWire; quote: string; turn_id: string }
  | { type: "session_ready"; session_id: string; chapter_id: string; title: string; ideas: { idea_id: string; label: string; number: string }[]; resumed: boolean }
  | { type: "interrupted"; generation_id: number; examiner_turn_id: string; partial_text: string }
  | { type: "audio_end"; generation_id: number }
  | { type: "report_ready"; session_id: string }
  | { type: "error"; code: string; retryable: boolean }
  | { type: "timing"; stage: string; ms: number };
