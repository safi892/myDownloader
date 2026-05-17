"""GUI application for SimpleDownloader"""

import logging
import queue
import threading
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
    def __init__(self, queue: queue.Queue):
        super().__init__()
        self.queue = queue

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.queue.put(("log", self.format(record)))
        except Exception:
            self.handleError(record)


class SimpleDownloaderGUI(ctk.CTk):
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
        self._cancel_flag = threading.Event()

        self._setup_logging()
        self._create_widgets()
        self._check_dependencies()
        self._start_log_poll()

    # ── helpers ──────────────────────────────────────────────

    def _safe(self, fn, *args, **kwargs):
        """Run a callable on the main thread via after()."""
        self.after(0, fn, *args, **kwargs)

    def _setup_logging(self) -> None:
        self.log_handler = LogEmitter(self.log_queue)
        self.log_handler.setFormatter(
            logging.Formatter("%(asctime)s - %(levelname)s - %(message)s", datefmt="%H:%M:%S")
        )
        logger.addHandler(self.log_handler)
        logger.setLevel(logging.INFO)

    def _check_dependencies(self) -> None:
        try:
            self.download_engine = DownloadEngine(self.config)
            self.merger = FFmpegMerger(self.config)
            self._log("Dependencies OK - Ready to download")
        except DependencyError as e:
            self._log(f"ERROR: {e.message}", level="error")
            self._safe(self.status_label.configure, text="Dependency Error — see log", text_color="red")

    def _require_engine(self) -> bool:
        if self.download_engine is None or self.merger is None:
            self._log("ERROR: Dependencies not initialized. Install ffmpeg and yt-dlp.", level="error")
            self._safe(self.status_label.configure, text="Dependency Error", text_color="red")
            return False
        return True

    # ── widgets ──────────────────────────────────────────────

    def _create_widgets(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(6, weight=1)

        ctk.CTkLabel(
            self, text="YouTube Video & Playlist Downloader",
            font=ctk.CTkFont(size=20, weight="bold"),
        ).grid(row=0, column=0, padx=20, pady=(20, 10))

        ctk.CTkLabel(self, text="Paste YouTube URL:").grid(row=1, column=0, padx=20, pady=(10, 5), sticky="w")

        self.url_entry = ctk.CTkEntry(
            self, placeholder_text="https://www.youtube.com/watch?v=... or playlist URL", width=600,
        )
        self.url_entry.grid(row=2, column=0, padx=20, pady=5)

        settings_frame = ctk.CTkFrame(self, fg_color="transparent")
        settings_frame.grid(row=3, column=0, padx=20, pady=(10, 5), sticky="ew")
        for i in (1, 3, 5):
            settings_frame.grid_columnconfigure(i, weight=1)

        ctk.CTkLabel(settings_frame, text="Quality:").grid(row=0, column=0, padx=(0, 10), sticky="w")
        self.quality_var = ctk.StringVar(value=self.config.quality or "Best")
        self.quality_dropdown = ctk.CTkOptionMenu(
            settings_frame, values=["Best", "4K", "1080p", "720p", "480p"],
            variable=self.quality_var, width=100,
        )
        self.quality_dropdown.grid(row=0, column=1, padx=(0, 20), sticky="w")

        ctk.CTkLabel(settings_frame, text="Output:").grid(row=0, column=2, padx=(20, 10), sticky="w")
        self.output_entry = ctk.CTkEntry(settings_frame, width=250)
        self.output_entry.insert(0, str(self.config.output_dir))
        self.output_entry.grid(row=0, column=3, padx=(0, 10), pady=5)

        self.browse_btn = ctk.CTkButton(
            settings_frame, text="Browse", width=80, command=self._browse_output,
        )
        self.browse_btn.grid(row=0, column=4, pady=5)

        progress_frame = ctk.CTkFrame(self, fg_color="transparent")
        progress_frame.grid(row=4, column=0, padx=20, pady=(10, 5), sticky="ew")
        progress_frame.grid_columnconfigure(0, weight=1)

        self.progress_bar = ctk.CTkProgressBar(progress_frame, height=8)
        self.progress_bar.grid(row=0, column=0, sticky="ew")
        self.progress_bar.set(0)

        self.progress_label = ctk.CTkLabel(
            progress_frame, text="", font=ctk.CTkFont(size=11), text_color="gray",
        )
        self.progress_label.grid(row=1, column=0, pady=(5, 0))

        button_frame = ctk.CTkFrame(self, fg_color="transparent")
        button_frame.grid(row=5, column=0, padx=20, pady=10)

        self.download_btn = ctk.CTkButton(
            button_frame, text="Download", width=150, height=40,
            fg_color="#2fa630", hover_color="#258029", command=self._start_download,
        )
        self.download_btn.grid(row=0, column=0, padx=5)

        self.clear_btn = ctk.CTkButton(
            button_frame, text="Clear Log", width=100, command=self._clear_log,
        )
        self.clear_btn.grid(row=0, column=1, padx=5)

        self.status_label = ctk.CTkLabel(
            self, text="Ready", font=ctk.CTkFont(size=12), text_color="gray",
        )
        self.status_label.grid(row=8, column=0, padx=20, pady=(0, 10))

        self.log_text = ctk.CTkTextbox(
            self, width=760, height=200,
            font=ctk.CTkFont(family="Courier", size=11),
        )
        self.log_text.grid(row=9, column=0, padx=20, pady=(0, 20))
        self.log_text.configure(state="disabled")

    def _browse_output(self) -> None:
        path = filedialog.askdirectory(initialdir=self.config.output_dir)
        if path:
            self.output_entry.delete(0, "end")
            self.output_entry.insert(0, path)
            self.config.output_dir = Path(path)

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _log(self, message: str, level: str = "info") -> None:
        if level == "error":
            logger.error(message)
        elif level == "warning":
            logger.warning(message)
        else:
            logger.info(message)

    def _append_log_text(self, msg: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        lines = int(self.log_text.index("end").split(".")[0]) - 1
        if lines >= self.config.max_log_lines:
            self.log_text.delete("1.0", f"{lines - self.config.max_log_lines + 50}.0")
        self.log_text.configure(state="disabled")

    def _update_progress(self, message: str, value: float) -> None:
        self.progress_bar.set(value)
        self.progress_label.configure(text=message)

    def _start_log_poll(self) -> None:
        try:
            while True:
                t, msg = self.log_queue.get_nowait()
                if t == "log":
                    self._append_log_text(msg)
        except queue.Empty:
            pass
        self.after(100, self._start_log_poll)

    # ── download lifecycle ────────────────────────────────────

    def _start_download(self) -> None:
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
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            self._log(f"ERROR: Cannot create output directory: {e}", level="error")
            return

        self.config.output_dir = output_dir
        quality = None if self.quality_var.get() == "Best" else self.quality_var.get()
        self.config.quality = quality
        self.config.save()

        self._cancel_flag.clear()
        self.download_btn.configure(state="disabled", text="Downloading...")
        self.progress_bar.set(0)
        self.progress_label.configure(text="")
        self.status_label.configure(text="Downloading...", text_color="gray")
        self._log(f"Starting download: {url}")

        self.download_thread = threading.Thread(
            target=self._download_worker, args=(url, quality), daemon=True,
        )
        self.download_thread.start()

    def _download_worker(self, url: str, quality: Optional[str] = None) -> None:
        def log(msg: str, level: str = "info") -> None:
            self._safe(self._log, msg, level)

        def progress(msg: str, value: float) -> None:
            self._safe(self._update_progress, msg, value)

        try:
            log("Analyzing URL...")
            progress("Analyzing URL...", 0.0)

            is_playlist = DownloadEngine.is_playlist_url(url)

            if is_playlist:
                self._process_playlist(url, quality, log, progress)
            else:
                self._process_single_video(url, quality, log, progress)

            log("ALL DOWNLOADS COMPLETED SUCCESSFULLY!")
            self._safe(self.status_label.configure, text="Completed", text_color="green")
            self._safe(self._update_progress, "Completed!", 1.0)

        except SimpleDownloaderError as e:
            log(f"ERROR: {str(e)}", "error")
            self._safe(self.status_label.configure, text="Error", text_color="red")
            self._safe(self._update_progress, "Error", 0.0)
        except Exception as e:
            logger.exception("Unexpected error")
            log(f"ERROR: Unexpected error: {str(e)}", "error")
            self._safe(self.status_label.configure, text="Error", text_color="red")
            self._safe(self._update_progress, "Error", 0.0)
        finally:
            self._safe(self.download_btn.configure, state="normal", text="Download")

    # ── single video ─────────────────────────────────────────

    def _download_and_save(
        self, url: str, title: str, output_dir: Path,
        quality: Optional[str], log, progress,
    ) -> None:
        downloaded, _ = self.download_engine.download_video_streams(
            url, title, quality=quality,
            progress_callback=lambda m, v: progress(m, v),
        )
        output_file = self.merger.merge_with_fallback(
            downloaded, downloaded,
            output_dir / f"{FFmpegMerger.sanitize_filename(title)}.{self.config.preferred_container}",
        )
        self.download_engine.cleanup_temp_files(downloaded)
        log(f"Saved: {output_file.name}")

    def _process_single_video(
        self, url: str, quality: Optional[str], log, progress,
    ) -> None:
        log("Fetching video information...")
        progress("Fetching video info...", 0.02)
        info = self.download_engine.get_video_info(url)

        log(f"Title: {info.title}")
        if info.duration:
            log(f"Duration: {info.duration}s")

        output_dir = self.config.output_dir
        if info.playlist_title and self.config.playlist_create_subfolder:
            output_dir = output_dir / FFmpegMerger.sanitize_filename(info.playlist_title)
            output_dir.mkdir(parents=True, exist_ok=True)

        self._download_and_save(url, info.title, output_dir, quality, log, progress)

    # ── playlist ─────────────────────────────────────────────

    def _process_playlist(
        self, url: str, quality: Optional[str], log, progress,
    ) -> None:
        log("Fetching playlist information...")
        progress("Fetching playlist...", 0.01)
        videos = self.download_engine.get_playlist_videos(url)

        if not videos:
            raise SimpleDownloaderError("No videos found in playlist")

        log(f"Found {len(videos)} videos in playlist")

        playlist_dir = self.config.output_dir
        if self.config.playlist_create_subfolder and videos[0].playlist_title:
            playlist_dir = playlist_dir / FFmpegMerger.sanitize_filename(videos[0].playlist_title)
            playlist_dir.mkdir(parents=True, exist_ok=True)

        total = len(videos)
        failed = 0

        for idx, video in enumerate(videos, start=1):
            if self._cancel_flag.is_set():
                log("Download cancelled by user", "warning")
                break
            log(f"\n--- Processing {idx}/{total}: {video.title} ---")
            progress(f"Processing {idx}/{total}...", idx / total)

            try:

                def cb(msg: str, v: float):
                    self._safe(self._update_progress, f"Video {idx}/{total}: {msg}", (idx - 1) / total + v / total)

                downloaded, _ = self.download_engine.download_video_streams(
                    video.url, f"{idx:03d}_{video.title}", quality=quality,
                    progress_callback=cb,
                )
                output_file = playlist_dir / f"{FFmpegMerger.sanitize_filename(f'{idx:03d}_{video.title}')}.{self.config.preferred_container}"
                self.merger.merge_with_fallback(downloaded, downloaded, output_file)
                self.download_engine.cleanup_temp_files(downloaded)
                log(f"  Saved: {output_file.name}")

            except Exception as e:
                failed += 1
                log(f"  Failed: {str(e)}", "warning")

        log(f"\nPlaylist done. Downloaded: {total - failed}/{total}, Failed: {failed}")
        log(f"Files saved to: {playlist_dir}")

    def cancel(self) -> None:
        self._cancel_flag.set()


def run_gui() -> None:
    app = SimpleDownloaderGUI()
    app.mainloop()
