"""Engine tests: the download manager against a local HTTP server (~1 minute)."""

import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import asyncio
import hashlib
import os
import stat
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

import server
from fdm_tui.config import Config
from fdm_tui.cookies import load_cookies, parse_cookies
from fdm_tui.manager import DownloadManager
from fdm_tui.parsing import (
    detect_kind, expand_pattern, filter_links, parse_line,
)
from fdm_tui.log import setup_logging
from fdm_tui.utils import filename_from_headers, redact_url, strip_credentials

server.start(8765)
BASE = "http://127.0.0.1:8765"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


async def wait_for(manager, downloads, timeout=60):
    start = time.time()
    while time.time() - start < timeout:
        manager.tick()
        if all(d.status in ("completed", "error") for d in downloads):
            return
        await asyncio.sleep(0.2)
    raise TimeoutError([(d.name, d.status, d.done, d.size) for d in downloads])


def make_manager():
    tmp = Path(tempfile.mkdtemp())
    cfg = Config(download_dir=str(tmp / "dl"), max_retries=3)
    return tmp, cfg, DownloadManager(cfg, tmp / "state.json")


async def main():
    # 1. multi-segment download with checksum verification
    tmp, cfg, manager = make_manager()
    d = manager.add(BASE + "/big.bin", checksum="sha256:" + server.BIG_SHA256)
    await wait_for(manager, [d])
    assert d.status == "completed", (d.status, d.error)
    assert sha256(d.path) == server.BIG_SHA256 and d.verification == "ok"
    assert d.supports_ranges and not d.segments
    print("1 segments OK:", d.name, d.category)

    # 2. server without Range support
    d = manager.add(BASE + "/norange.bin")
    await wait_for(manager, [d])
    assert d.status == "completed" and sha256(d.path) == server.BIG_SHA256 and not d.supports_ranges
    print("2 no range OK")

    # 3. Content-Disposition with a dangerous name, and category folders
    d = manager.add(BASE + "/cd")
    await wait_for(manager, [d])
    assert d.status == "completed", d.error
    assert "/" not in d.name and d.category == "Documents"
    assert Path(d.path).parent == Path(cfg.download_dir) / "Documents", (d.name, d.path)
    print("3 content-disposition OK:", d.name)

    # 4. unique file names
    d2 = manager.add(BASE + "/cd?x=1")
    await wait_for(manager, [d2])
    assert d2.name != d.name and d2.status == "completed", d2.name
    print("4 unique names OK:", d2.name)

    # 5. automatic retries (503 twice, then success)
    server.COUNTERS["flaky"] = 0
    d = manager.add(BASE + "/flaky.bin")
    await wait_for(manager, [d], 90)
    assert d.status == "completed" and sha256(d.path) == server.BIG_SHA256
    print("5 retries OK")

    # 6. fatal HTTP error
    d = manager.add(BASE + "/404.zip")
    await wait_for(manager, [d])
    assert d.status == "error" and "404" in d.error
    print("6 404 OK:", d.error)

    # 7. wrong checksum is detected
    d = manager.add(BASE + "/small.txt", checksum="0" * 64)
    await wait_for(manager, [d])
    assert d.status == "completed" and d.verification == "ko"
    print("7 checksum mismatch detected OK")

    # 8. pause / resume / persistence
    tmp, cfg, manager = make_manager()
    manager.set_speed_limit(3000)  # 3 MB/s: slow enough to pause in the middle
    d = manager.add(BASE + "/big.bin")
    for _ in range(8):
        manager.tick()
        await asyncio.sleep(0.25)
    manager.pause(d)
    await asyncio.sleep(0.5)
    assert d.status == "paused" and 0 < d.done < d.size, (d.done, d.size)
    done_at_pause = d.done
    assert any(s.remaining for s in d.segments)
    manager.save_state()
    manager2 = DownloadManager(cfg, tmp / "state.json")
    manager2.load_state()
    manager2.limiter.set_rate(0)
    d2 = manager2.downloads[0]
    assert d2.status == "paused" and d2.done == done_at_pause
    manager2.resume(d2)
    await wait_for(manager2, [d2])
    assert d2.status == "completed" and sha256(d2.path) == server.BIG_SHA256, d2.error
    print("8 pause/resume/persistence OK (done at pause:", done_at_pause, ")")

    # 9. the speed limit is respected
    tmp, cfg, manager = make_manager()
    manager.set_speed_limit(4096)  # 4 MB/s for a 12 MB file
    d = manager.add(BASE + "/big.bin")
    start = time.time()
    await wait_for(manager, [d])
    elapsed = time.time() - start
    assert elapsed > 2.0, elapsed
    print(f"9 speed limit OK: 12.1 MB in {elapsed:.1f}s at 4 MB/s")

    # 10. queue: only one download at a time
    tmp, cfg, manager = make_manager()
    cfg.max_concurrent = 1
    manager.set_speed_limit(6000)
    first = manager.add(BASE + "/big.bin")
    second = manager.add(BASE + "/small.txt")
    manager.tick()
    await asyncio.sleep(0.3)
    manager.tick()
    assert first.status == "downloading" and second.status == "queued", (first.status, second.status)
    await wait_for(manager, [first, second])
    assert first.status == second.status == "completed"
    print("10 queue OK")

    # 11. time window
    tmp, cfg, manager = make_manager()
    later = datetime.now() + timedelta(hours=2)
    cfg.time_window = f"{later:%H:%M}-{(later + timedelta(hours=1)):%H:%M}"
    d = manager.add(BASE + "/small.txt")
    manager.tick()
    await asyncio.sleep(0.5)
    manager.tick()
    assert d.status == "queued" and not manager.in_time_window()
    cfg.time_window = ""
    await wait_for(manager, [d])
    assert d.status == "completed"
    cfg.time_window = "23:00-07:00"  # window crossing midnight
    assert isinstance(manager.in_time_window(), bool)
    print("11 time window OK")

    # 12. safe removal of files
    tmp, cfg, manager = make_manager()
    d = manager.add(BASE + "/small.txt")
    await wait_for(manager, [d])
    path = d.path
    assert os.path.exists(path)
    manager.remove(d, True)
    assert not os.path.exists(path) and not manager.downloads
    d = manager.add(BASE + "/small.txt?z")
    await wait_for(manager, [d])
    d.path = "/etc/hostname"  # outside the download folder: must never be deleted
    manager.remove(d, True)
    assert os.path.exists("/etc/hostname")
    print("12 safe removal OK")

    # 13. mirrors
    tmp, cfg, manager = make_manager()
    d = manager.add(BASE + "/big.bin", mirrors=[BASE + "/big.bin?m=1"])
    await wait_for(manager, [d])
    assert sha256(d.path) == server.BIG_SHA256
    print("13 mirrors OK")

    # 14. parsing helpers
    assert len(expand_pattern("http://x/i[001-120].jpg")) == 120
    assert expand_pattern("http://x/i[001-003].jpg")[0].endswith("i001.jpg")
    assert len(expand_pattern("http://x/[1-2]/[1-3].jpg")) == 6
    urls, options = parse_line('http://a/b.zip -o "my file.zip" -r http://ref -H "X-T: 1" '
                               '-n 4 --limit 100 -m http://m/b.zip')
    assert urls == ["http://a/b.zip"] and options["name"] == "my file.zip"
    assert options["headers"] == {"Referer": "http://ref", "X-T": "1"}
    assert options["max_segments"] == 4 and options["mirrors"] == ["http://m/b.zip"]
    assert options["speed_limit_kb"] == 100
    urls, _ = parse_line("http://a/1 http://a/2 -r x")
    assert len(urls) == 2
    try:
        parse_line("http://a --bogus")
        raise AssertionError()
    except ValueError:
        pass
    assert detect_kind("magnet:?xt=urn:btih:abc") == "torrent"
    assert detect_kind("https://www.youtube.com/watch?v=1") == "video"
    assert detect_kind("http://a/b.zip") == "http"
    try:
        manager.add("ftp://x/y")
        raise AssertionError()
    except ValueError:
        pass
    page_links = ["big.bin", "/cd.pdf", "img/a.png", "mailto:x", "/page2", "big.bin#frag"]
    links = filter_links(BASE + "/page", page_links, set())
    assert links == [BASE + "/cd.pdf", BASE + "/img/a.png"], links
    assert filter_links(BASE + "/page", ["big.bin", "big.bin#f", "x.zip"], {"bin"}) == [BASE + "/big.bin"]
    assert filter_links(BASE, ["a.pdf", "b.zip"], {"pdf"}) == [BASE + "/a.pdf"]
    assert filename_from_headers("attachment; filename*=UTF-8''%C3%A9t%C3%A9.txt") == "été.txt"
    print("14 parsing OK")

    # 15. torrent: add a magnet link and pause it (needs libtorrent)
    try:
        import libtorrent  # noqa: F401
    except ImportError:
        print("15 torrent skipped (libtorrent is not installed)")
    else:
        tmp, cfg, manager = make_manager()
        d = manager.add("magnet:?xt=urn:btih:" + "a" * 40 + "&dn=test")
        for _ in range(6):
            manager.tick()
            await asyncio.sleep(0.5)
        assert d.status == "downloading" and d.kind == "torrent", (d.status, d.error)
        manager.pause(d)
        await asyncio.sleep(0.5)
        assert d.status == "paused" and d.handle is None
        print("15 torrent (add/pause magnet) OK:", d.name)

    # 16. relative download folder: resuming from another working directory
    tmp = Path(tempfile.mkdtemp())
    (tmp / "a").mkdir()
    (tmp / "b").mkdir()
    os.chdir(tmp / "a")
    cfg = Config(download_dir="Downloads")  # relative on purpose
    manager = DownloadManager(cfg, tmp / "state.json")
    manager.set_speed_limit(2000)
    d = manager.add(BASE + "/big.bin")
    for _ in range(6):
        manager.tick()
        await asyncio.sleep(0.3)
    manager.pause(d)
    await asyncio.sleep(0.5)
    manager.save_state()
    os.chdir(tmp / "b")
    manager2 = DownloadManager(cfg, tmp / "state.json")
    manager2.load_state()
    manager2.limiter.set_rate(0)
    d2 = manager2.downloads[0]
    manager2.resume(d2)
    await wait_for(manager2, [d2])
    assert d2.status == "completed" and os.path.isabs(d2.path), (d2.status, d2.error)
    print("16 relative folder OK")

    # 17. saved files are private (mode 600), even if an old file had wider permissions
    tmp, cfg, manager = make_manager()
    state_path = tmp / "state.json"
    state_path.write_text("{}")
    os.chmod(state_path, 0o644)
    manager.add(BASE + "/small.txt")
    assert stat.S_IMODE(os.stat(state_path).st_mode) == 0o600
    cfg.save(tmp / "config.json")
    assert stat.S_IMODE(os.stat(tmp / "config.json").st_mode) == 0o600
    print("17 private files (600) OK")

    # 18. If-Range: resuming works when the file is unchanged...
    server.SEEN["if_range"].clear()
    server.STATE["etag"] = '"v1"'
    tmp, cfg, manager = make_manager()
    manager.set_speed_limit(3000)
    d = manager.add(BASE + "/etag.bin")
    for _ in range(8):
        manager.tick()
        await asyncio.sleep(0.25)
    manager.pause(d)
    await asyncio.sleep(0.5)
    assert d.validator == '"v1"' and 0 < d.done < d.size
    manager.set_speed_limit(0)
    manager.resume(d)
    await wait_for(manager, [d])
    assert d.status == "completed" and sha256(d.path) == server.BIG_SHA256, d.error
    assert server.SEEN["if_range"] and set(server.SEEN["if_range"]) == {'"v1"'}
    print("18a If-Range, unchanged file OK")

    # ... and the change of a file is detected instead of silently corrupting it
    manager.set_speed_limit(3000)
    d = manager.add(BASE + "/etag.bin?second")
    for _ in range(8):
        manager.tick()
        await asyncio.sleep(0.25)
    manager.pause(d)
    await asyncio.sleep(0.5)
    assert 0 < d.done < d.size
    server.STATE["etag"] = '"v2"'  # the file changes on the server
    manager.set_speed_limit(0)
    manager.resume(d)
    await wait_for(manager, [d])
    assert d.status == "error" and "changed" in d.error, (d.status, d.error)
    manager.restart(d)  # the user restarts from scratch: the new version is downloaded
    await wait_for(manager, [d])
    assert d.status == "completed" and d.validator == '"v2"' and sha256(d.path) == server.BIG_SHA256
    print("18b If-Range, modified file detected OK")

    # 19. HTTP authentication (401): credentials are requested, then reused for the host
    tmp, cfg, manager = make_manager()
    requests = []
    manager.on_auth_required = lambda download, realm: requests.append((download.id, realm))
    first = manager.add(BASE + "/secret.bin")
    second = manager.add(BASE + "/secret.bin?two")
    await wait_for(manager, [first, second])
    assert first.status == second.status == "error" and first.needs_auth and second.needs_auth
    assert "Authentication required" in first.error and len(requests) == 2 and requests[0][1] == "test zone"
    manager.set_credentials(BASE, "alice", "wrong")
    await wait_for(manager, [first, second])  # wrong password: asks again
    assert first.status == "error" and first.needs_auth and len(requests) == 4
    manager.set_credentials(BASE, "alice", "s3cret")
    await wait_for(manager, [first, second])
    assert first.status == second.status == "completed", (first.error, second.error)
    assert sha256(first.path) == server.BIG_SHA256
    manager.save_state()
    assert "s3cret" not in (tmp / "state.json").read_text()  # never written to disk
    print("19 authentication OK")

    # 20. log: private file, secrets redacted
    log_path = tmp / "logs" / "fdm_tui.log"
    assert setup_logging(log_path) == log_path
    manager.add("http://bob:pw123@127.0.0.1:8765/small.txt?token=SECRET123")
    d = manager.downloads[-1]
    await wait_for(manager, [d])
    missing = manager.add(BASE + "/404.zip")
    await wait_for(manager, [missing])
    text = log_path.read_text()
    assert "added" in text and "completed" in text and "failed" in text and "Traceback" in text
    assert "SECRET123" not in text and "pw123" not in text and "bob" not in text
    assert stat.S_IMODE(os.stat(log_path).st_mode) == 0o600
    print("20 log OK")

    # 21. URL display helpers
    assert strip_credentials("http://u:p@host:8080/a?b=1") == "http://host:8080/a?b=1"
    assert strip_credentials("http://host/a") == "http://host/a"
    assert redact_url("https://u:p@host/a/b?token=x#frag") == "https://host/a/b?…"
    assert redact_url("magnet:?xt=urn:btih:abc") == "magnet:?…"
    print("21 url helpers OK")

    # 22. cookies.txt parsing: HttpOnly prefix, comments, space-separated fields, bad lines
    sample = (
        "# Netscape HTTP Cookie File\n"
        "\n"
        "example.com\tFALSE\t/\tFALSE\t0\tsession\tabc\n"
        "#HttpOnly_.example.com\tTRUE\t/private\tTRUE\t4102444800\ttoken\txyz\n"
        "# a comment\n"
        "spaces.org  FALSE  /  FALSE  0  name  some value\n"
        "broken line\n"
        "bad.org\tFALSE\t/\tFALSE\tnot-a-number\tn\tv\n"
    )
    entries = parse_cookies(sample)
    assert [e.name for e in entries] == ["session", "token", "name"], entries
    assert entries[1].include_subdomains and entries[1].secure and entries[1].path == "/private"
    assert entries[1].domain == ".example.com" and entries[0].expires == 0
    assert entries[2].value == "some value"
    try:
        parse_cookies("nothing useful here") or load_cookies("/nonexistent/cookies.txt")
        raise AssertionError()
    except ValueError:
        pass
    print("22 cookies.txt parsing OK")

    # 23. cookies are sent where they belong, and only there
    tmp, cfg, manager = make_manager()
    future = int(time.time()) + 3600
    cookies_path = tmp / "cookies.txt"
    cookies_path.write_text(
        "# Netscape HTTP Cookie File\n"
        "127.0.0.1\tFALSE\t/\tFALSE\t0\tsession\tabc123\n"
        f"#HttpOnly_127.0.0.1\tFALSE\t/\tFALSE\t{future}\ttoken\tt0k\n"
        "example.org\tFALSE\t/\tFALSE\t0\tother\tx\n"             # another site
        "127.0.0.1\tFALSE\t/\tFALSE\t1\texpired\t1\n"              # expired in 1970
        "127.0.0.1\tFALSE\t/\tTRUE\t0\tsecure\t1\n"                # Secure: never over plain http
        "127.0.0.1\tFALSE\t/nowhere\tFALSE\t0\tpath2\t1\n"         # another path
    )
    os.chmod(cookies_path, 0o600)
    d = manager.add(BASE + "/cookie-echo.txt", cookies_file=str(cookies_path))
    await wait_for(manager, [d])
    assert d.status == "completed", d.error
    sent = {c.split("=")[0] for c in Path(d.path).read_text().removeprefix("Cookie: ").split("; ") if c}
    assert sent == {"session", "token"}, sent
    # the cookie values are never written to the saved state, only the file path
    manager.save_state()
    state_text = (tmp / "state.json").read_text()
    assert "abc123" not in state_text and "t0k" not in state_text and "cookies.txt" in state_text
    # a download that needs the cookie fails without it...
    denied = manager.add(BASE + "/cookie.bin")
    await wait_for(manager, [denied])
    assert denied.status == "error" and "403" in denied.error
    # ...and works with it, per download or through the global setting
    allowed = manager.add(BASE + "/cookie.bin?a", cookies_file=str(cookies_path))
    await wait_for(manager, [allowed])
    assert allowed.status == "completed" and sha256(allowed.path) == hashlib.sha256(server.SMALL_DATA).hexdigest()
    cfg.cookies_file = str(cookies_path)
    global_cookie = manager.add(BASE + "/cookie.bin?b")
    await wait_for(manager, [global_cookie])
    assert global_cookie.status == "completed", global_cookie.error
    cfg.cookies_file = ""
    print("23 cookies sent only where they belong OK")

    # 24. cookies are not sent to another host after a redirect
    redirected = manager.add(BASE + "/redirect-cookie", cookies_file=str(cookies_path))
    await wait_for(manager, [redirected])
    assert redirected.status == "completed", redirected.error
    assert Path(redirected.path).read_text().strip() == "Cookie:", Path(redirected.path).read_text()
    print("24 no cookie leak after a redirect OK")

    # 25. invalid cookie files are refused, and a readable-by-all file triggers a warning
    for bad in ("/nonexistent/cookies.txt", str(tmp / "empty.txt")):
        (tmp / "empty.txt").write_text("not a cookies file\n")
        try:
            manager.add(BASE + "/small.txt?c", cookies_file=bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    warnings = []
    manager.notify = lambda message, severity="information": warnings.append((severity, message))
    os.chmod(cookies_path, 0o644)
    manager.add(BASE + "/small.txt?d", cookies_file=str(cookies_path))
    assert warnings and warnings[0][0] == "warning" and "chmod 600" in warnings[0][1]
    print("25 invalid cookie files refused OK")

    print("\nALL ENGINE TESTS PASSED")


asyncio.run(main())
