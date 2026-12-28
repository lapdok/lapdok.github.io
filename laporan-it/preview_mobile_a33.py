#!/usr/bin/env python3
"""
Samsung Galaxy A33 5G Mobile Preview Server
-----------------------------------------
Aplikasi Python khusus (tanpa dependensi tambahan / hanya pustaka standar)
untuk menguji tampilan mobile situs HTML statis mengikuti ukuran layar
Samsung Galaxy A33 5G.

Spesifikasi layar Samsung Galaxy A33 5G:
- Resolusi fisik : 1080 x 2400 px (rasio 20:9, 6.4" Super AMOLED)
- Skala DPR       : ~2.625
- Viewport CSS    : 412 x 915 px (Portrait) / 915 x 412 px (Landscape)

Fitur:
1. Bingkai perangkat Samsung Galaxy A33 5G (exact CSS viewport 412 x 915 px).
2. Tombol Putar Layar (Portrait <-> Landscape) dan Zoom (Fit / 75% / 85% / 100%).
3. Tombol navigasi cepat ke halaman proyek & kolom alamat URL kustom.
4. Auto-Reload otomatis (Live Reload via SSE) saat file HTML/CSS/JS diubah.
5. Header no-cache agar perubahan CSS/HTML selalu langsung tampil.

Cara pakai:
    python preview_mobile_a33.py
    python preview_mobile_a33.py ./folder-web --port 8010
"""

from __future__ import annotations

import argparse
import functools
import html
import mimetypes
import os
import posixpath
import re
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, Optional, Tuple

mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/json", ".json")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("font/woff", ".woff")

SIMULATOR_PATH = "/__mobile_a33__"
LIVE_RELOAD_ENDPOINT = "/__a33_live_reload__"
IGNORED_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".idea", ".vscode"}
WATCH_EXTENSIONS = {
    ".html", ".htm", ".css", ".js", ".mjs", ".json", ".svg",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico"
}

LIVE_RELOAD_SCRIPT = f"""
<!-- Injected by preview_mobile_a33.py (tidak mengubah file asli) -->
<script>
(function() {{
  if (typeof EventSource === "undefined") return;
  const es = new EventSource("{LIVE_RELOAD_ENDPOINT}");
  let lastVersion = null;
  es.onmessage = function(e) {{
    if (lastVersion === null) {{
      lastVersion = e.data;
    }} else if (e.data !== lastVersion) {{
      window.location.reload();
    }}
  }};
}})();
</script>
""".encode("utf-8")


