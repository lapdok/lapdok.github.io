#!/usr/bin/env python3
"""
GitHub Pages Local Preview & Pre-Flight Checker
-----------------------------------------------
Aplikasi Python tanpa dependensi tambahan (hanya pustaka standar Python)
untuk menguji pratinjau situs HTML statis sebelum di-hosting ke github.io.

Fitur utama:
1. Server lokal HTTP dengan header no-cache (selalu muat ulang versi terbaru).
2. Live Reload otomatis saat file HTML/CSS/JS disimpan (menggunakan SSE).
3. Simulasi path repositori GitHub Pages (--base-path /nama-repo).
4. Dukungan Clean URLs (/tentang -> /tentang.html) dan halaman 404.html kustom.
5. Deteksi perbedaan huruf besar/kecil (case-sensitivity) ala server Linux GitHub Pages.
6. Pemindaian pra-deploy (pre-flight check) untuk tautan rusak, path absolut,
   dan folder berawalan '_' tanpa file .nojekyll.

Cara pakai:
    python preview_github_pages.py
    python preview_github_pages.py ./folder-web --port 8080
    python preview_github_pages.py ./folder-web --base-path /nama-repo
    python preview_github_pages.py ./folder-web --check-only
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
from typing import Dict, List, Optional, Set, Tuple

# Pastikan tipe MIME umum dikenali dengan benar di semua OS (terutama Windows)
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/json", ".json")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("font/woff", ".woff")
mimetypes.add_type("application/wasm", ".wasm")

LIVE_RELOAD_ENDPOINT = "/__ghpages_live_reload__"
IGNORED_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".idea", ".vscode"}
WATCH_EXTENSIONS = {
    ".html", ".htm", ".css", ".js", ".mjs", ".json", ".svg",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".xml", ".txt", ".md"
}

LIVE_RELOAD_SCRIPT = f"""
<!-- Injected by preview_github_pages.py (tidak mengubah file asli) -->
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
  es.onerror = function() {{
    // Biarkan browser mencoba tersambung kembali otomatis
  }};
}})();
</script>
""".encode("utf-8")


# ---------------------------------------------------------------------------
# Utilitas File & Pemantau Perubahan (Live Reload)
# ---------------------------------------------------------------------------

def snapshot_directory(root: Path) -> Dict[str, float]:
    """Mengambil snapshot waktu modifikasi (mtime) file yang dipantau."""
    state: Dict[str, float] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS]
        for fname in filenames:
            fpath = Path(dirpath) / fname
            if fpath.suffix.lower() in WATCH_EXTENSIONS or fname in {".nojekyll", "CNAME"}:
                try:
                    state[str(fpath)] = fpath.stat().st_mtime
                except OSError:
                    pass
    return state


class FileWatcher:
    """Memantau perubahan file di latar belakang untuk memicu live reload."""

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


def find_case_insensitive_match(root: Path, rel_path: str) -> Optional[Path]:
    """
    Mencari file dengan mengabaikan huruf besar/kecil.
    Digunakan untuk memberi peringatan karena GitHub Pages (Linux) case-sensitive.
    """
    parts = [p for p in rel_path.replace("\\", "/").split("/") if p and p != "."]
    if not parts:
        return root
    current = root
    for part in parts:
        if not current.is_dir():
            return None
        try:
            entries = list(current.iterdir())
        except OSError:
            return None
        matched = next((e for e in entries if e.name.lower() == part.lower()), None)
        if matched is None:
            return None
        current = matched
    return current


def path_has_exact_case(root: Path, target: Path) -> bool:
    """Memastikan setiap segmen nama file/folder cocok persis secara huruf besar/kecil."""
    try:
        rel_parts = target.relative_to(root).parts
    except ValueError:
        return False
    current = root
    for part in rel_parts:
        try:
            names = os.listdir(current)
        except OSError:
            return False
        if part not in names:
            return False
        current = current / part
    return True


# ---------------------------------------------------------------------------
# Pre-Flight Checker untuk GitHub Pages
# ---------------------------------------------------------------------------

ATTR_PATTERN = re.compile(
    r"""(?:href|src)\s*=\s*["']([^"'#?]+)(?:[?#][^"']*)?["']""",
    re.IGNORECASE,
)


