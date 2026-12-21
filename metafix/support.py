"""Help actions: show the log file, open the bug report page, and read the licence notices."""
import logging
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlencode
import webbrowser

from . import app_log

ISSUES_URL = "https://github.com/TariqMK/MetaFix/issues/new"
LICENCES_FILE = Path(__file__).with_name("THIRD-PARTY-LICENSES.txt")
log = logging.getLogger(__name__)


def show_command(path, platform=sys.platform):
    """The command that shows a file in Finder, File Explorer or the Linux file manager."""
    if platform == "darwin":
        return ["open", "-R", str(path)]
    if platform == "win32":
        return f'explorer /select,"{path}"'
    return ["xdg-open", str(Path(path).parent)]


def _clean_environment():
    """A built Linux app points LD_LIBRARY_PATH at its own libraries, which breaks other programs."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if original:
            env["LD_LIBRARY_PATH"] = original
    return env


def show_log(path=None):
    """Show the log file in the file manager. On failure the UI shows the path instead."""
    path = Path(path or app_log.LOG_FILE)
    app_log.flush()
    problem = ""
    if not path.is_file():
        problem = "MetaFix could not write a log file."
    else:
        try:
            process = subprocess.Popen(show_command(path), env=_clean_environment(),
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                code = process.wait(timeout=3)
                # Explorer returns 1 even when it worked.
                if code and sys.platform != "win32":
                    problem = "The file manager could not be opened."
            except subprocess.TimeoutExpired:
                pass  # Still open, so it started.
        except OSError:
            problem = "The file manager could not be opened."
    if problem:
        log.warning("View logs: %s", problem)
    return {"ok": not problem, "path": str(path), "message": problem}


def report_url(version, system):
    """Only the version and the operating system go in the link."""
    return f"{ISSUES_URL}?{urlencode({'template': 'bug.yml', 'version': version, 'os': system})}"


def report_problem(version):
    url = report_url(version, app_log.os_name())
    opened = webbrowser.open(url)
    log.info("Report a problem: browser %s", "opened" if opened else "could not be opened")
    return {"ok": bool(opened), "path": url, "message": "" if opened else "The browser could not be opened."}


def licences():
    try:
        return LICENCES_FILE.read_text(encoding="utf-8")
    except OSError:
        return ("MetaFix is free software under the GNU General Public License v3.\n\n"
                "This copy runs from source. Release builds include the notices for the software they bundle.")
