# SimpleDownloader

YouTube video and playlist downloader with a clean GUI and CLI. Built with Python, customtkinter, and yt-dlp.

## Features

- Download single videos or entire playlists
- Quality selection (Best, 4K, 1080p, 720p, 480p)
- Resume interrupted downloads
- Progress bar with live status
- Persistent settings (quality, output directory)
- Works cross-platform (macOS, Windows, Linux)

## Quick Start

### macOS — Pre-built app

1. Open **SimpleDownloader.app**
2. Paste a YouTube URL and click **Download**

Files save to `~/Downloads/SimpleDownloader/`.

> **Note:** ffmpeg is required. Install it with `brew install ffmpeg` if you don't have it.

---

### Run from source (all platforms)

**Prerequisites:** Python 3.10+, ffmpeg

```bash
# 1. Clone or download the project
cd simpledownloader

# 2. Create virtual environment and install dependencies
python3 -m venv .venv
source .venv/bin/activate      # macOS/Linux
# .venv\Scripts\activate        # Windows

pip install -e .

# 3. Launch
simpledownloader               # GUI mode (no URL)
# OR
simpledownloader <youtube-url> # CLI mode
```

#### Alternative: using uv

```bash
uv sync
uv run simpledownloader
```

---

### Windows

```powershell
# 1. Install Python 3.10+ from python.org (check "Add to PATH")
# 2. Install ffmpeg from https://ffmpeg.org/download.html
#    (add ffmpeg.exe to your PATH)

# 3. Download and run
git clone https://github.com/yourusername/simpledownloader.git
cd simpledownloader
python -m venv .venv
.venv\Scripts\activate
pip install -e .
simpledownloader
```

### Linux (Ubuntu/Debian)

```bash
sudo apt update
sudo apt install python3 python3-pip python3-venv ffmpeg

git clone https://github.com/yourusername/simpledownloader.git
cd simpledownloader
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
simpledownloader
```

### Linux (Fedora)

```bash
sudo dnf install python3 python3-pip ffmpeg
git clone https://github.com/yourusername/simpledownloader.git
cd simpledownloader
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
simpledownloader
```

---

## Usage

### GUI

```bash
simpledownloader
```

Paste a YouTube URL, choose quality, click **Download**.

### CLI

```bash
# Download a video
simpledownloader "https://youtu.be/dQw4w9WgXcQ"

# Specify output directory
simpledownloader "https://youtu.be/dQw4w9WgXcQ" -o ~/Videos

# Download a playlist
simpledownloader "https://youtube.com/playlist?list=..." -o ~/Videos

# Verbose logging
simpledownloader -v "https://youtu.be/dQw4w9WgXcQ"
```

---

## Build a standalone app

### macOS (.app bundle)

```bash
# Already at: dist/SimpleDownloader.app
# To rebuild from source:
./build_mac_app.sh
```

Requires Python 3.13 installed via uv. The bundle includes Python, all dependencies, and Tcl/Tk — no external runtime needed (except ffmpeg on the user's system).

---

## Configuration

Settings are saved to `~/.simpledownloader.json` and persist between sessions:

| Setting | Default | Description |
|---------|---------|-------------|
| Output directory | `~/Downloads/SimpleDownloader/downloads` | Where videos are saved |
| Quality | Best | Preferred quality for next download |
| Max retries | 3 | Download retry count |
| Retry delay | 2s | Wait between retries |
| Concurrent fragments | 3 | Parallel fragment downloads |

---

## Requirements

- **Python** 3.10 or later
- **ffmpeg** (for audio/video stream merging)
- **yt-dlp** (installed automatically)
- **customtkinter** (installed automatically)

### Installing ffmpeg

| Platform | Command |
|----------|---------|
| macOS (Homebrew) | `brew install ffmpeg` |
| Ubuntu/Debian | `sudo apt install ffmpeg` |
| Fedora | `sudo dnf install ffmpeg` |
| Windows | Download from [ffmpeg.org](https://ffmpeg.org/download.html) and add to PATH |

---

## Project structure

```
simpledownloader/
├── src/simpledownloader/
│   ├── __init__.py      # Package exports
│   ├── __main__.py      # Entry point (CLI + GUI launch)
│   ├── config.py        # Settings persistence
│   ├── downloader.py    # Download engine (yt-dlp wrapper)
│   ├── exceptions.py    # Custom error types
│   ├── gui.py           # CustomTkinter GUI
│   └── merger.py        # File output handler
├── pyproject.toml       # Python project config
├── main.py              # Shorthand entry point
└── README.md
```