def is_external_or_special(url: str) -> bool:
    lowered = url.strip().lower()
    if not lowered:
        return True
    prefixes = (
        "http://", "https://", "//", "mailto:", "tel:", "javascript:",
        "data:", "blob:", "about:", "#"
    )
    return lowered.startswith(prefixes)


def normalize_base_path(base_path: str) -> str:
    """Menormalisasi --base-path menjadi bentuk '/repo' atau '' (kosong)."""
    bp = base_path.strip()
    if not bp or bp == "/":
        return ""
    if not bp.startswith("/"):
        bp = "/" + bp
    return bp.rstrip("/")


def run_preflight_check(root: Path, base_path: str = "") -> Tuple[List[str], List[str]]:
    """
    Memeriksa masalah umum sebelum upload ke github.io.
    Mengembalikan (errors, warnings).
    """
    errors: List[str] = []
    warnings: List[str] = []

    if not (root / "index.html").is_file():
        errors.append("File 'index.html' tidak ditemukan di folder utama (akar situs).")

    # Cek folder berawalan '_' tanpa .nojekyll (Jekyll mengabaikan folder tersebut)
    underscore_dirs = [
        p.name for p in root.iterdir()
        if p.is_dir() and p.name.startswith("_") and p.name not in IGNORED_DIRS
    ]
    if underscore_dirs and not (root / ".nojekyll").exists():
        warnings.append(
            f"Folder berawalan '_' terdeteksi ({', '.join(underscore_dirs)}) tanpa file '.nojekyll'. "
            "GitHub Pages (Jekyll) bisa mengabaikan folder ini; buat file kosong '.nojekyll' jika perlu."
        )

    if not (root / "404.html").is_file():
        warnings.append(
            "File '404.html' belum ada. Disarankan menambahkan halaman 404 kustom untuk GitHub Pages."
        )

    # Cek file HTML
    html_files: List[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS]
        for fname in filenames:
            if fname.lower().endswith((".html", ".htm")):
                html_files.append(Path(dirpath) / fname)

    seen_issues: Set[str] = set()

    for html_file in sorted(html_files):
        rel_html = html_file.relative_to(root).as_posix()
        try:
            content = html_file.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            warnings.append(f"[{rel_html}] Gagal membaca file: {exc}")
            continue

        # Hapus komentar HTML agar contoh yang dikomentari tidak memicu false positive
        content_clean = re.sub(r"<!--.*?-->", "", content, flags=re.DOTALL)

        for match in ATTR_PATTERN.finditer(content_clean):
            raw_ref = html.unescape(match.group(1)).strip()
            if is_external_or_special(raw_ref):
                continue

            decoded_ref = urllib.parse.unquote(raw_ref)

            # Deteksi path absolut dari root '/' saat menggunakan project site (/nama-repo)
            if decoded_ref.startswith("/"):
                if base_path and not decoded_ref.startswith(base_path + "/") and decoded_ref != base_path:
                    key = f"base:{rel_html}:{raw_ref}"
                    if key not in seen_issues:
                        seen_issues.add(key)
                        warnings.append(
                            f"[{rel_html}] Path root-relatif '{raw_ref}' bisa rusak di "
                            f"github.io{base_path}/. Pertimbangkan memakai path relatif "
                            f"(tanpa '/' di depan) atau awalan '{base_path}/'."
                        )
                # Tetap resolusi terhadap root untuk cek keberadaan file
                stripped = decoded_ref
                if base_path and stripped.startswith(base_path + "/"):
                    stripped = stripped[len(base_path):]
                candidate = (root / stripped.lstrip("/")).resolve()
                rel_for_case = stripped.lstrip("/")
            else:
                candidate = (html_file.parent / decoded_ref).resolve()
                try:
                    rel_for_case = candidate.relative_to(root.resolve()).as_posix()
                except ValueError:
                    key = f"escape:{rel_html}:{raw_ref}"
                    if key not in seen_issues:
                        seen_issues.add(key)
                        errors.append(
                            f"[{rel_html}] Tautan '{raw_ref}' keluar dari folder utama situs."
                        )
                    continue

            # Abaikan direktori root '/'
            if candidate == root.resolve():
                continue

            # Cek keberadaan persis (termasuk dukungan Clean URL .html dan index.html dalam folder)
            exists = False
            exact_target: Optional[Path] = None
            if candidate.is_file():
                exists = True
                exact_target = candidate
            elif candidate.is_dir() and (candidate / "index.html").is_file():
                exists = True
                exact_target = candidate / "index.html"
            elif candidate.with_suffix(".html").is_file():
                exists = True
                exact_target = candidate.with_suffix(".html")

            if exists and exact_target is not None:
                # Cek case sensitivity ketat
                if not path_has_exact_case(root.resolve(), exact_target):
                    actual_rel = exact_target.relative_to(root.resolve()).as_posix()
                    key = f"case:{rel_html}:{raw_ref}"
                    if key not in seen_issues:
                        seen_issues.add(key)
                        errors.append(
                            f"[{rel_html}] Perbedaan huruf besar/kecil pada '{raw_ref}' "
                            f"(file asli: '{actual_rel}'). Akan error 404 di GitHub Pages (Linux)!"
                        )
            else:
                # Coba cari versi case-insensitive
                ci_match = find_case_insensitive_match(root.resolve(), rel_for_case)
                if ci_match is not None and ci_match.exists():
                    actual_rel = ci_match.relative_to(root.resolve()).as_posix()
                    key = f"case:{rel_html}:{raw_ref}"
                    if key not in seen_issues:
                        seen_issues.add(key)
                        errors.append(
                            f"[{rel_html}] Perbedaan huruf besar/kecil pada '{raw_ref}' "
                            f"(file asli: '{actual_rel}'). Akan error 404 di GitHub Pages (Linux)!"
                        )
                else:
                    key = f"missing:{rel_html}:{raw_ref}"
                    if key not in seen_issues:
                        seen_issues.add(key)
                        errors.append(
                            f"[{rel_html}] File/tautan tidak ditemukan: '{raw_ref}'."
                        )

    return errors, warnings


