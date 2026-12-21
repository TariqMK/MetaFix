"""Manual update check: asks GitHub for the latest MetaFix release when the user clicks the button."""
import json
import logging
import re
import ssl
import time
import urllib.error
import urllib.request
import webbrowser

import truststore

LATEST_URL = "https://api.github.com/repos/TariqMK/MetaFix/releases/latest"
RELEASES_PREFIX = "https://github.com/TariqMK/MetaFix/releases/"
TIMEOUT_SECONDS = 8

log = logging.getLogger(__name__)

# The release page found by the last check. Only this URL can be opened.
_last_release_url = None


def parse_version(text):
    """Return (major, minor, patch) from 'v1.2.3' or '1.2.3+dev', or None."""
    match = re.match(r"v?(\d+)\.(\d+)\.(\d+)", (text or "").strip())
    return tuple(int(part) for part in match.groups()) if match else None


def ssl_context():
    """Check certificates with the operating system's own verifier, as a browser does.

    Python's own check misses Windows root certificates that Windows hasn't downloaded yet,
    and a built macOS app may have no certificate file at all. Use this for every HTTPS request.
    """
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def fetch_latest():
    """Send one GET to GitHub. Nothing about the user or their files is sent."""
    request = urllib.request.Request(LATEST_URL, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "MetaFix",
    })
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS, context=ssl_context()) as response:
        return json.load(response)


def check(current_version, fetch=None):
    global _last_release_url
    _last_release_url = None
    started = time.monotonic()
    try:
        # Look up fetch_latest at call time, so tests can replace it and stay offline.
        release = (fetch or fetch_latest)()
    except Exception as error:
        log.warning("Update check: api.github.com failed after %.1f s: %r", time.monotonic() - started, error)
        if isinstance(error, urllib.error.URLError) and isinstance(error.reason, ssl.SSLCertVerificationError):
            raise ValueError("Can't check GitHub's security certificate. Check the computer's date and time, "
                             "and any antivirus or VPN that inspects web traffic.") from error
        raise ValueError("Could not reach GitHub to check for updates. Check your connection and try again.") from error
    latest = parse_version(release.get("tag_name"))
    url = release.get("html_url") or ""
    if latest is None or not url.startswith(RELEASES_PREFIX):
        log.warning("Update check: the release information could not be read")
        raise ValueError("GitHub returned release information MetaFix could not read.")
    current = parse_version(current_version) or (0, 0, 0)
    newer = latest > current
    log.info("Update check: api.github.com answered in %.1f s, latest is v%s, this is v%s",
             time.monotonic() - started, ".".join(map(str, latest)), current_version)
    if newer:
        _last_release_url = url
    return {"current": current_version, "latest": ".".join(map(str, latest)), "newer": newer}


def open_release_page():
    if not _last_release_url:
        raise ValueError("Check for updates first.")
    webbrowser.open(_last_release_url)
