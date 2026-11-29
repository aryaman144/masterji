"""Every environment variable, its default and its effect. Owner: Aryaman. Mirrored in .env.example.

All are optional. With no SARVAM_API_KEY the app runs in sample mode.
"""

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    sarvam_api_key: str = ""  # set = live voice
    deepgram_api_key: str = ""  # set = Deepgram STT failover behind Sarvam
    voice_transport: Literal["realtime", "rest"] = "realtime"  # rest = the 6 pm fallback
    sarvam_stt_endpointing: Literal["manual", "vad"] = "manual"  # manual = taps end turns
    sarvam_tts_voice: str = ""  # empty = per-language default in server/voice/services.py (D14)
    safety_silence_secs: float = 3.0  # auto-finish after this much silence following speech
    nudge_secs: float = 6.0  # nudge if no speech this long after tap_start
    explain_max_secs: float = 90.0  # hard cap on the explain turn
    database_path: str = "var/masterji.sqlite"  # SQLite on the mounted volume
    judge_delay_ms: int = 0  # FakeGrader only: simulated LLM time (Task 7)
    session_cap_secs: float = 3600.0  # D51/D58: finish the current section, then end

    @property
    def mode(self) -> Literal["live", "sample"]:
        return "live" if self.sarvam_api_key else "sample"