def build_simulator_html(start_url: str, folder_name: str, has_form: bool, has_history: bool) -> bytes:
    """Membuat antarmuka simulator Samsung Galaxy A33 5G (CSS viewport 412 x 915)."""
    quick_buttons = [f'<button class="nav-chip" data-url="{html.escape(start_url)}">🏠 Beranda</button>']
    if has_form:
        quick_buttons.append('<button class="nav-chip" data-url="/pages/form.html">📝 Form Input</button>')
    if has_history:
        quick_buttons.append('<button class="nav-chip" data-url="/pages/tampildata.html">📂 Riwayat</button>')
    quick_html = "\n        ".join(quick_buttons)

    page = f"""<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Mobile Preview — Samsung Galaxy A33 5G (412×915)</title>
  <style>
    :root {{
      --bg: #0f172a;
      --panel: #1e293b;
      --border: #334155;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      background: radial-gradient(circle at top, #1e293b 0%, #0f172a 65%);
      color: var(--text);
      display: flex;
      flex-direction: column;
    }}
    .topbar {{
      background: rgba(15, 23, 42, 0.92);
      border-bottom: 1px solid var(--border);
      padding: 10px 16px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      position: sticky;
      top: 0;
      z-index: 20;
    }}
    .brand {{
      display: flex;
      flex-direction: column;
      gap: 2px;
    }}
    .brand strong {{ font-size: 14px; color: #fff; }}
    .brand small {{ font-size: 11px; color: var(--accent); }}
    .controls {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 6px;
    }}
    .ctrl-btn, .nav-chip, .zoom-select {{
      background: var(--panel);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 7px;
      padding: 6px 10px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      font-family: inherit;
    }}
    .ctrl-btn:hover, .nav-chip:hover {{ border-color: var(--accent); color: #fff; }}
    .ctrl-btn.active {{ background: #0284c7; border-color: #38bdf8; color: #fff; }}
    .url-bar {{
      display: flex;
      align-items: center;
      gap: 6px;
      flex: 1;
      min-width: 210px;
      max-width: 380px;
    }}
    .url-bar input {{
      flex: 1;
      background: #0b1220;
      color: #e2e8f0;
      border: 1px solid var(--border);
      border-radius: 7px;
      padding: 6px 10px;
      font-size: 12px;
      font-family: ui-monospace, SFMono-Regular, monospace;
    }}
    .subbar {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: center;
      gap: 6px;
      padding: 8px 12px 0;
    }}
    .stage {{
      flex: 1;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: flex-start;
      padding: 18px 16px 32px;
      overflow: auto;
    }}
    .scale-wrap {{
      transform-origin: top center;
      transition: transform 0.15s ease;
    }}
    /* Bingkai Samsung Galaxy A33 5G */
    .phone-frame {{
      background: #090d16;
      border-radius: 42px;
      padding: 14px 12px 16px;
      border: 3px solid #334155;
      box-shadow:
        0 24px 60px rgba(0, 0, 0, 0.55),
        inset 0 0 0 1px rgba(255, 255, 255, 0.08);
      display: inline-flex;
      flex-direction: column;
      align-items: center;
      position: relative;
    }}
    .phone-frame.landscape {{
      padding: 12px 16px;
      border-radius: 38px;
      flex-direction: row;
    }}
    .status-strip {{
      width: 412px;
      height: 26px;
      background: #000;
      color: #e2e8f0;
      border-radius: 26px 26px 0 0;
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 0 18px;
      font-size: 11px;
      font-weight: 600;
      position: relative;
    }}
    /* Infinity-U notch khas Galaxy A33 */
    .notch {{
      position: absolute;
      top: 0;
      left: 50%;
      transform: translateX(-50%);
      width: 34px;
      height: 18px;
      background: #090d16;
      border-radius: 0 0 14px 14px;
      display: flex;
      align-items: center;
      justify-content: center;
    }}
    .notch::after {{
      content: "";
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: #1e293b;
      border: 1px solid #475569;
    }}
    .phone-frame.landscape .status-strip {{
      display: none;
    }}
    .screen {{
      width: 412px;
      height: 915px;
      border: 0;
      background: #fff;
      display: block;
      border-radius: 0 0 26px 26px;
    }}
    .phone-frame.landscape .screen {{
      width: 915px;
      height: 412px;
      border-radius: 24px;
    }}
    .gesture-bar {{
      width: 116px;
      height: 4px;
      background: rgba(148, 163, 184, 0.55);
      border-radius: 999px;
      margin-top: 9px;
    }}
    .phone-frame.landscape .gesture-bar {{
      display: none;
    }}
    .dim-pill {{
      margin-top: 10px;
      font-size: 11px;
      color: var(--muted);
      background: rgba(15, 23, 42, 0.75);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 4px 12px;
    }}
  </style>
</head>
<body>
  <div class="topbar">
    <div class="brand">
      <strong>📱 Samsung Galaxy A33 5G — Mobile Preview</strong>
      <small>Folder: {html.escape(folder_name)} · Viewport CSS 412×915 px (1080×2400 @ DPR 2.625)</small>
    </div>

    <div class="url-bar">
      <input type="text" id="url-input" value="{html.escape(start_url)}" aria-label="URL Halaman">
      <button class="ctrl-btn" id="btn-go">Buka</button>
    </div>

    <div class="controls">
      <button class="ctrl-btn active" id="btn-portrait">Portrait</button>
      <button class="ctrl-btn" id="btn-landscape">Landscape</button>
      <select class="zoom-select" id="zoom-select" aria-label="Skala Zoom">
        <option value="fit" selected>Zoom: Fit Layar</option>
        <option value="1">Zoom: 100%</option>
        <option value="0.9">Zoom: 90%</option>
        <option value="0.8">Zoom: 80%</option>
        <option value="0.7">Zoom: 70%</option>
      </select>
      <button class="ctrl-btn" id="btn-reload">↻ Reload</button>
      <button class="ctrl-btn" id="btn-open-raw">↗ Tab Baru</button>
    </div>
  </div>

  <div class="subbar">
    {quick_html}
  </div>

  <div class="stage" id="stage">
    <div class="scale-wrap" id="scale-wrap">
      <div class="phone-frame" id="phone-frame">
        <div class="status-strip">
          <span id="clock-label">09:30</span>
          <div class="notch"></div>
          <span>5G · 92%</span>
        </div>
        <iframe id="device-screen" class="screen" src="{html.escape(start_url)}" title="Samsung Galaxy A33 Preview"></iframe>
        <div class="gesture-bar"></div>
      </div>
    </div>
    <div class="dim-pill" id="dim-pill">412 × 915 px (Portrait) · Skala otomatis</div>
  </div>

  <script>
    (function() {{
      const frame = document.getElementById("phone-frame");
      const screen = document.getElementById("device-screen");
      const scaleWrap = document.getElementById("scale-wrap");
      const zoomSelect = document.getElementById("zoom-select");
      const btnPortrait = document.getElementById("btn-portrait");
      const btnLandscape = document.getElementById("btn-landscape");
      const urlInput = document.getElementById("url-input");
      const dimPill = document.getElementById("dim-pill");
      const clockLabel = document.getElementById("clock-label");
      let isLandscape = false;

      function updateClock() {{
        const now = new Date();
        const hh = String(now.getHours()).padStart(2, "0");
        const mm = String(now.getMinutes()).padStart(2, "0");
        clockLabel.textContent = hh + ":" + mm;
      }}
      updateClock();
      setInterval(updateClock, 30000);

      function applyScale() {{
        const raw = zoomSelect.value;
        let scale = 1;
        if (raw === "fit") {{
          const availW = window.innerWidth - 64;
          const availH = window.innerHeight - 170;
          const targetW = isLandscape ? 950 : 445;
          const targetH = isLandscape ? 445 : 980;
          scale = Math.min(1, availW / targetW, availH / targetH);
          scale = Math.max(0.45, Math.round(scale * 100) / 100);
        }} else {{
          scale = parseFloat(raw) || 1;
        }}
        scaleWrap.style.transform = `scale(${{scale}})`;
        const w = isLandscape ? 915 : 412;
        const h = isLandscape ? 412 : 915;
        const mode = isLandscape ? "Landscape" : "Portrait";
        dimPill.textContent = `${{w}} × ${{h}} px (${{mode}}) · Zoom ${{Math.round(scale * 100)}}%`;
      }}

      function setOrientation(landscape) {{
        isLandscape = landscape;
        frame.classList.toggle("landscape", landscape);
        btnPortrait.classList.toggle("active", !landscape);
        btnLandscape.classList.toggle("active", landscape);
        applyScale();
      }}

      function navigateTo(url) {{
        const cleaned = (url || "/index.html").trim();
        const finalUrl = cleaned.startsWith("/") ? cleaned : "/" + cleaned;
        urlInput.value = finalUrl;
        screen.src = finalUrl;
      }}

      btnPortrait.addEventListener("click", () => setOrientation(false));
      btnLandscape.addEventListener("click", () => setOrientation(true));
      zoomSelect.addEventListener("change", applyScale);
      window.addEventListener("resize", applyScale);

      document.getElementById("btn-go").addEventListener("click", () => navigateTo(urlInput.value));
      urlInput.addEventListener("keydown", (e) => {{
        if (e.key === "Enter") navigateTo(urlInput.value);
      }});
      document.getElementById("btn-reload").addEventListener("click", () => {{
        try {{
          screen.contentWindow.location.reload();
        }} catch {{
          screen.src = screen.src;
        }}
      }});
      document.getElementById("btn-open-raw").addEventListener("click", () => {{
        window.open(urlInput.value || "/", "_blank");
      }});
      document.querySelectorAll(".nav-chip").forEach(btn => {{
        btn.addEventListener("click", () => navigateTo(btn.dataset.url));
      }});
      screen.addEventListener("load", () => {{
        try {{
          const loc = screen.contentWindow.location;
          urlInput.value = loc.pathname + loc.search;
        }} catch {{}}
      }});

      applyScale();
    }})();
  </script>
</body>
</html>
"""
    return page.encode("utf-8")


