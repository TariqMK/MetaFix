"""Run external metadata tools without opening a Windows console window."""
import logging
import os
from pathlib import Path
import subprocess
import time

from .app_log import last_lines

SLOW_SECONDS = 5
log = logging.getLogger(__name__)


def run_hidden(command, **kwargs):
    if os.name == 'nt':
        kwargs['creationflags'] = kwargs.get('creationflags', 0) | subprocess.CREATE_NO_WINDOW
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        kwargs['startupinfo'] = startup
    # Arguments are left out: they hold dates and scripts. A fast success is not logged, because
    # large batches run one command per file and log a summary instead.
    tool, started = Path(command[0]).name, time.monotonic()
    try:
        result = subprocess.run(command, **kwargs)
    except (OSError, subprocess.SubprocessError) as error:
        log.warning('%s did not finish after %.1f s: %s', tool, time.monotonic() - started, type(error).__name__)
        raise
    seconds = time.monotonic() - started
    if result.returncode:
        log.warning('%s exit code %s after %.1f s: %s', tool, result.returncode, seconds, last_lines(result.stderr))
    elif seconds >= SLOW_SECONDS:
        log.info('%s took %.1f s', tool, seconds)
    return result
