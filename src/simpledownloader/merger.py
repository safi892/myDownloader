"""FFmpeg merger service for combining video and audio streams"""

import logging
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from .config import AppConfig
from .exceptions import MergeError, DependencyError

logger = logging.getLogger(__name__)


class FFmpegMerger:
    """Service for merging video and audio streams using FFmpeg"""

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig()
        self._check_ffmpeg()

    def _check_ffmpeg(self) -> None:
        """Verify FFmpeg is available"""
        if not shutil.which("ffmpeg"):
            raise DependencyError(
                "ffmpeg",
                "ffmpeg not found. Please install and add to PATH. "
                "Visit: https://ffmpeg.org/download.html",
            )

        if not shutil.which("ffprobe"):
            logger.warning("ffprobe not found - some features may be limited")

    @staticmethod
    def sanitize_filename(title: str) -> str:
        """Sanitize filename by removing invalid characters"""
        invalid_chars = r'[<>:"/\\|?*]'
        sanitized = re.sub(invalid_chars, "_", title)
        sanitized = re.sub(r"_+", "_", sanitized)
        return sanitized.strip("_")

    @staticmethod
    def get_duration(path: Path) -> Optional[float]:
        """Get duration of media file using ffprobe"""
        try:
            result = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(path),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0 and result.stdout.strip():
                return float(result.stdout.strip())
        except Exception as e:
            logger.warning(f"Could not get duration: {e}")
        return None

    def merge_streams(
        self,
        video_path: Path,
        audio_path: Path,
        output_path: Path,
        progress_callback: Optional[callable] = None,
    ) -> Path:
        """Merge video and audio streams into a single file"""
        if not video_path.exists():
            raise MergeError(f"Video file not found: {video_path}", video_path=str(video_path))

        if not audio_path.exists():
            raise MergeError(f"Audio file not found: {audio_path}", audio_path=str(audio_path))

        output_path.parent.mkdir(parents=True, exist_ok=True)

        if progress_callback:
            progress_callback("Merging video and audio streams...")

        video_duration = self.get_duration(video_path)
        audio_duration = self.get_duration(audio_path)

        logger.info(f"Merging: {video_path} + {audio_path} -> {output_path}")
        logger.info(f"Video duration: {video_duration}s, Audio duration: {audio_duration}s")

        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-i",
            str(audio_path),
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-movflags",
            "+faststart",
            "-progress",
            "pipe:1",
            str(output_path),
        ]

        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )

            while True:
                line = process.stdout.readline()
                if not line and process.poll() is not None:
                    break
                if line:
                    logger.debug(line.strip())

            returncode = process.wait()

            if returncode != 0:
                stderr = process.stderr.read()
                logger.error(f"FFmpeg failed with code {returncode}: {stderr}")
                raise MergeError(
                    f"FFmpeg merge failed (code {returncode})",
                    video_path=str(video_path),
                    audio_path=str(audio_path),
                )

            if output_path.exists() and output_path.stat().st_size > 0:
                logger.info(f"Successfully merged to: {output_path}")
                if progress_callback:
                    progress_callback("Merge completed successfully!")
                return output_path
            else:
                raise MergeError("Merge completed but output file is missing")

        except subprocess.TimeoutExpired:
            raise MergeError(
                "FFmpeg merge timed out",
                video_path=str(video_path),
                audio_path=str(audio_path),
            )
        except FileNotFoundError:
            raise DependencyError("ffmpeg", "ffmpeg not found in PATH")
        except Exception as e:
            logger.exception("Merge failed")
            raise MergeError(
                f"Merge failed: {str(e)}",
                video_path=str(video_path),
                audio_path=str(audio_path),
            )

    def merge_with_fallback(
        self,
        video_path: Path,
        audio_path: Path,
        output_path: Path,
        progress_callback: Optional[callable] = None,
    ) -> Path:
        """Merge with fallback to copy audio codec if aac fails"""
        # Combined stream - just copy the file
        if video_path == audio_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            import shutil
            shutil.copy2(video_path, output_path)
            if progress_callback:
                progress_callback("File ready (combined stream)")
            return output_path

        try:
            return self.merge_streams(video_path, audio_path, output_path, progress_callback)
        except MergeError as e:
            if "aac" in str(e).lower():
                logger.info("AAC encoding failed, trying copy audio codec")
                cmd = [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(video_path),
                    "-i",
                    str(audio_path),
                    "-c:v",
                    "copy",
                    "-c:a",
                    "copy",
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-movflags",
                    "+faststart",
                    str(output_path),
                ]
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=self.config.ffmpeg_timeout)
                if result.returncode == 0:
                    return output_path
            raise