def print_preflight_report(errors: List[str], warnings: List[str]) -> None:
    print("\n" + "=" * 64)
    print("  PEMERIKSAAN PRA-HOSTING GITHUB PAGES (PRE-FLIGHT CHECK)")
    print("=" * 64)
    if not errors and not warnings:
        print("  [OK] Semua pemeriksaan dasar lulus! Tidak ditemukan masalah.")
    else:
        if errors:
            print(f"\n  [ERROR] Ditemukan {len(errors)} masalah penting:")
            for err in errors:
                print(f"    - {err}")
        if warnings:
            print(f"\n  [PERINGATAN] Ditemukan {len(warnings)} catatan:")
            for warn in warnings:
                print(f"    - {warn}")
    print("=" * 64 + "\n")


# ---------------------------------------------------------------------------
# HTTP Request Handler (Simulasi GitHub Pages + Live Reload)
# ---------------------------------------------------------------------------

class GitHubPagesHandler(SimpleHTTPRequestHandler):
    def __init__(
        self,
        *args,
        directory: str,
        base_path: str = "",
        watcher: Optional[FileWatcher] = None,
        live_reload: bool = True,
        **kwargs,
    ) -> None:
        self.site_root = Path(directory).resolve()
        self.base_path = base_path
        self.watcher = watcher
        self.live_reload = live_reload
        super().__init__(*args, directory=str(self.site_root), **kwargs)

    def log_message(self, format: str, *args) -> None:
        # Format log yang ringkas dan mudah dibaca
        code = args[1] if len(args) > 1 else ""
        print(f"  [{self.log_date_time_string()}] {self.command} {self.path} -> {code}")

    def end_headers(self) -> None:
        # Nonaktifkan cache browser agar perubahan selalu langsung terlihat
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

    def _handle_live_reload_sse(self) -> None:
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
                    payload = f"data: {version}\n\n".encode("utf-8")
                    self.wfile.write(payload)
                    self.wfile.flush()
                    last_sent = version
                time.sleep(0.5)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def _resolve_site_path(self, raw_path: str) -> Tuple[Optional[Path], Optional[str], Optional[str]]:
        """
        Memetakan URL permintaan ke file di disk mengikuti perilaku GitHub Pages.
        Mengembalikan (file_path, redirect_url, warning_message).
        """
        parsed = urllib.parse.urlsplit(raw_path)
        clean_path = posixpath.normpath(urllib.parse.unquote(parsed.path))
        if not clean_path.startswith("/"):
            clean_path = "/" + clean_path

        # Jika base_path disetel (simulasi github.io/nama-repo)
        if self.base_path:
            if parsed.path == "/":
                return None, self.base_path + "/", None
            if clean_path == self.base_path and not parsed.path.endswith("/"):
                return None, self.base_path + "/", None
            if clean_path == self.base_path:
                rel = ""
            elif clean_path.startswith(self.base_path + "/"):
                rel = clean_path[len(self.base_path) + 1:]
            else:
                return None, None, f"Di luar base-path '{self.base_path}'"
        else:
            rel = clean_path.lstrip("/")

        # Cegah path traversal di luar site_root
        candidate = (self.site_root / rel).resolve()
        try:
            candidate.relative_to(self.site_root)
        except ValueError:
            return None, None, "Akses di luar folder situs ditolak"

        # 1. File ada persis
        if candidate.is_file():
            warn = None
            if not path_has_exact_case(self.site_root, candidate):
                actual = candidate.relative_to(self.site_root).as_posix()
                warn = f"PERINGATAN CASE-SENSITIVE: '{rel}' berbeda huruf besar/kecil dari '{actual}'"
            return candidate, None, warn

        # 2. Direktori -> arahkan dengan '/' lalu sajikan index.html
        if candidate.is_dir():
            if not parsed.path.endswith("/"):
                query = f"?{parsed.query}" if parsed.query else ""
                return None, parsed.path + "/" + query, None
            index_file = candidate / "index.html"
            if index_file.is_file():
                return index_file, None, None
            return None, None, None

        # 3. Clean URLs ala GitHub Pages (/about -> /about.html)
        html_candidate = candidate.with_suffix(".html")
        if html_candidate.is_file():
            warn = None
            if not path_has_exact_case(self.site_root, html_candidate):
                actual = html_candidate.relative_to(self.site_root).as_posix()
                warn = f"PERINGATAN CASE-SENSITIVE: '{rel}.html' berbeda huruf besar/kecil dari '{actual}'"
            return html_candidate, None, warn

        # 4. Tidak ditemukan -> cek apakah ada kesalahan huruf besar/kecil
        ci_match = find_case_insensitive_match(self.site_root, rel)
        if ci_match and ci_match.is_file():
            actual = ci_match.relative_to(self.site_root).as_posix()
            warn = f"ERROR CASE-SENSITIVE: '{rel}' tidak cocok dengan '{actual}' (akan 404 di GitHub Pages!)"
            return None, None, warn

        return None, None, None

    def _inject_live_reload(self, content: bytes) -> bytes:
        if not self.live_reload:
            return content
        # Sisipkan tepat sebelum </body> jika ada, jika tidak di akhir dokumen
        match = re.search(rb"</body\s*>", content, flags=re.IGNORECASE)
        if match:
            idx = match.start()
            return content[:idx] + LIVE_RELOAD_SCRIPT + content[idx:]
        return content + LIVE_RELOAD_SCRIPT

    def _serve_file(self, file_path: Path, status: HTTPStatus = HTTPStatus.OK, head_only: bool = False) -> None:
        ctype = self.guess_type(str(file_path)) or "application/octet-stream"
        is_html = ctype.startswith("text/html") or file_path.suffix.lower() in {".html", ".htm"}

        try:
            data = file_path.read_bytes()
        except OSError:
            self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, "Gagal membaca file")
            return

        if is_html:
            data = self._inject_live_reload(data)
            ctype = "text/html; charset=utf-8"

        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    def _serve_404(self, head_only: bool = False, extra_note: str = "") -> None:
        custom_404 = self.site_root / "404.html"
        if custom_404.is_file():
            self._serve_file(custom_404, status=HTTPStatus.NOT_FOUND, head_only=head_only)
            return

        note_html = f"<p style='color:#b45309;font-size:0.95rem;'>{html.escape(extra_note)}</p>" if extra_note else ""
        body = f"""<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>404 - Halaman Tidak Ditemukan</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; margin: 0; padding: 3rem 1.5rem;
           background: #f8fafc; color: #0f172a; text-align: center; }}
    .card {{ max-width: 520px; margin: 0 auto; background: #fff; border: 1px solid #e2e8f0;
             border-radius: 12px; padding: 2rem; box-shadow: 0 4px 12px rgba(15,23,42,.06); }}
    h1 {{ font-size: 2.2rem; margin: 0 0 .5rem; }}
    code {{ background: #f1f5f9; padding: 2px 6px; border-radius: 4px; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>404</h1>
    <p>Halaman <code>{html.escape(self.path)}</code> tidak ditemukan.</p>
    {note_html}
    <p style="font-size:0.875rem;color:#475569;">Tip: Tambahkan file <code>404.html</code> di folder utama untuk menampilkan halaman error kustom seperti di GitHub Pages.</p>
    <p><a href="{html.escape(self.base_path or '/')}">Kembali ke Beranda</a></p>
  </div>
</body>
</html>""".encode("utf-8")

        if self.live_reload:
            body = self._inject_live_reload(body)

        self.send_response(HTTPStatus.NOT_FOUND)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def _handle_request(self, head_only: bool = False) -> None:
        if self.path.startswith(LIVE_RELOAD_ENDPOINT):
            self._handle_live_reload_sse()
            return

        file_path, redirect_url, warning = self._resolve_site_path(self.path)
        if warning:
            print(f"  [!] {warning}")

        if redirect_url:
            self.send_response(HTTPStatus.MOVED_PERMANENTLY)
            self.send_header("Location", redirect_url)
            self.end_headers()
            return

        if file_path is not None:
            self._serve_file(file_path, status=HTTPStatus.OK, head_only=head_only)
        else:
            self._serve_404(head_only=head_only, extra_note=warning or "")

    def do_GET(self) -> None:
        self._handle_request(head_only=False)

    def do_HEAD(self) -> None:
        self._handle_request(head_only=True)


