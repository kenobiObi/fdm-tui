"""Command-line entry point."""

from __future__ import annotations

import argparse
import logging
import platform
import sys
from pathlib import Path

from . import __version__
from .config import Config
from .constants import LOG_FILE
from .cookies import load_cookies
from .log import setup_logging
from .manager import DownloadManager
from .ui.app import FdmApp
from .utils import absolute_path


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="fdm-tui", description="Terminal download manager (inspired by Free Download Manager)")
    parser.add_argument("sources", nargs="*",
                        help="links to add (each argument is one line, options allowed)")
    parser.add_argument("-d", "--dir", help="download folder")
    parser.add_argument("-f", "--file", help="text file of links to import")
    parser.add_argument("--proxy", help="http:// or socks5:// proxy")
    parser.add_argument("--concurrent", type=int, help="number of simultaneous downloads")
    parser.add_argument("--limit", type=int, help="global speed limit in KB/s")
    parser.add_argument("--cookies", help="cookies.txt file (Netscape format) used for all downloads")
    parser.add_argument("--debug", action="store_true", help=f"verbose log (log file: {LOG_FILE})")
    args = parser.parse_args()

    setup_logging(debug=args.debug)
    logging.getLogger(__name__).info(
        "FDM-TUI %s started (Python %s, %s)", __version__, platform.python_version(), platform.platform())

    cfg = Config.load()
    if args.dir:
        cfg.download_dir = absolute_path(args.dir)  # relative to the current shell folder
    if args.proxy:
        cfg.proxy = args.proxy
    if args.concurrent:
        cfg.max_concurrent = max(1, args.concurrent)
    if args.limit is not None:
        cfg.speed_limit_kb = max(0, args.limit)
    if args.cookies:
        cfg.cookies_file = absolute_path(args.cookies)
        try:
            load_cookies(cfg.cookies_file)
        except ValueError as e:
            sys.exit(f"--cookies: {e}")

    text = "\n".join(args.sources)
    if args.file:
        try:
            text += "\n" + Path(args.file).expanduser().read_text("utf-8", errors="replace")
        except OSError as e:
            sys.exit(f"Cannot read the file: {e}")

    FdmApp(cfg, DownloadManager(cfg), text).run()
