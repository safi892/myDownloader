"""Core download engine using yt-dlp - Memory optimized"""

import gc
import logging
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Generator, Optional, Tuple

import yt_dlp

from .config import AppConfig
from .exceptions import (
    DependencyError,
    DownloadError,
    ValidationError,
)

# Ensure SSL certs work in bundled app
if not os.environ.get("SSL_CERT_FILE") and not os.environ.get("REQUESTS_CA_BUNDLE"):
    for cert_path in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem"):
        if os.path.exists(cert_path):
            os.environ.setdefault("SSL_CERT_FILE", cert_path)
            break

logger = logging.getLogger(__name__)

QualityOption = Optional[str]


@dataclass
class VideoInfo:
    """Video metadata information"""

    id: str
    title: str
    url: str
    is_playlist: bool = False
    playlist_index: Optional[int] = None
    playlist_title: Optional[str] = None
    duration: Optional[int] = None
    thumbnail: Optional[str] = None


@dataclass
class FormatInfo:
    """Format information from yt-dlp"""

    format_id: str
    ext: str
    resolution: Optional[str]
    filesize: Optional[int]
    vcodec: Optional[str]
    acodec: Optional[str]
    height: Optional[int]


class DownloadEngine:
    """Main download engine for handling YouTube downloads - Memory optimized"""

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig()
        self._ensure_dependencies()
        self._setup_temp_dir()
        # Optimization 6: Reuse yt-dlp instance
        self._ydl = self._create_ydl_instance()

    def _create_ydl_instance(self, extra_opts: Optional[dict] = None) -> yt_dlp.YoutubeDL:
        """Create yt-dlp instance with shared options"""
        opts = {
            "quiet": True,
            "no_warnings": True,
            "cachedir": False,
            "nocheckcertificate": True,
            "no_color": True,
            "http_headers": {"User-Agent": "Mozilla/5.0"},
        }
        if extra_opts:
            opts.update(extra_opts)
        return yt_dlp.YoutubeDL(opts)

    def _ensure_dependencies(self) -> None:
        """Check if required dependencies are available"""
        try:
            import yt_dlp  # noqa: F401
        except ImportError:
            raise DependencyError("yt-dlp", "yt-dlp not found. Please install: pip install yt-dlp")
        if not shutil.which("ffmpeg") and not shutil.which("ffmpeg.exe"):
            raise DependencyError("ffmpeg", "ffmpeg not found. Please install and add to PATH.")

    def _setup_temp_dir(self) -> None:
        """Ensure temp directory exists"""
        self.config.temp_dir.mkdir(parents=True, exist_ok=True)

    def __del__(self):
        """Cleanup yt-dlp instance"""
        if hasattr(self, "_ydl"):
            del self._ydl

    @staticmethod
    def is_valid_youtube_url(url: str) -> bool:
        """Validate if URL is a valid YouTube URL"""
        youtube_patterns = [
            r"(?:https?://)?(?:www\.)?youtube\.com/watch\?v=[\w-]+",
            r"(?:https?://)?(?:www\.)?youtu\.be/[\w-]+",
            r"(?:https?://)?(?:www\.)?youtube\.com/playlist\?list=[\w-]+",
            r"(?:https?://)?(?:www\.)?youtube\.com/v/[\w-]+",
            r"(?:https?://)?(?:www\.)?youtube\.com/shorts/[\w-]+",
        ]
        return any(re.match(pattern, url) for pattern in youtube_patterns)

    @staticmethod
    def is_playlist_url(url: str) -> bool:
        """Check if URL is a playlist"""
        return bool(re.search(r"playlist\?list=[\w-]+", url))

    def get_video_info(self, url: str) -> VideoInfo:
        """Extract video/playlist information using shared instance"""
        try:
            info = self._ydl.extract_info(url, download=False)

            if not info:
                raise ValidationError(url, "Could not extract video information")

            if info.get("_type") == "playlist":
                result = VideoInfo(
                    id=info.get("id", ""),
                    title=info.get("title", "Unknown Playlist"),
                    url=url,
                    is_playlist=True,
                    playlist_title=info.get("title"),
                )
            else:
                result = VideoInfo(
                    id=info.get("id", ""),
                    title=info.get("title", "Unknown"),
                    url=url,
                    is_playlist=False,
                    duration=info.get("duration"),
                    thumbnail=info.get("thumbnail"),
                )

            del info
            return result

        except yt_dlp.utils.DownloadError as e:
            raise ValidationError(url, str(e))
        except Exception as e:
            logger.exception("Failed to extract video info")
            raise ValidationError(url, f"Failed to extract info: {str(e)}")

    def iter_playlist_videos(self, url: str) -> Generator[VideoInfo, None, None]:
        """Optimization 3: Generator for playlist - yields videos one at a time"""
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": False,
        }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)

                if not info or info.get("_type") != "playlist":
                    return

                playlist_title = info.get("title")
                entries = info.get("entries", [])

                for idx, entry in enumerate(entries, start=1):
                    if entry:
                        video = VideoInfo(
                            id=entry.get("id", ""),
                            title=entry.get("title", "Unknown"),
                            url=entry.get("webpage_url", ""),
                            is_playlist=False,
                            playlist_index=idx,
                            playlist_title=playlist_title,
                            duration=entry.get("duration"),
                        )
                        yield video
                        # Optimization 4: Explicit del + gc after each iteration
                        del entry
                        gc.collect()

                del entries
                del info

        except Exception as e:
            logger.exception("Failed to extract playlist")
            raise DownloadError(f"Failed to extract playlist: {str(e)}", url=url)

    def get_playlist_videos(self, url: str) -> list[VideoInfo]:
        """Get all video URLs from a playlist (backwards compatible)"""
        return list(self.iter_playlist_videos(url))

    def get_best_formats(
        self, url: str, quality: QualityOption = None
    ) -> Tuple[Optional[FormatInfo], Optional[FormatInfo]]:
        """Get best video-only and audio-only formats (falls back to combined)"""
        height_limits = {
            "4k": 2160,
            "1080p": 1080,
            "720p": 720,
            "480p": 480,
        }
        height_limit = height_limits.get(quality.lower() if quality else "best", 0) if quality else 0

        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "nocheckcertificate": True,
        }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                formats = info.get("formats", [])

                video_format = None
                audio_format = None
                combined_format = None

                for fmt in formats:
                    vcodec = fmt.get("vcodec", "")
                    acodec = fmt.get("acodec", "")
                    height = fmt.get("height", 0) or 0

                    # Video-only (no audio track)
                    if vcodec and vcodec != "none" and (acodec == "none" or not acodec):
                        if height_limit and height > height_limit:
                            continue
                        if video_format is None or height > (video_format.height or 0):
                            video_format = FormatInfo(
                                format_id=fmt.get("format_id", ""),
                                ext=fmt.get("ext", ""),
                                resolution=fmt.get("resolution"),
                                filesize=fmt.get("filesize"),
                                vcodec=vcodec,
                                acodec="none",
                                height=height,
                            )

                    # Audio-only (no video track)
                    elif acodec and acodec != "none" and (vcodec == "none" or not vcodec):
                        if audio_format is None:
                            audio_format = FormatInfo(
                                format_id=fmt.get("format_id", ""),
                                ext=fmt.get("ext", ""),
                                resolution=fmt.get("resolution"),
                                filesize=fmt.get("filesize"),
                                vcodec="none",
                                acodec=acodec,
                                height=None,
                            )

                    # Combined (both video and audio)
                    elif vcodec and vcodec != "none" and acodec and acodec != "none":
                        if height_limit and height > height_limit:
                            continue
                        if combined_format is None or height > (combined_format.height or 0):
                            combined_format = FormatInfo(
                                format_id=fmt.get("format_id", ""),
                                ext=fmt.get("ext", ""),
                                resolution=fmt.get("resolution"),
                                filesize=fmt.get("filesize"),
                                vcodec=vcodec,
                                acodec=acodec,
                                height=height,
                            )

                del formats, info
                gc.collect()

            # If no separate video/audio found, use combined as both
            if not video_format and not audio_format and combined_format:
                return combined_format, combined_format

            return video_format, audio_format

        except Exception as e:
            logger.warning(f"Could not get format info: {e}")
            return None, None

    def _create_progress_hook(
        self,
        progress_callback: Optional[Callable[[str, float], None]],
        base_progress: float = 0.0,
        progress_range: float = 0.5,
    ) -> Optional[Callable[[dict], None]]:
        """Create a progress hook for yt-dlp that converts to 0-1 range"""
        if not progress_callback:
            return None

        total_bytes = None

        def hook(d: dict) -> None:
            nonlocal total_bytes
            status = d.get("status", "")

            if status == "downloading":
                if total_bytes is None:
                    total_bytes = d.get("total_bytes") or d.get("total_bytes_estimate", 0)

                if total_bytes:
                    downloaded = d.get("downloaded_bytes", 0)
                    progress = base_progress + (downloaded / total_bytes) * progress_range
                    progress_callback(f"Downloading... {int(progress * 100)}%", progress)
                else:
                    progress_callback(f"Downloading... (calculating)", base_progress + progress_range / 2)

            elif status == "finished":
                progress_callback("Download complete", base_progress + progress_range)

        return hook

    def download_stream(
        self,
        url: str,
        format_id: str,
        output_path: Path,
        progress_callback: Optional[Callable[[str, float], None]] = None,
        base_progress: float = 0.0,
    ) -> Path:
        """Download a single stream (video or audio)"""
        progress_hook = self._create_progress_hook(progress_callback, base_progress, 0.4)

        ydl_opts = {
            "format": format_id,
            "outtmpl": str(output_path.with_suffix(".%(ext)s")),
            "quiet": False,
            "no_warnings": False,
            "progress_hooks": [progress_hook] if progress_hook else [],
            "concurrent_fragment_downloads": self.config.concurrent_fragment_downloads,
            "http_chunk_size": 10485760,
            "cachedir": False,
            "nocheckcertificate": True,
        }

        max_retries = self.config.max_retries
        retry_delay = self.config.retry_delay

        for attempt in range(max_retries):
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    ydl.download([url])

                downloaded_files = list(output_path.parent.glob(output_path.stem + ".*"))
                if downloaded_files:
                    return downloaded_files[0]

                raise DownloadError(f"Download completed but file not found", url=url)

            except yt_dlp.utils.DownloadError as e:
                if attempt < max_retries - 1:
                    logger.warning(f"Download failed (attempt {attempt + 1}/{max_retries}): {e}")
                    time.sleep(retry_delay * (attempt + 1))
                else:
                    raise DownloadError(f"Download failed after {max_retries} attempts: {e}", url=url)

            except Exception as e:
                logger.exception("Download failed")
                raise DownloadError(f"Unexpected error: {e}", url=url)

        raise DownloadError("Download failed - max retries exceeded", url=url)

    def download_video_streams(
        self,
        url: str,
        video_title: str,
        quality: QualityOption = None,
        progress_callback: Optional[Callable[[str, float], None]] = None,
    ) -> Tuple[Path, Path]:
        """Download video and audio streams (handles combined streams too)"""
        temp_prefix = self.config.temp_dir / f"{video_title[:50]}_{int(time.time())}"

        video_path = temp_prefix.with_name(f"{temp_prefix.name}_video")
        audio_path = temp_prefix.with_name(f"{temp_prefix.name}_audio")

        video_format, audio_format = self.get_best_formats(url, quality)

        is_combined = (
            video_format is not None
            and audio_format is not None
            and video_format.format_id == audio_format.format_id
        )

        if is_combined:
            if progress_callback:
                progress_callback(f"Downloading {quality or 'best'}...", 0.05)
            downloaded = self.download_stream(
                url, video_format.format_id, video_path,
                progress_callback=progress_callback,
                base_progress=0.05,
            )
            del video_format, audio_format
            gc.collect()
            return downloaded, downloaded

        if progress_callback:
            progress_callback(f"Downloading video ({quality or 'best'})...", 0.05)

        if video_format:
            downloaded_video = self.download_stream(
                url, video_format.format_id, video_path,
                progress_callback=progress_callback,
                base_progress=0.05,
            )
        else:
            raise DownloadError("Could not find suitable video format", url=url)

        if progress_callback:
            progress_callback("Downloading audio...", 0.5)

        if audio_format:
            downloaded_audio = self.download_stream(
                url, audio_format.format_id, audio_path,
                progress_callback=progress_callback,
                base_progress=0.5,
            )
        else:
            raise DownloadError("Could not find suitable audio format", url=url)

        if progress_callback:
            progress_callback("Merging streams...", 0.9)

        del video_format, audio_format
        gc.collect()

        return downloaded_video, downloaded_audio

    def cleanup_temp_files(self, *paths: Path) -> None:
        """Clean up temporary files and trigger garbage collection"""
        for path in paths:
            try:
                if path.exists():
                    path.unlink()
                    logger.debug(f"Cleaned up: {path}")
            except Exception as e:
                logger.warning(f"Failed to clean up {path}: {e}")

        gc.collect()
        logger.debug("Garbage collection triggered after cleanup")