# ---------------------------------------------------------------------------
# Utilitas Jaringan & Entry Point
# ---------------------------------------------------------------------------

def pick_available_port(host: str, preferred_port: int) -> int:
    """Menggunakan port pilihan, atau mencari port bebas otomatis jika terpakai."""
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
        description="Server pratinjau lokal & pemeriksa pra-deploy untuk GitHub Pages (github.io)."
    )
    parser.add_argument(
        "folder",
        nargs="?",
        default=None,
        help="Folder proyek HTML yang akan diuji (bawaan: folder skrip jika berisi index.html, selain itu folder saat ini).",
    )
    parser.add_argument(
        "-p", "--port",
        type=int,
        default=8000,
        help="Port server lokal (bawaan: 8000).",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Alamat host bind (bawaan: 127.0.0.1). Gunakan 0.0.0.0 untuk akses dari HP di Wi-Fi yang sama.",
    )
    parser.add_argument(
        "-b", "--base-path",
        default="",
        help="Simulasi subpath repositori GitHub Pages, contoh: /portofolio-saya",
    )
    parser.add_argument(
        "--no-reload",
        action="store_true",
        help="Matikan fitur auto-refresh (Live Reload).",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Jangan buka browser secara otomatis saat server dijalankan.",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Hanya jalankan pemeriksaan pra-hosting lalu keluar (tanpa menjalankan server).",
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

    base_path = normalize_base_path(args.base_path)

    # Jalankan pemeriksaan pra-hosting terlebih dahulu
    errors, warnings = run_preflight_check(root, base_path=base_path)
    print_preflight_report(errors, warnings)

    if args.check_only:
        return 1 if errors else 0

    port = pick_available_port(args.host, args.port)
    if port != args.port:
        print(f"  [Info] Port {args.port} sedang digunakan; beralih otomatis ke port {port}.")

    live_reload = not args.no_reload
    watcher: Optional[FileWatcher] = None
    if live_reload:
        watcher = FileWatcher(root)
        watcher.start()

    handler = functools.partial(
        GitHubPagesHandler,
        directory=str(root),
        base_path=base_path,
        watcher=watcher,
        live_reload=live_reload,
    )

    server = ThreadingHTTPServer((args.host, port), handler)
    server.daemon_threads = True

    display_host = "127.0.0.1" if args.host == "0.0.0.0" else args.host
    url = f"http://{display_host}:{port}{base_path}/"

    print("  Server Pratinjau GitHub Pages Berjalan!")
    print(f"  Folder situs : {root}")
    print(f"  Alamat URL   : {url}")
    if base_path:
        print(f"  Mode repo    : Simulasi github.io{base_path}/")
    else:
        print("  Mode repo    : Simulasi username.github.io/ (user site)")
    print(f"  Live Reload  : {'Aktif' if live_reload else 'Nonaktif'}")
    print("  Tekan Ctrl+C untuk menghentikan server.\n")

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  Server dihentikan. Sampai jumpa!")
    finally:
        if watcher:
            watcher.stop()
        server.server_close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())