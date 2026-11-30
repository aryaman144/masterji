"""Every environment variable, its default and its effect. Owner: Aryaman. Mirrored in .env.example.

All are optional. With no SARVAM_API_KEY the app runs in sample mode.
"""

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    sarvam_api_key: str = ""  # set = live voice
    sarvam_api_keys: str = ""  # key cycler: more Sarvam keys, comma-separated, merged in
    deepgram_api_key: str = ""  # set = Deepgram STT failover behind Sarvam
    voice_transport: Literal["realtime", "rest"] = "realtime"  # rest = the 6 pm fallback
    sarvam_stt_endpointing: Literal["manual", "vad"] = "manual"  # manual = taps end turns
    sarvam_tts_voice: str = ""  # empty = per-language default in server/voice/services.py (D14)
    safety_silence_secs: float = (
        6.0  # #26: auto-finish after this much silence (3 s cut 17 of 57 turns)
    )
    nudge_secs: float = 6.0  # nudge if no speech this long after tap_start
    explain_max_secs: float = 90.0  # hard cap on the explain turn
    database_path: str = "var/masterji.sqlite"  # SQLite on the mounted volume
    judge_delay_ms: int = 0  # FakeGrader only: simulated LLM time (Task 7)
    session_cap_secs: float = 3600.0  # D51/D58: finish the current section, then end
    idle_timeout_secs: float = 600.0  # #1 backstop: end a viva with no activity this long
    # Judge LLM (D59). Live judge only when the voice is live AND llm_api_key is set;
    # otherwise the FakeGrader's recorded verdicts are used.
    llm_provider: str = ""  # "groq" is the only one wired
    llm_model: str = "openai/gpt-oss-120b"
    llm_api_key: str = ""
    llm_api_keys: str = ""  # key cycler: more Groq keys, comma-separated, merged with llm_api_key
    # One try on this model when every key is rate-limited on llm_model (its limits are separate).
    llm_fallback_model: str = "openai/gpt-oss-20b"
    llm_reasoning_effort: Literal["low", "medium", "high"] = "low"  # the judge (critical path)
    # Openers are written off the critical path; at low they stated the answer (30 Nov probe).
    llm_opener_reasoning_effort: Literal["low", "medium", "high"] = "medium"
    llm_deadline_secs: float = 4.0  # both attempts together; the judge budget is 2.5 s (D60)

    @property
    def mode(self) -> Literal["live", "sample"]:
        return "live" if self.sarvam_keys else "sample"

    @property
    def llm_keys(self) -> list[str]:
        keys = (k.strip() for k in [self.llm_api_key, *self.llm_api_keys.split(",")])
        return list(dict.fromkeys(k for k in keys if k))

    @property
    def sarvam_keys(self) -> list[str]:
        """Every Sarvam key: SARVAM_API_KEY and SARVAM_API_KEYS, both comma-separated."""
        raw = f"{self.sarvam_api_key},{self.sarvam_api_keys}".split(",")
        return list(dict.fromkeys(k.strip() for k in raw if k.strip()))
