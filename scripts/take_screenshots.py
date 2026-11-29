#!/usr/bin/env python3
"""Generates the README screenshots from demo data (no network access needed).

Usage:
    python scripts/take_screenshots.py            # SVG files in docs/screenshots/
    python scripts/take_screenshots.py --png      # also PNG files (needs: pip install cairosvg)
    python scripts/take_screenshots.py --output some/folder
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from textual.widgets import DataTable, TextArea  # noqa: E402

from fdm_tui.config import Config  # noqa: E402
from fdm_tui.manager import DownloadManager  # noqa: E402
from fdm_tui.models import Download, Segment  # noqa: E402
from fdm_tui.ui.app import FdmApp  # noqa: E402

GB = 1024 ** 3
MB = 1024 ** 2

ADD_DIALOG_TEXT = (
    "https://releases.ubuntu.com/24.04/ubuntu-24.04-desktop-amd64.iso -n 8\n"
    "https://example.org/photos/holiday[001-040].jpg -d ~/Pictures/holiday\n"
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ -q 720\n"
    "magnet:?xt=urn:btih:9b4c1e5f0a7d2c3e8f6a1b2c3d4e5f60718293a4&dn=Fedora-Workstation\n"
    "https://private.example.com/report.pdf --cookies ~/cookies.txt"
)


def make_downloads() -> list[Download]:
    """Demo downloads covering the different states."""
    now = time.time()

    def download(id_, name, category, status, size, done, **kwargs) -> Download:
        return Download(
            id=id_, url=f"https://example.org/{category.lower()}/{name.replace(' ', '%20')}",
            name=name, category=category, status=status, size=size, done=done,
            folder=f"/home/user/Downloads/{category}", path=f"/home/user/Downloads/{category}/{name}",
            supports_ranges=True, probed=True, added_at=now - 600, **kwargs)

    iso = download(1, "ubuntu-24.04-desktop-amd64.iso", "Archives", "downloading",
                   int(5.9 * GB), int(2.7 * GB), speed=18.4 * MB, checksum="sha256:" + "ab12" * 16)
    # 8 connections: segments at different stages, to make the segment map interesting
    step = iso.size // 8
    positions = [1.0, 1.0, 0.9, 0.55, 0.5, 0.35, 0.2, 0.05]
    iso.segments = [Segment(i * step, (i + 1) * step - 1 if i < 7 else iso.size - 1,
                            int(i * step + step * fraction)) for i, fraction in enumerate(positions)]
    for segment in iso.segments[2:]:
        segment.active = True
    iso.done = iso.size - sum(s.remaining for s in iso.segments)

    video = download(2, "Intro to Networking [dQw4w9WgXcQ].mp4", "Videos", "downloading",
                     int(412 * MB), int(338 * MB), speed=6.2 * MB, kind="video")
    torrent = download(3, "Fedora-Workstation-Live-x86_64-41.iso", "Torrents", "downloading",
                       int(2.2 * GB), int(0.27 * GB), speed=9.8 * MB, kind="torrent", info="37 peers")
    done = download(4, "annual-report-2025.pdf", "Documents", "completed", int(3.4 * MB), int(3.4 * MB),
                    verification="ok", checksum="sha256:" + "cd34" * 16, finished_at=now - 120)
    queued = download(5, "lecture-notes.zip", "Archives", "queued", int(88 * MB), 0)
    paused = download(6, "dataset-2024.csv.gz", "Archives", "paused", int(1.4 * GB), int(0.5 * GB))
    failed = download(7, "photo-001.jpg", "Images", "error", 0, 0, error="HTTP 404 Not Found")
    finished_video = download(8, "Lecture 5 - Signal Processing [3xK9fQ2mZpA].mp4", "Videos", "completed",
                              int(655 * MB), int(655 * MB), kind="video", finished_at=now - 900)
    return [iso, video, torrent, done, queued, paused, failed, finished_video]


async def take_screenshots(output: Path, png: bool) -> list[Path]:
    output.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    cfg = Config(download_dir="/home/user/Downloads", speed_limit_kb=0, time_window="")
    manager = DownloadManager(cfg, tmp / "state.json")
    # Freeze the manager: the demo data must not be touched or downloaded
    manager.tick = lambda: None
    manager.schedule = lambda: None
    manager.load_state = lambda: None
    manager.save_state = lambda: None
    manager.downloads = make_downloads()
    app = FdmApp(cfg, manager)

    written: list[Path] = []

    def save(name: str) -> None:
        svg_path = output / f"{name}.svg"
        svg_path.write_text(app.export_screenshot(title="FDM-TUI"), "utf-8")
        written.append(svg_path)
        if png:
            import cairosvg  # imported here: only needed with --png

            png_path = output / f"{name}.png"
            cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), scale=1.5)
            written.append(png_path)

    async with app.run_test(size=(150, 32)) as pilot:
        await pilot.pause(0.5)
        app._update_status_bar()
        app.query_one(DataTable).move_cursor(row=0)
        await pilot.pause(0.3)
        save("main")

        await pilot.press("a")
        await pilot.pause(0.3)
        app.screen.query_one(TextArea).text = ADD_DIALOG_TEXT
        await pilot.pause(0.3)
        save("add-dialog")
        await pilot.press("escape")
        await pilot.pause(0.3)

        await pilot.press("i")
        await pilot.pause(0.6)
        save("details")
        await pilot.press("escape")
        await pilot.pause(0.3)

        await pilot.press("s")
        await pilot.pause(0.4)
        save("settings")
        await pilot.press("escape")
        await pilot.pause(0.3)

        await pilot.press("h")
        await pilot.pause(0.3)
        save("help")
        await pilot.press("escape")
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the README screenshots")
    parser.add_argument("--output", default=str(ROOT / "docs" / "screenshots"), help="output folder")
    parser.add_argument("--png", action="store_true", help="also write PNG files (needs cairosvg)")
    args = parser.parse_args()
    for path in asyncio.run(take_screenshots(Path(args.output), args.png)):
        print(path)


if __name__ == "__main__":
    main()
