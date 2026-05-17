"""GUI application for SimpleDownloader"""

import gc
import logging
import queue
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Optional, List

import customtkinter as ctk
from tkinter import filedialog

from .config import AppConfig
from .downloader import DownloadEngine, VideoInfo
from .exceptions import SimpleDownloaderError, DependencyError
from .merger import FFmpegMerger

logger = logging.getLogger(__name__)

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class LogEmitter(logging.Handler):
    """Custom logging handler that emits to GUI"""

    def __init__(self, queue: queue.Queue):
        super().__init__()
        self.queue = queue

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            self.queue.put(("log", msg))
        except Exception:
            self.handleError(record)


class SimpleDownloaderGUI(ctk.CTk):
    """Main GUI application"""

    def __init__(self):
        super().__init__()

        self.title("SimpleDownloader - YouTube Downloader")
        self.geometry("800x650")
        self.resizable(False, False)

        self.config = AppConfig()
        self.download_engine: Optional[DownloadEngine] = None
        self.merger: Optional[FFmpegMerger] = None

        self.log_queue: queue.Queue = queue.Queue()
        self.download_thread: Optional[threading.Thread] = None
        self.log_text: Optional[ctk.CTkTextbox] = None

        self._setup_logging()
        self._create_widgets()
        self._check_dependencies()
        self._start_log_poll()

    def _setup_logging(self) -> None:
        """Configure logging with GUI emitter"""
        self.log_handler = LogEmitter(self.log_queue)
        self.log_handler.setFormatter(
            logging.Formatter("%(asctime)s - %(levelname)s - %(message)s", datefmt="%H:%M:%S")
        )
        logger.addHandler(self.log_handler)
        logger.setLevel(logging.INFO)

    def _check_dependencies(self) -> None:
        """Verify required dependencies"""
        try:
            self.download_engine = DownloadEngine(self.config)
            self.merger = FFmpegMerger(self.config)
            self._log("Dependencies OK - Ready to download")
        except DependencyError as e:
            self._log(f"ERROR: {e.message}", level="error")
            self.status_label.configure(text="Dependency Error", text_color="red")

    def _require_engine(self) -> bool:
        """Ensure download engine is initialized before proceeding"""
        if self.download_engine is None or self.merger is None:
            self._log("ERROR: Dependencies not initialized. Check logs above.", level="error")
            self.status_label.configure(text="Dependency Error", text_color="red")
            return False
        return True

    def _create_widgets(self) -> None:
        """Create all GUI widgets"""
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(6, weight=1)

        title_label = ctk.CTkLabel(
            self,
            text="YouTube Video & Playlist Downloader",
            font=ctk.CTkFont(size=20, weight="bold"),
        )
        title_label.grid(row=0, column=0, padx=20, pady=(20, 10))

        url_label = ctk.CTkLabel(self, text="Paste YouTube URL:")
        url_label.grid(row=1, column=0, padx=20, pady=(10, 5), sticky="w")

        self.url_entry = ctk.CTkEntry(
            self,
            placeholder_text="https://www.youtube.com/watch?v=... or playlist URL",
            width=600,
        )
        self.url_entry.grid(row=2, column=0, padx=20, pady=5)

        settings_frame = ctk.CTkFrame(self, fg_color="transparent")
        settings_frame.grid(row=3, column=0, padx=20, pady=(10, 5), sticky="ew")
        settings_frame.grid_columnconfigure(1, weight=1)
        settings_frame.grid_columnconfigure(3, weight=1)
        settings_frame.grid_columnconfigure(5, weight=1)

        quality_label = ctk.CTkLabel(settings_frame, text="Quality:")
        quality_label.grid(row=0, column=0, padx=(0, 10), sticky="w")

        self.quality_var = ctk.StringVar(value="Best")
        self.quality_dropdown = ctk.CTkOptionMenu(
            settings_frame,
            values=["Best", "4K", "1080p", "720p", "480p"],
            variable=self.quality_var,
            width=100,
        )
        self.quality_dropdown.grid(row=0, column=1, padx=(0, 20), sticky="w")

        concurrent_label = ctk.CTkLabel(settings_frame, text="Concurrent:")
        concurrent_label.grid(row=0, column=2, padx=(20, 10), sticky="w")

        self.concurrent_var = ctk.StringVar(value="1")
        self.concurrent_dropdown = ctk.CTkOptionMenu(
            settings_frame,
            values=["1", "2", "3", "5"],
            variable=self.concurrent_var,
            width=60,
        )
        self.concurrent_dropdown.grid(row=0, column=3, padx=(0, 20), sticky="w")

        output_label = ctk.CTkLabel(settings_frame, text="Output:")
        output_label.grid(row=0, column=4, padx=(20, 10), sticky="w")

        self.output_entry = ctk.CTkEntry(settings_frame, width=250)
        self.output_entry.insert(0, str(self.config.output_dir))
        self.output_entry.grid(row=0, column=5, padx=(0, 10), pady=5)

        self.browse_btn = ctk.CTkButton(
            settings_frame,
            text="Browse",
            width=80,
            command=self._browse_output,
        )
        self.browse_btn.grid(row=0, column=6, pady=5)

        progress_frame = ctk.CTkFrame(self, fg_color="transparent")
        progress_frame.grid(row=4, column=0, padx=20, pady=(10, 5), sticky="ew")
        progress_frame.grid_columnconfigure(0, weight=1)

        self.progress_bar = ctk.CTkProgressBar(progress_frame, height=8)
        self.progress_bar.grid(row=0, column=0, sticky="ew")
        self.progress_bar.set(0)

        self.progress_label = ctk.CTkLabel(
            progress_frame,
            text="",
            font=ctk.CTkFont(size=11),
            text_color="gray",
        )
        self.progress_label.grid(row=1, column=0, pady=(5, 0))

        button_frame = ctk.CTkFrame(self, fg_color="transparent")
        button_frame.grid(row=5, column=0, padx=20, pady=10)

        self.download_btn = ctk.CTkButton(
            button_frame,
            text="Download",
            width=150,
            height=40,
            fg_color="#2fa630",
            hover_color="#258029",
            command=self._start_download,
        )
        self.download_btn.grid(row=0, column=0, padx=5)

        self.clear_btn = ctk.CTkButton(
            button_frame,
            text="Clear Log",
            width=100,
            command=self._clear_log,
        )
        self.clear_btn.grid(row=0, column=1, padx=5)

        self.status_label = ctk.CTkLabel(
            self,
            text="Ready",
            font=ctk.CTkFont(size=12),
            text_color="gray",
        )
        self.status_label.grid(row=8, column=0, padx=20, pady=(0, 10))

        self.log_text = ctk.CTkTextbox(
            self,
            width=760,
            height=200,
            font=ctk.CTkFont(family="Courier", size=11),
        )
        self.log_text.grid(row=9, column=0, padx=20, pady=(0, 20))
        self.log_text.configure(state="disabled")

    def _browse_output(self) -> None:
        """Browse for output directory"""
        path = filedialog.askdirectory(initialdir=self.config.output_dir)
        if path:
            self.output_entry.delete(0, "end")
            self.output_entry.insert(0, path)
            self.config.output_dir = Path(path)

    def _clear_log(self) -> None:
        """Clear log display"""
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _log(self, message: str, level: str = "info") -> None:
        """Add message to log with line limit"""
        if level == "error":
            logger.error(message)
        elif level == "warning":
            logger.warning(message)
        else:
            logger.info(message)

        self.log_text.configure(state="normal")
        line_count = int(self.log_text.index("end").split(".")[0]) - 1
        if line_count >= self.config.max_log_lines:
            self.log_text.delete("1.0", f"{line_count - self.config.max_log_lines + 100}.0")
        self.log_text.configure(state="disabled")

    def _trim_log(self) -> None:
        """Trim log to max lines"""
        self.log_text.configure(state="normal")
        line_count = int(self.log_text.index("end").split(".")[0]) - 1
        if line_count > self.config.max_log_lines:
            excess = line_count - self.config.max_log_lines
            self.log_text.delete("1.0", f"{excess + 1}.0")
        self.log_text.configure(state="disabled")

    def _update_progress(self, message: str, value: float) -> None:
        """Update progress bar and label"""
        self.after(0, lambda: self.progress_bar.set(value))
        self.after(0, lambda: self.progress_label.configure(text=message))

    def _reset_progress(self) -> None:
        """Reset progress bar"""
        self.after(0, lambda: self.progress_bar.set(0))
        self.after(0, lambda: self.progress_label.configure(text=""))

    def _start_log_poll(self) -> None:
        """Poll log queue and update display"""
        try:
            while True:
                msg_type, msg = self.log_queue.get_nowait()
                if msg_type == "log":
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", msg + "\n")
                    self.log_text.see("end")
                    self.log_text.configure(state="disabled")
        except queue.Empty:
            pass
        self.after(100, self._start_log_poll)

    def _start_download(self) -> None:
        """Start download in background thread"""
        if not self._require_engine():
            return

        url = self.url_entry.get().strip()

        if not url:
            self._log("ERROR: Please enter a URL", level="error")
            return

        if not DownloadEngine.is_valid_youtube_url(url):
            self._log("ERROR: Invalid YouTube URL", level="error")
            return

        output_dir = Path(self.output_entry.get())
        if not output_dir.exists():
            try:
                output_dir.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                self._log(f"ERROR: Cannot create output directory: {e}", level="error")
                return

        self.config.output_dir = output_dir
        quality = self.quality_var.get() if self.quality_var.get() != "Best" else None
        concurrent = int(self.concurrent_var.get())

        self.download_btn.configure(state="disabled", text="Downloading...")
        self._reset_progress()
        self._update_progress("Starting...", 0.0)
        self._log(f"Starting download: {url}")
        if quality:
            self._log(f"Quality: {quality}")
        if concurrent > 1:
            self._log(f"Concurrent downloads: {concurrent}")

        self.download_thread = threading.Thread(
            target=self._download_worker,
            args=(url, quality, concurrent),
            daemon=True,
        )
        self.download_thread.start()

    def _download_worker(self, url: str, quality: Optional[str] = None, concurrent: int = 1) -> None:
        """Background worker for download process"""
        try:
            self._log("Analyzing URL...")
            self._update_progress("Analyzing URL...", 0.0)

            is_playlist = DownloadEngine.is_playlist_url(url)

            if is_playlist:
                self._process_playlist(url, quality, concurrent)
            else:
                self._process_single_video(url, quality)

            self._log("ALL DOWNLOADS COMPLETED SUCCESSFULLY!", level="info")
            self.status_label.configure(text="Completed", text_color="green")
            self._update_progress("Completed!", 1.0)
            self._trim_log()
            gc.collect()

        except SimpleDownloaderError as e:
            self._log(f"ERROR: {str(e)}", level="error")
            self.status_label.configure(text="Error", text_color="red")
            self._update_progress("Error", 0.0)
        except Exception as e:
            logger.exception("Unexpected error")
            self._log(f"ERROR: Unexpected error: {str(e)}", level="error")
            self.status_label.configure(text="Error", text_color="red")
            self._update_progress("Error", 0.0)
        finally:
            self.download_btn.configure(state="normal", text="Download")

    def _process_single_video(self, url: str, quality: Optional[str] = None) -> None:
        """Process a single video"""
        self._log("Fetching video information...")
        self._update_progress("Fetching video info...", 0.02)
        video_info = self.download_engine.get_video_info(url)

        self._log(f"Title: {video_info.title}")
        self._log(f"Duration: {video_info.duration}s" if video_info.duration else "Duration: Unknown")

        self._log(f"Selecting {quality or 'best'} quality streams...")

        output_dir = self.config.output_dir
        if video_info.playlist_title and self.config.playlist_create_subfolder:
            output_dir = output_dir / self.merger.sanitize_filename(video_info.playlist_title)
            output_dir.mkdir(parents=True, exist_ok=True)

        def progress_callback(msg: str, progress: float) -> None:
            self._log(msg)
            self._update_progress(msg, progress)

        video_path, audio_path = self.download_engine.download_video_streams(
            url,
            video_info.title,
            quality=quality,
            progress_callback=progress_callback,
        )

        self._log("Streams downloaded. Merging...")

        safe_title = self.merger.sanitize_filename(video_info.title)
        output_file = output_dir / f"{safe_title}.{self.config.preferred_container}"

        self.merger.merge_with_fallback(
            video_path,
            audio_path,
            output_file,
            progress_callback=lambda m: self._log(f"  {m}"),
        )

        self.download_engine.cleanup_temp_files(video_path, audio_path)
        self._log(f"Saved: {output_file}")

    def _process_playlist(self, url: str, quality: Optional[str] = None, concurrent: int = 1) -> None:
        """Process a playlist with optional concurrent downloads"""
        self._log("Fetching playlist information...")
        self._update_progress("Fetching playlist...", 0.01)
        videos = self.download_engine.get_playlist_videos(url)

        if not videos:
            raise SimpleDownloaderError("No videos found in playlist")

        self._log(f"Found {len(videos)} videos in playlist")

        playlist_dir = self.config.output_dir
        if self.config.playlist_create_subfolder and videos[0].playlist_title:
            playlist_dir = playlist_dir / self.merger.sanitize_filename(videos[0].playlist_title)
            playlist_dir.mkdir(parents=True, exist_ok=True)

        total = len(videos)

        if concurrent == 1:
            self._process_playlist_sequential(videos, playlist_dir, quality, total)
        else:
            self._process_playlist_concurrent(videos, playlist_dir, quality, total, concurrent)

        self._log(f"\nPlaylist processing complete. Files saved to: {playlist_dir}")

    def _process_playlist_sequential(
        self,
        videos: List[VideoInfo],
        playlist_dir: Path,
        quality: Optional[str],
        total: int,
    ) -> None:
        """Process playlist sequentially (one at a time)"""
        for idx, video in enumerate(videos, start=1):
            self._log(f"\n--- Processing {idx}/{total}: {video.title} ---")
            self._update_progress(f"Processing {idx}/{total}...", idx / total)

            try:
                def progress_callback(msg: str, progress: float):
                    self._log(f"  {msg}")
                    overall_progress = (idx - 1) / total + progress / total
                    self._update_progress(f"Video {idx}/{total}: {msg}", overall_progress)

                video_path, audio_path = self.download_engine.download_video_streams(
                    video.url,
                    f"{idx:03d}_{video.title}",
                    quality=quality,
                    progress_callback=progress_callback,
                )

                safe_title = self.merger.sanitize_filename(f"{idx:03d}_{video.title}")
                output_file = playlist_dir / f"{safe_title}.{self.config.preferred_container}"

                self.merger.merge_with_fallback(
                    video_path,
                    audio_path,
                    output_file,
                    progress_callback=lambda m: self._log(f"  {m}"),
                )

                self.download_engine.cleanup_temp_files(video_path, audio_path)
                self._log(f"  Saved: {output_file.name}")
                gc.collect()

            except Exception as e:
                self._log(f"  Failed: {str(e)}", level="warning")
                continue

    def _process_playlist_concurrent(
        self,
        videos: List[VideoInfo],
        playlist_dir: Path,
        quality: Optional[str],
        total: int,
        concurrent: int,
    ) -> None:
        """Process playlist with concurrent downloads"""
        completed = 0
        failed = 0
        active_count = 0

        def download_single_video(video: VideoInfo, idx: int) -> tuple:
            nonlocal active_count
            try:
                active_count += 1
                self._log(f"[{idx}/{total}] Starting: {video.title}")

                video_path, audio_path = self.download_engine.download_video_streams(
                    video.url,
                    f"{idx:03d}_{video.title}",
                    quality=quality,
                    progress_callback=lambda m, p: self._update_progress(
                        f"Video {idx}/{total}: {m}", (idx - 1) / total + p / total
                    ),
                )

                safe_title = self.merger.sanitize_filename(f"{idx:03d}_{video.title}")
                output_file = playlist_dir / f"{safe_title}.{self.config.preferred_container}"

                self.merger.merge_with_fallback(
                    video_path,
                    audio_path,
                    output_file,
                )

                self.download_engine.cleanup_temp_files(video_path, audio_path)
                active_count -= 1
                gc.collect()
                return (idx, True, str(output_file.name))

            except Exception as e:
                active_count -= 1
                self._log(f"[{idx}/{total}] Failed: {str(e)}", level="warning")
                return (idx, False, str(e))

        with ThreadPoolExecutor(max_workers=concurrent) as executor:
            futures = {
                executor.submit(download_single_video, video, idx): idx
                for idx, video in enumerate(videos, start=1)
            }

            for future in as_completed(futures):
                idx, success, result = future.result()
                completed += 1
                if success:
                    self._log(f"[{idx}/{total}] Completed: {result}")
                else:
                    failed += 1

                self._update_progress(
                    f"Progress: {completed}/{total} (Active: {active_count})",
                    completed / total,
                )

        self._log(f"Downloaded: {total - failed}/{total} videos, Failed: {failed}")


def run_gui() -> None:
    """Run the GUI application"""
    app = SimpleDownloaderGUI()
    app.mainloop()