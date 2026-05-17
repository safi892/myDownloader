"""SimpleDownloader - YouTube Video & Playlist Downloader"""

__version__ = "1.0.0"
__author__ = "Developer"

from simpledownloader.downloader import DownloadEngine
from simpledownloader.merger import FFmpegMerger
from simpledownloader.exceptions import (
    DependencyError,
    DownloadError,
    MergeError,
    ValidationError,
)

__all__ = [
    "DownloadEngine",
    "FFmpegMerger",
    "DependencyError",
    "DownloadError",
    "MergeError",
    "ValidationError",
]