"""General helpers: formatting, file names, files and system access."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse, urlsplit, urlunsplit

from .constants import CATEGORIES, CONFIG_DIR, DEFAULT_CATEGORY, UNITS


def format_size(n: float) -> str:
    """Format a byte count, e.g. 1536 -> '1.5 KB'."""
    n = float(n)
    for unit in UNITS:
        if n < 1024 or unit == UNITS[-1]:
            return f"{int(n)} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def format_speed(n: float) -> str:
    return format_size(n) + "/s"


def format_eta(seconds: float) -> str:
    if seconds < 0 or seconds != seconds:  # negative or NaN
        return "∞"
    seconds = int(seconds)
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def progress_bar(fraction: float, width: int = 10) -> str:
    filled = int(fraction * width)
    return f"{'█' * filled}{'░' * (width - filled)} {fraction * 100:5.1f}%"


def get_category(filename: str) -> str:
    """Return the category of a file name, based on its extension."""
    ext = Path(filename).suffix.lower().lstrip(".")
    for category, extensions in CATEGORIES.items():
        if ext in extensions:
            return category
    return DEFAULT_CATEGORY


def sanitize_filename(name: str) -> str:
    """Make a name safe to use as a single path component."""
    name = re.sub(r"[\\/\x00-\x1f]", "_", name).strip()
    if name in ("", ".", ".."):
        name = "download"
    return name[:200]


def filename_from_headers(content_disposition: str | None) -> str | None:
    """Extract the file name from a Content-Disposition header, if any."""
    if not content_disposition:
        return None
    match = re.search(r"filename\*\s*=\s*([^']*)'[^']*'([^;]+)", content_disposition, re.I)
    if match:
        try:
            return unquote(match.group(2).strip().strip('"'), encoding=match.group(1) or "utf-8")
        except LookupError:  # unknown charset
            return unquote(match.group(2).strip().strip('"'))
    match = (re.search(r'filename\s*=\s*"([^"]+)"', content_disposition, re.I)
             or re.search(r"filename\s*=\s*([^;]+)", content_disposition, re.I))
    return match.group(1).strip() if match else None


def guess_filename(url: str, final_url: str = "") -> str:
    """Guess a file name from the URL (and the URL after redirects)."""
    candidates = []
    for candidate_url in (url, final_url):
        if candidate_url:
            name = unquote(Path(urlparse(candidate_url).path).name)
            if name:
                candidates.append(name)
    for name in candidates:  # prefer a name that has an extension
        if Path(name).suffix:
            return name
    return candidates[0] if candidates else "download"


def hash_file(path: str, algorithm: str) -> str:
    digest = hashlib.new(algorithm)
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def write_json_atomic(path: Path, data) -> None:
    """Write JSON through a temporary file so a crash never leaves a half-written file.

    The file is private (mode 600): it can contain URLs with credentials, cookies and headers.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.parent == CONFIG_DIR:
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=1))
    os.chmod(tmp, 0o600)  # in case the temporary file already existed with other permissions
    os.replace(tmp, path)


def absolute_path(path: str, base: str | Path | None = None) -> str:
    """Return an absolute path (with ~ expanded). A relative path is anchored on `base`."""
    expanded = os.path.expanduser(path)
    if not os.path.isabs(expanded) and base is not None:
        expanded = os.path.join(str(base), expanded)
    return os.path.abspath(expanded)


def strip_credentials(url: str) -> str:
    """Remove 'user:password@' from a URL, so it can be displayed safely."""
    try:
        parts = urlsplit(url)
        if parts.username is None and parts.password is None:
            return url
        host = parts.hostname or ""
        if ":" in host:  # IPv6 address
            host = f"[{host}]"
        if parts.port:
            host += f":{parts.port}"
        return urlunsplit(parts._replace(netloc=host))
    except ValueError:
        return url


def redact_url(url: str) -> str:
    """URL that is safe to write in a log: no credentials, no query string, no fragment."""
    try:
        parts = urlsplit(strip_credentials(url))
        return urlunsplit(parts._replace(query="", fragment="")) + ("?…" if parts.query else "")
    except ValueError:
        return "<invalid URL>"


def credentials_key(url: str) -> str:
    """Key under which the credentials of a site are remembered (its host name)."""
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def open_path(path: str) -> bool:
    """Open a file or folder with the system's default application."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(
                ["xdg-open", path],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        return True
    except Exception:  # noqa: BLE001
        return False


def read_clipboard() -> str:
    """Read the clipboard using wl-paste, xclip or xsel (whichever is installed)."""
    commands = (
        ["wl-paste", "--no-newline"],
        ["xclip", "-selection", "clipboard", "-o"],
        ["xsel", "-b", "-o"],
    )
    for command in commands:
        if shutil.which(command[0]):
            try:
                return subprocess.run(command, capture_output=True, text=True, timeout=1).stdout
            except Exception:  # noqa: BLE001
                return ""
    return ""
