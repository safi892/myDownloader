"""Core download engine using yt-dlp"""

import glob as glob_module
import logging
import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Generator, List, Optional, Tuple

import yt_dlp

from .config import AppConfig
from .exceptions import (
    DependencyError,
    DownloadError,
    ValidationError,
)

SSL_CERT_PATHS = ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem")
if not os.environ.get("SSL_CERT_FILE") and not os.environ.get("REQUESTS_CA_BUNDLE"):
    for p in SSL_CERT_PATHS:
        if os.path.exists(p):
            os.environ.setdefault("SSL_CERT_FILE", p)
            break

logger = logging.getLogger(__name__)

QualityOption = Optional[str]


@dataclass
class VideoInfo:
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
    format_id: str
    ext: str
    resolution: Optional[str]
    filesize: Optional[int]
    vcodec: Optional[str]
    acodec: Optional[str]
    height: Optional[int]


def _check_disk_space(output_path: Path, estimated_bytes: int) -> None:
    try:
        usage = shutil.disk_usage(output_path.parent if not output_path.exists() else output_path)
        if usage.free < estimated_bytes * 1.5:
            raise DownloadError(
                f"Low disk space: {usage.free // 1024 // 1024}MB free, "
                f"need ~{estimated_bytes * 1.5 // 1024 // 1024}MB"
            )
    except OSError:
        pass


def _resolve_output_path(output_dir: Path, title: str, ext: str) -> Path:
    safe = re.sub(r'[<>:"/\\|?*]', "_", title)
    safe = re.sub(r"_+", "_", safe).strip("_")
    base = output_dir / f"{safe}.{ext}"
    if not base.exists():
        return base
    for i in range(1, 100):
        candidate = output_dir / f"{safe} ({i}).{ext}"
        if not candidate.exists():
            return candidate
    return base


