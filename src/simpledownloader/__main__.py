"""Main entry point for SimpleDownloader"""

import argparse
import logging
import sys
from pathlib import Path

from .config import AppConfig
from .downloader import DownloadEngine
from .exceptions import SimpleDownloaderError, DependencyError
from .merger import FFmpegMerger


def setup_logging(verbose: bool = False) -> None:
    """Configure logging"""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def run_cli(args: argparse.Namespace) -> int:
    """Run CLI download"""
    logger = logging.getLogger(__name__)

    try:
        config = AppConfig()
        if args.output:
            config.output_dir = Path(args.output)

        config.output_dir.mkdir(parents=True, exist_ok=True)

        engine = DownloadEngine(config)
        merger = FFmpegMerger(config)

        logger.info(f"Downloading: {args.url}")

        is_playlist = DownloadEngine.is_playlist_url(args.url)

        if is_playlist:
            videos = engine.get_playlist_videos(args.url)
            logger.info(f"Found {len(videos)} videos in playlist")

            for idx, video in enumerate(videos, start=1):
                logger.info(f"Processing {idx}/{len(videos)}: {video.title}")

                video_path, audio_path = engine.download_video_streams(
                    video.url, f"{idx:03d}_{video.title}"
                )

                safe_title = merger.sanitize_filename(f"{idx:03d}_{video.title}")
                output_file = config.output_dir / f"{safe_title}.{config.preferred_container}"

                merger.merge_with_fallback(video_path, audio_path, output_file)
                engine.cleanup_temp_files(video_path, audio_path)

                logger.info(f"Saved: {output_file}")
        else:
            video_info = engine.get_video_info(args.url)
            logger.info(f"Title: {video_info.title}")

            video_path, audio_path = engine.download_video_streams(args.url, video_info.title)

            safe_title = merger.sanitize_filename(video_info.title)
            output_file = config.output_dir / f"{safe_title}.{config.preferred_container}"

            merger.merge_with_fallback(video_path, audio_path, output_file)
            engine.cleanup_temp_files(video_path, audio_path)

            logger.info(f"Saved: {output_file}")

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
    """Main entry point"""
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