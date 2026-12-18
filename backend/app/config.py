"""Runtime configuration. Everything is local; nothing here is secret."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
HOST = "127.0.0.1"  # never exposed beyond this machine
INSTAGRAM_URL = "https://www.instagram.com"


@dataclass
class Timing:
    """Seconds. Tests shrink these; the defaults are for the real site."""

    poll: float = 0.25
    settle: float = 0.7
    scroll_wait: float = 1.2
    load_timeout: float = 8.0
    nav_timeout: float = 45.0
    ui_timeout: float = 6.0
    verify_timeout: float = 10.0
    top_confirm_rounds: int = 4
    monitor: float = 3.0


@dataclass
class Config:
    data_dir: Path = field(default_factory=lambda: ROOT / "data")
    port: int = 8765
    demo: bool = False
    base_url: str = INSTAGRAM_URL
    headless: bool = False
    timing: Timing = field(default_factory=Timing)

    def __post_init__(self) -> None:
        host = urlparse(self.base_url).hostname or ""
        if host != "www.instagram.com" and host != "127.0.0.1":
            raise ValueError("base_url must be Instagram or the local demo page")

    @property
    def db_path(self) -> Path:
        return self.data_dir / ("demo.db" if self.demo else "cleaner.db")

    @property
    def profile_dir(self) -> Path:
        return self.data_dir / ("demo-profile" if self.demo else "browser-profile")

    @classmethod
    def from_env(cls) -> "Config":
        port = int(os.environ.get("IDC_PORT", "8765"))
        demo = os.environ.get("IDC_DEMO") == "1"
        return cls(
            data_dir=Path(os.environ.get("IDC_DATA_DIR", str(ROOT / "data"))),
            port=port,
            demo=demo,
            base_url=f"http://{HOST}:{port}/mock" if demo else INSTAGRAM_URL,
            headless=os.environ.get("IDC_HEADLESS") == "1",
        )
