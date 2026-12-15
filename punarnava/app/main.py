"""Launch the Punarnava desktop app.

  python -m punarnava.app            # desktop window (pywebview)
  python -m punarnava.app --browser  # same app in your browser (fallback / development)

Both modes are fully offline: the UI talks to a tiny server bound to 127.0.0.1
with a random token, so nothing else (not even other web pages) can call it.
"""
import argparse
import json
import mimetypes
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .api import Api

UI = Path(__file__).resolve().parent / "ui"
FONTS = Path(__file__).resolve().parent.parent.parent / "fonts"
ICON = Path(__file__).resolve().parent.parent.parent / "scripts" / "punarnava.ico"
APP_ID = "Punarnava.Desktop"


def make_server(api: Api, token: str, port: int = 0) -> ThreadingHTTPServer:
    public = {name for name in dir(api) if not name.startswith("_") and callable(getattr(api, name))}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # keep the terminal quiet
            pass

        def _send(self, code, body: bytes, ctype="application/json; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                return self._send(200, (UI / "index.html").read_bytes(), "text/html; charset=utf-8")
            static = {"/app.css": "text/css; charset=utf-8", "/app.js": "text/javascript; charset=utf-8",
                      "/icon.svg": "image/svg+xml"}
            if path in static:
                return self._send(200, (UI / path[1:]).read_bytes(), static[path])
            if path.startswith("/fonts/"):
                f = (FONTS / Path(path).name)
                if f.is_file():
                    return self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "font/ttf")
            self._send(404, b'{"error":"not found"}')

        def do_POST(self):
            if self.headers.get("X-Token") != token:
                return self._send(403, b'{"error":"forbidden"}')
            name = self.path.removeprefix("/api/")
            if name not in public:
                return self._send(404, b'{"error":"unknown method"}')
            try:
                args = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"[]")
                result = getattr(api, name)(*args)
                self._send(200, json.dumps({"result": result}, ensure_ascii=False).encode())
            except Exception as e:
                self._send(400, json.dumps({"error": f"{e}"}, ensure_ascii=False).encode())

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def _log_when_windowless():
    """Started by the desktop shortcut (pythonw.exe) there is no console: send output and
    crash reports to <library>/app.log instead of losing them."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    import os
    home = Path(os.environ.get("PUNARNAVA_HOME", Path.home() / "Punarnava"))
    home.mkdir(parents=True, exist_ok=True)
    log = open(home / "app.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log


def _windows_app_id():
    """Own taskbar identity on Windows, so the window shows Punarnava's icon instead of
    being grouped under Python's."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


def _windows_icon_when_shown(window):
    """pywebview on Windows ignores start(icon=...), so the window (and its taskbar button) shows
    pythonw.exe's icon. Once the window exists, give it Punarnava's icon with WM_SETICON."""
    if sys.platform != "win32" or not ICON.exists():
        return

    def apply():
        try:
            set_window_icon(_own_windows(), ICON)
        except Exception as e:
            print(f"window icon not set: {e}")

    try:
        window.events.shown += apply
    except Exception:
        pass


def _own_windows():
    """Visible top-level windows of this process."""
    import ctypes
    from ctypes import wintypes
    user32, pid, found = ctypes.windll.user32, ctypes.windll.kernel32.GetCurrentProcessId(), []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):  # GW_OWNER
            found.append(hwnd)
        return True

    user32.EnumWindows(each, 0)
    return found


def set_window_icon(hwnds, ico: Path):
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                  ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    WM_SETICON, IMAGE_ICON, LR_LOADFROMFILE = 0x0080, 1, 0x0010
    for which, metric in ((0, 49), (1, 11)):   # ICON_SMALL: SM_CXSMICON, ICON_BIG: SM_CXICON
        size = user32.GetSystemMetrics(metric)
        h = user32.LoadImageW(None, str(ico), IMAGE_ICON, size, size, LR_LOADFROMFILE)
        if not h:
            raise OSError(f"could not load {ico}")
        for hwnd in hwnds:
            user32.SendMessageW(hwnd, WM_SETICON, which, h)


def main(argv=None):
    _log_when_windowless()
    ap = argparse.ArgumentParser(prog="punarnava.app")
    ap.add_argument("--browser", action="store_true", help="open in your browser instead of a window")
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args(argv)

    api, token = Api(), secrets.token_urlsafe(16)
    server = make_server(api, token, a.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/?t={token}"
    threading.Thread(target=server.serve_forever, daemon=True).start()

    if not a.browser:
        try:
            import webview
        except ImportError:
            print("pywebview not installed; opening in your browser instead.")
            a.browser = True
    if a.browser:
        print(f"Punarnava running at {url}  (Ctrl+C to quit)")
        webbrowser.open(url)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        return

    _windows_app_id()
    api.window = webview.create_window("Punarnava · పునర్నవ", url, width=1320, height=880,
                                       min_size=(1024, 680), background_color="#f5efe3",
                                       text_select=True)   # pywebview blocks selecting/copying text by default
    _windows_icon_when_shown(api.window)
    webview.start(icon=str(ICON) if ICON.exists() else None)


if __name__ == "__main__":
    main()
