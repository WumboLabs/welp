"""HelicopterBench browser verification harness (SPEC §4.11).

Runs a submitted HTML5 helicopter game inside a disposable bubblewrap
sandbox and verifies REQUIRED GAMEPLAY BEHAVIOR through the Chrome DevTools
Protocol — never source inspection. Isolation: isolated mount namespace
(host root never mounted; only read-only runtime trees), isolated
user/pid/ipc namespaces, isolated NETWORK namespace (loopback is raised
inside the namespace; no external network exists at all), fresh tmpfs for
the browser profile, no environment inheritance, and a hard host-side
wall-clock timeout (fail-closed). A small self-contained CDP driver runs
INSIDE the same namespace, launches the browser binary itself, drives real
input events, samples game state and frames, and writes one bounded JSON
result to a host-opened capture file.

The frozen submission contract requires an instrumentation hook:
``window.__HELICOPTER_STATE__`` with {y, vy?, score, crashed, gameOver,
difficulty, distance, obstacles:[{x}...]} updated per frame, and restart on
a click after game over. This makes every required mechanic mechanically
verifiable for ANY conforming implementation without reading its source.
Visual quality/playability (the 10-point category) is qualitative-review
only; the harness only records screenshot evidence for it.

All environment failures (browser missing, sandbox denied, driver timeout)
return an explicit environment-error record — a technical INVALID, never a
model outcome.
"""
import json
import os
import shutil
import signal
import struct
import subprocess
import tempfile
import time
from pathlib import Path

DRIVER_PATH = Path(__file__).resolve().parent / "heli_cdp_driver.py"

BROWSER_CANDIDATES = ("brave-browser-stable", "brave-browser", "chromium",
                      "chromium-browser", "google-chrome-stable", "google-chrome")

# Frozen observation schedule (seconds, wall clock inside the namespace):
T_LOAD_SETTLE = 1.0
T_LIVELINESS_WINDOW = 0.8
T_FLY_WINDOW = 6.0          # score/difficulty/obstacle observation window
T_GRAVITY_SAMPLE = 1.2      # held vs released altitude sampling


def find_browser():
    for name in BROWSER_CANDIDATES:
        found = shutil.which(name)
        if found:
            return found
    return None


# ---------------------------------------------------------------------------
# Sandbox launch


def verify_game(html_bytes: bytes, *, browser_binary: str,
                work_root: Path, timeout_seconds: float = 120.0,
                driver_source: str | None = None) -> dict:
    """Verify one submitted artifact; returns the frozen verification record.
    Environment failures return {'environment_error': reason} — never a
    model outcome."""
    if driver_source is None:
        driver_source = DRIVER_PATH.read_text()
    # Resolve the browser to its REAL file (brave/chromium are often
    # /usr/bin symlinks into /opt); its resource directory is bound read-only
    # at the IDENTICAL path so internal relative lookups keep working.
    resolved = Path(shutil.which(browser_binary) or browser_binary)
    real = Path(os.path.realpath(resolved))
    browser_binary = str(real)
    browser_dir = str(real.parent)
    scratch = Path(tempfile.mkdtemp(dir=work_root, prefix="heli-verify-"))
    result_path = scratch / "verification-result.json"
    result_fd = os.open(result_path,
                        os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    work = scratch / "work"
    work.mkdir()
    (work / "game.html").write_bytes(html_bytes)
    argv = [
        "bwrap",
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        "--ro-bind", "/usr", "/usr",
        "--ro-bind-try", "/lib", "/lib",
        "--ro-bind-try", "/lib64", "/lib64",
        "--ro-bind-try", "/bin", "/bin",
        "--ro-bind-try", "/sbin", "/sbin",
        "--proc", "/proc",
        "--dev", "/dev",
        "--tmpfs", "/tmp",
        "--ro-bind", "/etc/fonts", "/etc/fonts",
        "--ro-bind", browser_dir, browser_dir,
        "--ro-bind", str(work), "/work",
        "--tmpfs", "/profile",
        "--bind-fd", str(result_fd), "/out/result.json",
        "--chdir", "/tmp",
        "--setenv", "PATH", "/usr/bin:/bin",
        "--setenv", "HOME", "/tmp",
        "--setenv", "TMPDIR", "/tmp",
        "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
        "--setenv", "PYTHONUNBUFFERED", "1",
        "--",
        "python3", "-",
        "/work/game.html", "/out/result.json", browser_binary,
    ]
    start = time.monotonic()
    timed_out = False
    returncode = None
    raw_result = b""
    try:
        process = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, cwd=str(scratch),
            pass_fds=(result_fd,), env={"PATH": "/usr/bin"}, start_new_session=True)
        try:
            process.communicate(input=driver_source.encode(), timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
        elapsed = time.monotonic() - start
        returncode = process.returncode
        if not timed_out:
            try:
                os.lseek(result_fd, 0, os.SEEK_SET)
                chunks = []
                remaining = 1048576
                while remaining > 0:
                    chunk = os.read(result_fd, min(65536, remaining))
                    if not chunk:
                        break
                    chunks.append(chunk)
                    remaining -= len(chunk)
                raw_result = b"".join(chunks)
            except OSError:
                raw_result = b""
    finally:
        os.close(result_fd)
        shutil.rmtree(scratch, ignore_errors=True)
    if timed_out:
        return {"environment_error": f"verification timeout after {timeout_seconds}s",
                "sandbox": "bwrap"}
    if not raw_result:
        return {"environment_error": "verification produced no result capture",
                "sandbox": "bwrap", "returncode": returncode}
    try:
        record = json.loads(raw_result.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {"environment_error": "unreadable verification result", "sandbox": "bwrap"}
    record["sandbox"] = "bwrap"
    record["isolation"] = {"mount": "host-root-not-mounted", "network": "namespace-loopback-only",
                           "environment": "cleared", "pid_ipc_uts": "namespaced"}
    record["elapsed_seconds"] = round(elapsed, 3)
    return record