class DownloadEngine:
    """Main download engine — optimized, safe, production-ready"""

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig()
        self._ensure_dependencies()
        self.config.temp_dir.mkdir(parents=True, exist_ok=True)
        self._ydl = self._create_ydl_instance()

    def _create_ydl_instance(self, extra_opts: Optional[dict] = None) -> yt_dlp.YoutubeDL:
        opts = {
            "quiet": True,
            "no_warnings": True,
            "cachedir": False,
            "no_color": True,
            "http_headers": {"User-Agent": "Mozilla/5.0"},
        }
        if extra_opts:
            opts.update(extra_opts)
        return yt_dlp.YoutubeDL(opts)

    def close(self) -> None:
        if hasattr(self, "_ydl") and self._ydl is not None:
            try:
                self._ydl.params = {}
                del self._ydl
            except Exception:
                pass
            self._ydl = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _ensure_dependencies(self) -> None:
        try:
            import yt_dlp  # noqa: F401
        except ImportError:
            raise DependencyError("yt-dlp", "yt-dlp not found. Please install: pip install yt-dlp")
        if not shutil.which("ffmpeg") and not shutil.which("ffmpeg.exe"):
            raise DependencyError("ffmpeg", "ffmpeg not found. Please install and add to PATH.")

    @staticmethod
    def is_valid_youtube_url(url: str) -> bool:
        patterns = [
            r"(?:https?://)?(?:www\.)?youtube\.com/watch\?v=[\w-]+",
            r"(?:https?://)?(?:www\.)?youtu\.be/[\w-]+",
            r"(?:https?://)?(?:www\.)?youtube\.com/playlist\?list=[\w-]+",
            r"(?:https?://)?(?:www\.)?youtube\.com/v/[\w-]+",
            r"(?:https?://)?(?:www\.)?youtube\.com/shorts/[\w-]+",
            r"(?:https?://)?(?:www\.)?youtube\.com/embed/[\w-]+",
            r"(?:https?://)?(?:www\.)?music\.youtube\.com/watch\?v=[\w-]+",
            r"(?:https?://)?m\.youtube\.com/watch\?v=[\w-]+",
        ]
        return any(re.match(p, url) for p in patterns)

    @staticmethod
    def is_playlist_url(url: str) -> bool:
        return "list=" in url

    @staticmethod
    def _format_selector_spec(quality: QualityOption) -> str:
        if not quality or quality.lower() == "best":
            return "bv*+ba/b"
        limits = {"4k": 2160, "1080p": 1080, "720p": 720, "480p": 480}
        h = limits.get(quality.lower(), 1080)
        return f"bv*[height<={h}]+ba/b[height<={h}]"

    def extract_info(self, url: str) -> dict:
        try:
            info = self._ydl.extract_info(url, download=False)
            if not info:
                raise ValidationError(url, "Could not extract video information")
            return info
        except yt_dlp.utils.DownloadError as e:
            raise ValidationError(url, str(e))

    def get_video_info(self, url: str) -> VideoInfo:
        info = self.extract_info(url)
        if info.get("_type") == "playlist":
            return VideoInfo(
                id=info.get("id", ""),
                title=info.get("title", "Unknown Playlist"),
                url=url,
                is_playlist=True,
                playlist_title=info.get("title"),
            )
        return VideoInfo(
            id=info.get("id", ""),
            title=info.get("title", "Unknown"),
            url=url,
            is_playlist=False,
            duration=info.get("duration"),
            thumbnail=info.get("thumbnail"),
        )

    def iter_playlist_videos(self, url: str) -> Generator[VideoInfo, None, None]:
        # Extract playlist ID if present to ensure yt-dlp extracts the playlist
        match = re.search(r"[&?]list=([^&]+)", url)
        if match:
            url = f"https://www.youtube.com/playlist?list={match.group(1)}"

        ydl_opts = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist"}
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if not info or info.get("_type") != "playlist":
                    logger.warning("URL did not resolve to a playlist")
                    return
                playlist_title = info.get("title")
                entries = info.get("entries", [])
                if not entries:
                    logger.warning("Playlist returned 0 entries")
                    return
                for idx, entry in enumerate(entries, start=1):
                    if not entry:
                        continue
                    vid_id = entry.get("id", "")
                    video_url = (
                        entry.get("url")
                        or entry.get("webpage_url")
                        or f"https://www.youtube.com/watch?v={vid_id}"
                    )
                    thumb = entry.get("thumbnail")
                    duration = entry.get("duration")
                    yield VideoInfo(
                        id=vid_id,
                        title=entry.get("title", "Unknown"),
                        url=video_url,
                        is_playlist=False,
                        playlist_index=idx,
                        playlist_title=playlist_title,
                        duration=duration,
                        thumbnail=thumb,
                    )
        except Exception as e:
            logger.exception("Failed to extract playlist")
            raise DownloadError(f"Failed to extract playlist: {str(e)}", url=url)

    def get_playlist_videos(self, url: str) -> list[VideoInfo]:
        return list(self.iter_playlist_videos(url))

    def download_video_streams(
        self,
        url: str,
        video_title: str,
        quality: QualityOption = None,
        progress_callback: Optional[Callable[[str, float], None]] = None,
    ) -> Tuple[Path, Path]:
        """Download video (yt-dlp handles format selection + merge internally).
        Returns (same_path, same_path) — always a single combined file."""
        fmt_spec = self._format_selector_spec(quality)
        now = int(time.time())
        prefix = self.config.temp_dir / f"{video_title[:50]}_{now}"
        output_path = prefix.with_suffix(f".%(ext)s")

        if progress_callback:
            progress_callback(f"Downloading {quality or 'best'}...", 0.05)

        total_bytes = [0]

        def hook(d: dict) -> None:
            if not progress_callback:
                return
            status = d.get("status", "")
            if status == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate", 0)
                speed_val = d.get("_speed_str")
                eta_val = d.get("_eta_str")
                extra = []
                if speed_val:
                    extra.append(speed_val.strip())
                if eta_val:
                    extra.append(f"ETA {eta_val.strip()}")
                extra_str = f" ({' | '.join(extra)})" if extra else ""

                if total:
                    total_bytes[0] = total
                    downloaded = d.get("downloaded_bytes", 0)
                    pct = min(int(downloaded / total * 100), 99)
                    progress_callback(f"Downloading... {pct}%{extra_str}", downloaded / total)
                else:
                    progress_callback(f"Downloading... (estimating){extra_str}", 0.5)
            elif status == "finished":
                progress_callback("Processing...", 0.95)

        ydl_opts = {
            "format": fmt_spec,
            "outtmpl": str(output_path),
            "quiet": False,
            "no_warnings": False,
            "progress_hooks": [hook] if progress_callback else [],
            "concurrent_fragment_downloads": self.config.concurrent_fragment_downloads,
            "http_chunk_size": 10485760,
            "cachedir": False,
            "continuedl": True,
            "nopart": True,
            "windowsfilenames": False,
        }

        max_retries = self.config.max_retries
        retry_delay = self.config.retry_delay

        for attempt in range(max_retries):
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    ydl.download([url])
                ext_glob = prefix.with_suffix(".*")
                escaped = glob_module.escape(prefix.name) + ".*"
                found = sorted(ext_glob.parent.glob(escaped))
                if found:
                    f = found[0]
                    if progress_callback:
                        progress_callback("Download complete", 1.0)
                    return f, f
                raise DownloadError("File not found after download", url=url)
            except yt_dlp.utils.DownloadError as e:
                if attempt < max_retries - 1:
                    wait = retry_delay * (attempt + 1)
                    logger.warning(f"Download failed (attempt {attempt + 1}/{max_retries}): {e}, retrying in {wait}s")
                    time.sleep(wait)
                else:
                    raise DownloadError(f"Download failed after {max_retries} attempts", url=url)

        raise DownloadError("Download failed - max retries exceeded", url=url)

    def cleanup_temp_files(self, *paths: Path) -> None:
        for path in paths:
            try:
                if path and path.exists():
                    path.unlink()
            except Exception as e:
                logger.warning(f"Failed to clean up {path}: {e}")
