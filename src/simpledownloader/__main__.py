"""Main entry point for SimpleDownloader"""

import argparse
import logging
import sys
from pathlib import Path

from .config import AppConfig
from .downloader import DownloadEngine
from .exceptions import SimpleDownloaderError
from .merger import FFmpegMerger


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def _process_video(
    engine: DownloadEngine,
    merger: FFmpegMerger,
    url: str,
    title: str,
    output_dir: Path,
    quality: str | None = None,
) -> Path:
    """Download a single video and merge to output_dir. Returns the output file path."""
    logger = logging.getLogger(__name__)
    video_path, _ = engine.download_video_streams(url, title, quality=quality)
    safe = merger.sanitize_filename(title)
    ext = engine.config.preferred_container
    output_file = output_dir / f"{safe}.{ext}"
    merger.merge_with_fallback(video_path, video_path, output_file)
    engine.cleanup_temp_files(video_path)
    logger.info(f"Saved: {output_file}")
    return output_file


def run_cli(args: argparse.Namespace) -> int:
    logger = logging.getLogger(__name__)

    try:
        config = AppConfig()
        if args.output:
            config.output_dir = Path(args.output)

        config.output_dir.mkdir(parents=True, exist_ok=True)

        with DownloadEngine(config) as engine:
            merger = FFmpegMerger(config)

            logger.info(f"Downloading: {args.url}")

            if engine.is_playlist_url(args.url):
                videos = engine.get_playlist_videos(args.url)
                logger.info(f"Found {len(videos)} videos in playlist")

                for idx, video in enumerate(videos, start=1):
                    prefix = f"{idx:03d}_{video.title}"
                    logger.info(f"Processing {idx}/{len(videos)}: {video.title}")
                    try:
                        _process_video(engine, merger, video.url, prefix, config.output_dir)
                    except Exception as e:
                        logger.warning(f"  Failed: {e}")
            else:
                info = engine.get_video_info(args.url)
                logger.info(f"Title: {info.title}")
                _process_video(engine, merger, args.url, info.title, config.output_dir)

        logger.info("Download complete!")
        return 0

    except SimpleDownloaderError as e:
        logger.error(str(e))
        return 1
    except KeyboardInterrupt:
        logger.info("Download cancelled by user")
        return 130
    except Exception as e:
        logger.exception("Unexpected error")
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="YouTube Video & Playlist Downloader with yt-dlp + FFmpeg",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("url", nargs="?", help="YouTube video or playlist URL (omit to launch GUI)")
    parser.add_argument("-o", "--output", help="Output directory", default=None)
    parser.add_argument("-v", "--verbose", help="Enable verbose logging", action="store_true")

    args = parser.parse_args()

    if args.url:
        setup_logging(args.verbose)
        return run_cli(args)
    else:
        setup_logging(False)
        try:
            from .gui import run_gui
            run_gui()
            return 0
        except ImportError as e:
            print(f"GUI not available: {e}")
            parser.print_help()
            return 1


if __name__ == "__main__":
    sys.exit(main())
