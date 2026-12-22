"""Start CNC Door Wizard: python main.py"""

import argparse
import errno
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

if sys.version_info < (3, 9):
    sys.exit("CNC Door Wizard needs Python 3.9 or newer")

from doorwizard.app import App
from doorwizard.server import make_server
from doorwizard.store import Store

BROWSERS = (
    "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge",
    "msedge", "chrome", "brave-browser",
)
WINDOWS_BROWSERS = (
    r"Google\Chrome\Application\chrome.exe",
    r"Microsoft\Edge\Application\msedge.exe",
)


def find_browser():
    """A Chromium browser that can show the app in its own window."""
    if sys.platform == "win32":
        for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            for name in WINDOWS_BROWSERS:
                path = Path(os.environ.get(base, "")) / name
                if os.environ.get(base) and path.is_file():
                    return str(path)
    return next(filter(None, map(shutil.which, BROWSERS)), None)


def already_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as page:
            return b"CNC Door Wizard" in page.read(4000)
    except OSError:
        return False


def main():
    parser = argparse.ArgumentParser(description="CNC Door Wizard")
    parser.add_argument("--port", type=int, default=8420)
    parser.add_argument("--data", help="folder for the library, machine and jobs")
    parser.add_argument("--browser", action="store_true", help="use a normal browser tab")
    parser.add_argument("--no-open", action="store_true", help="only start the server")
    options = parser.parse_args()

    store = Store(options.data)
    server = None
    try:
        server = make_server(App(store), options.port)
    except OSError as exc:
        if exc.errno not in (errno.EADDRINUSE, errno.EACCES, 10048, 10013):
            raise
        if not already_running(options.port):
            server = make_server(App(store), 0)
    port = server.server_address[1] if server else options.port
    url = f"http://127.0.0.1:{port}/"
    if server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(f"CNC Door Wizard is running at {url}\nYour data is in {store.root}")
    else:
        print(f"CNC Door Wizard is already running at {url}")

    window = None
    if not options.no_open:
        browser = None if options.browser else find_browser()
        if browser:
            window = subprocess.Popen(
                [browser, f"--app={url}", f"--user-data-dir={store.root / 'window'}",
                 "--window-size=1440,900", "--no-first-run", "--no-default-browser-check"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        else:
            webbrowser.open(url)
    if not server:
        return
    try:
        if window:
            opened = time.monotonic()
            window.wait()
            if time.monotonic() - opened > 3:
                return server.shutdown()
            # The browser refused to start, or passed the page to a window that was open already.
            webbrowser.open(url)
        print("Press Ctrl+C to stop")
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    server.shutdown()


if __name__ == "__main__":
    main()
