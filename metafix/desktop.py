"""Native desktop window, server lifecycle, and drag-and-drop bridge."""
import json
import logging
from pathlib import Path
import threading
import time
import webview
from webview.dom import DOMEventHandler
from . import app_log, create_app
from .config import state
from werkzeug.serving import make_server

_window = None
log = logging.getLogger(__name__)

def on_drop(e):
    try:
        if _window.evaluate_js("window.metafixBusy === true"):
            _window.evaluate_js("window.hideDropOverlay()")
            return
        # Try both key names across pywebview versions
        files = (e.get("dataTransfer") or e.get("domTransfer") or {}).get("files", [])
        paths = [f.get("pywebviewFullPath", "") for f in files]
        paths = [p for p in paths if p]
        # pywebview Qt on Windows returns "/D:/path/file" — strip the leading slash
        # Detect: starts with /X: where X is a drive letter
        paths = [p[1:] if (len(p) >= 3 and p[0] == "/" and p[2] == ":") else p for p in paths]
        if not paths:
            log.warning("Drop ignored: %d files in the event, none with a path", len(files))
            return
        # Let the guarded UI action submit paths through the serialized API.
        # Native callbacks never mutate session state independently of the UI.
        safe = json.dumps(paths)
        _window.evaluate_js(f"window.receiveNativeDrop({safe})")
    except Exception:
        log.exception("Drop failed")


def bind(window):
    global _window
    _window = window
    try:
        window.dom.document.events.dragover  += DOMEventHandler(lambda e: None, True, True, debounce=50)
        window.dom.document.events.dragenter += DOMEventHandler(
            lambda e: _window.evaluate_js("window.showDropOverlay()"), True, True)
        window.dom.document.events.dragleave += DOMEventHandler(
            lambda e: _window.evaluate_js("window.hideDropOverlay()"), True, True)
        window.dom.document.events.drop      += DOMEventHandler(on_drop, True, True)
    except Exception:
        log.exception("Drag and drop is not available")


def start_server(server):
    server.serve_forever()


def log_qt():
    """Record the Qt version and settings, and send Qt's own messages to the log."""
    from qtpy import QtCore
    levels = {QtCore.QtMsgType.QtWarningMsg: logging.WARNING, QtCore.QtMsgType.QtCriticalMsg: logging.ERROR,
              QtCore.QtMsgType.QtFatalMsg: logging.CRITICAL, QtCore.QtMsgType.QtInfoMsg: logging.INFO}
    qt_log = logging.getLogger("qt")
    # Page errors arrive here too, under the category "js".
    QtCore.qInstallMessageHandler(lambda kind, context, message: qt_log.log(
        levels.get(kind, logging.DEBUG), "%s: %s", context.category or "default", message))
    log.info("Qt %s", QtCore.qVersion())
    for key in ("exiftool_path", "ffmpeg_path"):
        log.info("Setting %s: %s", key, state["config"].get(key) or "not set")


def log_screens():
    from qtpy.QtGui import QGuiApplication
    screens = [f"{s.size().width()} x {s.size().height()} at {s.devicePixelRatio():g}x" for s in QGuiApplication.screens()]
    log.info("Screens: %d (%s)", len(screens), ", ".join(screens))


def main():
    started = time.monotonic()
    app = create_app()
    log_qt()
    # Bind before opening the window, with a separate port for each instance.
    server = make_server('127.0.0.1', 0, app, threaded=True)
    thread = threading.Thread(target=start_server, args=(server,), daemon=True)
    thread.start()
    try:
        win = webview.create_window(
            'MetaFix', f'http://127.0.0.1:{server.server_port}',
            width=1200, height=820, resizable=True, background_color='#0f0f0f',
        )
        icon = Path(__file__).resolve().parent / 'assets/icon.png'
        if not icon.is_file():
            icon = Path(__file__).resolve().parent.parent / 'docs/assets/icon.png'

        def ready(window):
            bind(window)
            log_screens()
            log.info("Window ready after %.1f s", time.monotonic() - started)

        webview.start(ready, win, gui='qt', icon=str(icon))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        app_log.end()