def snapshot_directory(root: Path) -> Dict[str, float]:
    state: Dict[str, float] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS]
        for fname in filenames:
            fpath = Path(dirpath) / fname
            if fpath.suffix.lower() in WATCH_EXTENSIONS:
                try:
                    state[str(fpath)] = fpath.stat().st_mtime
                except OSError:
                    pass
    return state


class FileWatcher:
    def __init__(self, root: Path, interval: float = 0.6) -> None:
        self.root = root
        self.interval = interval
        self.version = 1
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._last_state = snapshot_directory(root)
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def get_version(self) -> int:
        with self._lock:
            return self.version

    def _run(self) -> None:
        while not self._stop_event.is_set():
            time.sleep(self.interval)
            current = snapshot_directory(self.root)
            if current != self._last_state:
                self._last_state = current
                with self._lock:
                    self.version += 1
                print(f"  [Reload] Perubahan file terdeteksi (#{self.version})")


class MobileA33Handler(SimpleHTTPRequestHandler):
    def __init__(
        self,
        *args,
        directory: str,
        watcher: Optional[FileWatcher] = None,
        live_reload: bool = True,
        start_url: str = "/index.html",
        **kwargs,
    ) -> None:
        self.site_root = Path(directory).resolve()
        self.watcher = watcher
        self.live_reload = live_reload
        self.start_url = start_url
        super().__init__(*args, directory=str(self.site_root), **kwargs)

    def log_message(self, format: str, *args) -> None:
        code = args[1] if len(args) > 1 else ""
        if self.path.startswith(LIVE_RELOAD_ENDPOINT):
            return
        print(f"  [{self.log_date_time_string()}] {self.command} {self.path} -> {code}")

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

    def _handle_sse(self) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        if self.watcher is None:
            return
        last_sent = -1
        try:
            while True:
                version = self.watcher.get_version()
                if version != last_sent:
                    self.wfile.write(f"data: {version}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    last_sent = version
                time.sleep(0.5)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def _resolve_file(self, raw_path: str) -> Optional[Path]:
        parsed = urllib.parse.urlsplit(raw_path)
        clean_path = posixpath.normpath(urllib.parse.unquote(parsed.path))
        rel = clean_path.lstrip("/")
        candidate = (self.site_root / rel).resolve()
        try:
            candidate.relative_to(self.site_root)
        except ValueError:
            return None
        if candidate.is_file():
            return candidate
        if candidate.is_dir() and (candidate / "index.html").is_file():
            return candidate / "index.html"
        if candidate.with_suffix(".html").is_file():
            return candidate.with_suffix(".html")
        return None

    def _inject_live_reload(self, content: bytes) -> bytes:
        if not self.live_reload:
            return content
        match = re.search(rb"</body\s*>", content, flags=re.IGNORECASE)
        if match:
            return content[:match.start()] + LIVE_RELOAD_SCRIPT + content[match.start():]
        return content + LIVE_RELOAD_SCRIPT

    def _handle_request(self, head_only: bool = False) -> None:
        parsed = urllib.parse.urlsplit(self.path)

        if parsed.path == LIVE_RELOAD_ENDPOINT:
            self._handle_sse()
            return

        if parsed.path == SIMULATOR_PATH or parsed.path == SIMULATOR_PATH + "/":
            has_form = (self.site_root / "pages/form.html").is_file()
            has_history = (self.site_root / "pages/tampildata.html").is_file()
            payload = build_simulator_html(self.start_url, self.site_root.name, has_form, has_history)
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if not head_only:
                self.wfile.write(payload)
            return

        file_path = self._resolve_file(self.path)
        if file_path is None:
            msg = f"<h1>404</h1><p>File <code>{html.escape(self.path)}</code> tidak ditemukan.</p>".encode("utf-8")
            self.send_response(HTTPStatus.NOT_FOUND)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            if not head_only:
                self.wfile.write(msg)
            return

        ctype = self.guess_type(str(file_path)) or "application/octet-stream"
        data = file_path.read_bytes()
        if ctype.startswith("text/html") or file_path.suffix.lower() in {".html", ".htm"}:
            data = self._inject_live_reload(data)
            ctype = "text/html; charset=utf-8"

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    def do_GET(self) -> None:
        self._handle_request(head_only=False)

    def do_HEAD(self) -> None:
        self._handle_request(head_only=True)


def pick_available_port(host: str, preferred_port: int) -> int:
    for port in range(preferred_port, preferred_port + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Simulator pratinjau mobile ukuran layar Samsung Galaxy A33 5G (412x915 CSS px)."
    )
    parser.add_argument(
        "folder",
        nargs="?",
        default=None,
        help="Folder proyek HTML (bawaan: folder skrip jika berisi index.html, selain itu folder saat ini).",
    )
    parser.add_argument(
        "-p", "--port",
        type=int,
        default=8010,
        help="Port server lokal (bawaan: 8010).",
    )
    parser.add_argument(
        "--start",
        default="/index.html",
        help="Halaman awal yang dibuka di dalam layar HP (bawaan: /index.html).",
    )
    parser.add_argument(
        "--no-reload",
        action="store_true",
        help="Matikan fitur auto-refresh (Live Reload).",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Jangan buka browser otomatis.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.folder is None:
        script_dir = Path(__file__).resolve().parent
        cwd = Path.cwd().resolve()
        if (cwd / "index.html").is_file() or (cwd / "index.htm").is_file():
            root = cwd
        elif (script_dir / "index.html").is_file() or (script_dir / "index.htm").is_file():
            root = script_dir
        else:
            root = script_dir
    else:
        root = Path(args.folder).expanduser().resolve()

    if not root.exists() or not root.is_dir():
        print(f"Error: Folder '{root}' tidak ditemukan.", file=sys.stderr)
        return 1

    start_url = args.start if args.start.startswith("/") else "/" + args.start
    port = pick_available_port("127.0.0.1", args.port)
    live_reload = not args.no_reload

    watcher: Optional[FileWatcher] = None
    if live_reload:
        watcher = FileWatcher(root)
        watcher.start()

    handler = functools.partial(
        MobileA33Handler,
        directory=str(root),
        watcher=watcher,
        live_reload=live_reload,
        start_url=start_url,
    )

    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True

    sim_url = f"http://127.0.0.1:{port}{SIMULATOR_PATH}"
    print("=" * 64)
    print("  MOBILE PREVIEW — SAMSUNG GALAXY A33 5G (412 x 915 px)")
    print("=" * 64)
    print(f"  Folder situs : {root}")
    print(f"  Simulator    : {sim_url}")
    print(f"  Halaman awal : {start_url}")
    print(f"  Live Reload  : {'Aktif' if live_reload else 'Nonaktif'}")
    print("  Tekan Ctrl+C untuk menghentikan server.")
    print("=" * 64 + "\n")

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(sim_url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  Server mobile preview dihentikan. Sampai jumpa!")
    finally:
        if watcher:
            watcher.stop()
        server.server_close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())