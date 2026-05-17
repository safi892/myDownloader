"""Configuration management for SimpleDownloader"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import os


def _default_base() -> Path:
    """Get a writable base directory for downloads/temp"""
    home = Path.home()
    return home / "Downloads" / "SimpleDownloader"


@dataclass
class AppConfig:
    """Application configuration"""

    output_dir: Path = field(default_factory=lambda: _default_base() / "downloads")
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

    def __post_init__(self) -> None:
        self.output_dir = Path(self.output_dir)
        self.temp_dir = Path(self.temp_dir)

    @classmethod
    def from_env(cls) -> "AppConfig":
        """Create config from environment variables"""
        return cls(
            output_dir=Path(os.getenv("DOWNLOAD_DIR", str(_default_base() / "downloads"))),
            temp_dir=Path(os.getenv("TEMP_DIR", str(_default_base() / "temp"))),
            max_retries=int(os.getenv("MAX_RETRIES", "3")),
            retry_delay=float(os.getenv("RETRY_DELAY", "2.0")),
            connection_timeout=int(os.getenv("CONNECTION_TIMEOUT", "30")),
        )


class FormatSelector:
    """Format selection strategies for yt-dlp"""

    @staticmethod
    def best_video_only() -> str:
        """Select best video-only stream (no audio)"""
        return "bestvideo[ext=mp4]/bestvideo[ext=webm]/bestvideo"

    @staticmethod
    def best_audio_only() -> str:
        """Select best audio-only stream"""
        return "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio"

    @staticmethod
    def best_combined() -> str:
        """Select best combined stream (video+audio)"""
        return "best[ext=mp4]/best[ext=webm]/best"

    @staticmethod
    def best_with_quality(quality: str) -> str:
        """Select best with specific quality constraint"""
        quality_map = {
            "4k": "bestvideo[height>=2160]",
            "1080p": "bestvideo[height<=1080]",
            "720p": "bestvideo[height<=720]",
            "480p": "bestvideo[height<=480]",
        }
        base = quality_map.get(quality.lower(), "bestvideo")
        return f"{base}+bestaudio/best"