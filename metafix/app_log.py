"""The app's one log file: always on, trims itself, stays on this computer. No UI, so tests can cover it."""
import atexit
import faulthandler
import locale
import logging
import os
from pathlib import Path
import platform
import re
import sys
import threading
import time

APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
LOG_FILE = APP_DIR / "data" / "MetaFix.log"
ENDED = "Session ended"
TRIMMED = b"--- older entries removed ---\n"

log = logging.getLogger("metafix.app")
_handler = None
_fault_file = None
_ended = True


def home_pattern(home, windows=os.name == "nt"):
    """Match the home folder with either slash, also when a repr doubled the backslashes."""
    parts = [part for part in re.split(r"[\\/]+", str(home)) if part]
    if not parts:
        return None
    lead = "" if windows else r"[\\/]+"
    return re.compile(lead + r"[\\/]+".join(map(re.escape, parts)) + r"(?![\w-])", re.IGNORECASE if windows else 0)


_HOME = home_pattern(Path.home())


def hide_home(text):
    return _HOME.sub("~", text) if _HOME else text


def last_lines(text, count=3):
    """The end of a tool's error output, on one line."""
    lines = [line.strip() for line in text.splitlines() if line.strip()] if isinstance(text, str) else []
    return " | ".join(lines[-count:])


class LineFormatter(logging.Formatter):
    """2026-11-18 14:03:22.481 +00:00 INFO    [area] Message, with the home folder shown as ~."""

    def format(self, record):
        moment = time.localtime(record.created)
        offset = time.strftime("%z", moment)
        stamp = f"{time.strftime('%Y-%m-%d %H:%M:%S', moment)}.{int(record.msecs):03d} {offset[:3]}:{offset[3:5]}"
        area = record.name.removeprefix("metafix.")
        text = f"{stamp} {record.levelname:<7} [{area}] {record.getMessage()}"
        if record.exc_info:
            text += "\n" + self.formatException(record.exc_info)
        return hide_home(text)


class TrimmedFileHandler(logging.FileHandler):
    """One log file that drops its oldest lines when it grows past max_bytes. Never raises."""

    def __init__(self, path, max_bytes=1_000_000, keep_bytes=500_000):
        super().__init__(path, encoding="utf-8", errors="replace")
        self.max_bytes, self.keep_bytes = max_bytes, keep_bytes
        self._trim()

    def emit(self, record):
        try:
            super().emit(record)
            if self.stream and os.fstat(self.stream.fileno()).st_size > self.max_bytes:
                self._trim()
        except Exception:
            pass  # A log that can't be written must never stop the app.

    def _trim(self):
        path = Path(self.baseFilename)
        if path.stat().st_size <= self.max_bytes:
            return
        self.stream.close()
        self.stream = None  # FileHandler opens it again on the next write.
        tail = path.read_bytes()[-self.keep_bytes:]
        path.write_bytes(TRIMMED + tail[tail.find(b"\n") + 1:])


def start(version, path=LOG_FILE):
    """Start logging before anything else can fail. Returns False when the file can't be written."""
    global _handler, _ended
    path = Path(path)
    unclosed = False
    logging.raiseExceptions = False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            old = path.read_text(encoding="utf-8", errors="replace")
            unclosed = bool(old.strip()) and not old.rstrip().endswith(ENDED)
            # A native crash is written by faulthandler, which can't hide the home folder itself.
            if unclosed and hide_home(old) != old:
                path.write_text(hide_home(old), encoding="utf-8")
        _handler = TrimmedFileHandler(path)
    except OSError:
        _handler = None
        return False
    _handler.setFormatter(LineFormatter())
    root = logging.getLogger()
    root.addHandler(_handler)
    root.setLevel(logging.INFO)
    # Werkzeug writes a line for every local request, which would bury the useful ones.
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    logging.captureWarnings(True)
    _ended = False
    _install_hooks(path)
    _write_header(version, path, unclosed)
    atexit.register(end)
    return True


def _install_hooks(path):
    global _fault_file
    previous = sys.excepthook

    def main_error(kind, error, trace):
        if not issubclass(kind, KeyboardInterrupt):
            log.error("Unhandled error", exc_info=(kind, error, trace))
        previous(kind, error, trace)

    def thread_error(args):
        if args.exc_type is not SystemExit:
            log.error("Unhandled error in thread %s", args.thread.name if args.thread else "?",
                      exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = main_error
    threading.excepthook = thread_error
    try:
        _fault_file = open(path, "a", encoding="utf-8")
        faulthandler.enable(file=_fault_file)
    except (OSError, ValueError, RuntimeError):
        log.warning("Native crash traces are not available")


def _write_header(version, path, unclosed):
    kind = "development" if re.match(r"0\.0\.0\b", version) else "release" if re.fullmatch(r"\d+\.\d+\.\d+", version) else "test"
    source = "built app" if getattr(sys, "frozen", False) else "run from source"
    log.info("=" * 60)
    log.info("MetaFix v%s (%s build, %s)", version, kind, source)
    log.info("%s, %s, Python %s", os_name(), platform.machine(), platform.python_version())
    log.info("Language and region: %s", ".".join(filter(None, locale.getlocale())) or "not set")
    log.info("Data folder: %s", path.parent)
    if unclosed:
        log.warning("The previous session did not close normally, or MetaFix is already open")


def os_name():
    """The name users know, for example 'macOS 26.1', 'Windows 11' or 'Ubuntu 24.04.1 LTS'."""
    system = platform.system()
    if system == "Darwin":
        return f"macOS {platform.mac_ver()[0]}"
    if system == "Windows":
        build = sys.getwindowsversion().build
        return f"Windows {'11' if build >= 22000 else platform.release()} (build {build})"
    try:
        return platform.freedesktop_os_release()["PRETTY_NAME"]
    except (OSError, KeyError):
        return f"{system} {platform.release()}"


def flush():
    if _handler:
        _handler.flush()


def end():
    """Write the last line of the session, once."""
    global _ended
    if not _ended:
        _ended = True
        log.info(ENDED)
        flush()
