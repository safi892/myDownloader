"""Configuration management for SimpleDownloader"""

import json
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional


SETTINGS_FILE = Path.home() / ".simpledownloader.json"


def _default_base() -> Path:
    return Path.home() / "Downloads" / "SimpleDownloader"


def _load_settings() -> dict:
    try:
        if SETTINGS_FILE.exists():
            with open(SETTINGS_FILE) as f:
                return json.load(f)
    except Exception:
        pass
    return {}


def _save_settings(data: dict) -> None:
    try:
        with open(SETTINGS_FILE, "w") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass


@dataclass
class AppConfig:
    output_dir: Path = field(default_factory=lambda: Path(_load_settings().get("output_dir", str(_default_base() / "downloads"))))
    temp_dir: Path = field(default_factory=lambda: _default_base() / "temp")
    max_retries: int = 3
    retry_delay: float = 2.0
    connection_timeout: int = 30
    ffmpeg_timeout: int = 600

    preferred_container: str = "mp4"
    preferred_video_codec: Optional[str] = None
    preferred_audio_codec: Optional[str] = None

    playlist_create_subfolder: bool = True
    max_concurrent_downloads: int = 1
    concurrent_fragment_downloads: int = 3
    max_log_lines: int = 500

    quality: Optional[str] = field(default_factory=lambda: _load_settings().get("quality"))

    def __post_init__(self) -> None:
        self.output_dir = Path(self.output_dir)
        self.temp_dir = Path(self.temp_dir)

    def save(self) -> None:
        _save_settings({
            "output_dir": str(self.output_dir),
            "quality": self.quality,
        })

    @classmethod
    def from_env(cls) -> "AppConfig":
        s = _load_settings()
        return cls(
            output_dir=Path(os.getenv("DOWNLOAD_DIR", s.get("output_dir", str(_default_base() / "downloads")))),
            temp_dir=Path(os.getenv("TEMP_DIR", str(_default_base() / "temp"))),
            max_retries=int(os.getenv("MAX_RETRIES", "3")),
            retry_delay=float(os.getenv("RETRY_DELAY", "2.0")),
            connection_timeout=int(os.getenv("CONNECTION_TIMEOUT", "30")),
            quality=s.get("quality"),
        )
