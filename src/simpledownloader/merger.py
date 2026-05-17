"""FFmpeg merger — copies already-merged files to the output directory."""

import logging
import re
import shutil
from pathlib import Path
from typing import Optional, Callable

from .config import AppConfig
from .exceptions import DependencyError

logger = logging.getLogger(__name__)


class FFmpegMerger:
    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig()
        self._check_ffmpeg()

    @staticmethod
    def _check_ffmpeg() -> None:
        if not shutil.which("ffmpeg"):
            raise DependencyError(
                "ffmpeg",
                "ffmpeg not found. Please install and add to PATH. "
                "yt-dlp needs it to merge streams.",
            )

    @staticmethod
    def sanitize_filename(title: str) -> str:
        safe = re.sub(r'[<>:"/\\|?*]', "_", title)
        safe = re.sub(r"_+", "_", safe)
        return safe.strip("_")

    def merge_with_fallback(
        self,
        video_path: Path,
        audio_path: Path,
        output_path: Path,
        progress_callback: Optional[Callable] = None,
    ) -> Path:
        """Copy the already-downloaded file to the final output path."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if video_path != output_path:
            shutil.copy2(video_path, output_path)
        if progress_callback:
            progress_callback("File ready")
        return output_path
