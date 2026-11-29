"""Where server.data keeps its files, and the TLS context for NCERT/DIKSHA. Owner: Rushil.

Settings are per package (plan merge rules). The content DB sits next to the app's own SQLite file
(DATABASE_PATH, /data/masterji.sqlite in the image, so on the mounted volume), else under var/.
Both places are outside git: no book text ever goes in git (NCERT terms).
"""

import os
import ssl
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]  # repo root
HERE = Path(__file__).resolve().parent
CERTS = HERE / "certs"


def _default_content_db() -> Path:
    app_db = os.environ.get("DATABASE_PATH")
    return (
        Path(app_db).resolve().parent / "content.sqlite"
        if app_db
        else ROOT / "var" / "content.sqlite"
    )


class DataSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MASTERJI_", extra="ignore")

    # catalogue + sections; read-only for the app
    content_db: Path = Field(default_factory=_default_content_db)
    data_cache: Path = ROOT / "var" / "data-cache"  # DIKSHA responses, NCERT index, transient PDFs


SETTINGS = DataSettings()
CACHE_DIR = SETTINGS.data_cache
OUT_DIR = CACHE_DIR / "out"


@lru_cache(maxsize=1)
def ssl_context() -> ssl.SSLContext:
    """certifi's roots plus the few public roots it still lacks (certs/*.pem).

    ncert.nic.in chains to Let's Encrypt "ISRG Root YE", which certifi 2026.11.20 doesn't ship yet.
    """
    import certifi

    ctx = ssl.create_default_context(cafile=certifi.where())
    for pem in sorted(CERTS.glob("*.pem")):
        ctx.load_verify_locations(cafile=str(pem))
    return ctx
