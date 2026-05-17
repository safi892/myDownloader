"""Custom exceptions for SimpleDownloader"""

from typing import Optional


class SimpleDownloaderError(Exception):
    """Base exception for all SimpleDownloader errors"""

    pass


class DependencyError(SimpleDownloaderError):
    """Raised when a required dependency is not found"""

    def __init__(self, tool: str, message: Optional[str] = None):
        self.tool = tool
        self.message = message or f"{tool} is not found. Please install and add to PATH."
        super().__init__(self.message)


class ValidationError(SimpleDownloaderError):
    """Raised when URL validation fails"""

    def __init__(self, url: str, message: Optional[str] = None):
        self.url = url
        self.message = message or f"Invalid URL: {url}"
        super().__init__(self.message)


class DownloadError(SimpleDownloaderError):
    """Raised when download fails"""

    def __init__(self, message: str, url: Optional[str] = None, retry_count: int = 0):
        self.url = url
        self.retry_count = retry_count
        super().__init__(message)


class MergeError(SimpleDownloaderError):
    """Raised when FFmpeg merge fails"""

    def __init__(self, message: str, video_path: Optional[str] = None, audio_path: Optional[str] = None):
        self.video_path = video_path
        self.audio_path = audio_path
        super().__init__(message)


class NetworkError(SimpleDownloaderError):
    """Raised when network operations fail"""

    def __init__(self, message: str, url: Optional[str] = None):
        self.url = url
        super().__init__(message)