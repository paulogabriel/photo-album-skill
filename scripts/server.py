#!/usr/bin/env python3
"""Photo album served on your local network. Read-only: originals are never changed."""
import argparse
import hashlib
import hmac
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from PIL import Image, ImageOps

SKILL = Path(__file__).resolve().parent.parent
ASSETS = SKILL / "assets"
# set from the command line (see configure); data lives outside the skill and the photo folder
ROOT = DATA = CACHE = PASSWORD_FILE = None
PORT = 8080

PHOTOS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
RAW = {".cr2", ".psd", ".psb", ".heic", ".tif", ".tiff"}  # converted to JPEG
VIDEOS = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mpg", ".mpeg", ".3gp"}
DOCS = {".pdf"}
SIZES = {"thumb": 360, "view": 2048}

WORKERS = threading.Semaphore(max(2, (os.cpu_count() or 4) // 2))


PASSWORD = TOKEN = ""


def load_password():
    if not PASSWORD_FILE.exists():
        PASSWORD_FILE.write_text(f"{secrets.randbelow(10**6):06d}\n")
        PASSWORD_FILE.chmod(0o600)
    return PASSWORD_FILE.read_text().strip()


def configure(folder, port, password=True):
    """Sets up the photo folder, the data directory and the password."""
    global ROOT, DATA, CACHE, PASSWORD_FILE, PASSWORD, TOKEN, PORT, VIDEO_CACHE
    ROOT = Path(folder).expanduser().resolve()
    if not ROOT.is_dir():
        raise SystemExit(f"Folder not found: {ROOT}")
    PORT = port
    home = Path(os.environ.get("ALBUM_DATA", "~/.photo-album")).expanduser().resolve()
    DATA = home / hashlib.sha1(str(ROOT).encode()).hexdigest()[:12]
    CACHE = DATA / "cache"
    VIDEO_CACHE = CACHE / "videos"
    CACHE.mkdir(parents=True, exist_ok=True)
    home.chmod(0o700)
    PASSWORD_FILE = DATA / "password.txt"
    PASSWORD = load_password() if password else ""
    TOKEN = hmac.new(PASSWORD.encode(), b"album", hashlib.sha256).hexdigest()


def hidden(path):
    """True for what is never served: outside the folder, hidden files, the skill and its data."""
    real = path.resolve()  # links pointing outside the folder are not followed
    if real != ROOT and ROOT not in real.parents:
        return True
    if any(x.startswith(".") for x in real.relative_to(ROOT).parts):
        return True
    return any(real == private or private in real.parents for private in (SKILL, DATA.parent))


def kind(path):
    ext = path.suffix.lower()
    if ext in PHOTOS or ext in RAW:
        return "photo"
    if ext in VIDEOS:
        return "video"
    if ext in DOCS:
        return "doc"
    return None


def safe_path(rel):
    """Resolves a relative path without ever leaving the photo folder."""
    try:
        path = (ROOT / rel.lstrip("/")).resolve()
        return path if not hidden(path) and path.exists() else None
    except (OSError, ValueError):
        return None


NAME_DATE = re.compile(r"(?<!\d)(19[89]\d|20\d\d)[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])(?!\d)")


def date_from_name(name):
    m = NAME_DATE.search(name)
    return "-".join(m.groups()) if m else None


def photo_date(path):
    """Date the photo was taken: EXIF first, then the file name."""
    if path.suffix.lower() in PHOTOS:
        try:
            with Image.open(path) as im:
                exif = im.getexif()
                value = exif.get_ifd(0x8769).get(36867) or exif.get(306)
            date = date_from_name(str(value or "")[:10].replace(":", "-"))
            if date:
                return date
        except Exception:
            pass
    return date_from_name(path.name)


def file_info(path, details=False):
    """Photo date and, for the Columns preview pane, size, dates and dimensions."""
    info = {"date": photo_date(path)}
    if not details:
        return info
    stat = path.stat()
    info.update(size=stat.st_size, modified=int(stat.st_mtime),
                created=int(getattr(stat, "st_birthtime", stat.st_mtime)))
    if path.suffix.lower() in PHOTOS:
        try:
            with Image.open(path) as im:
                width, height = im.size
                if im.getexif().get(274) in (5, 6, 7, 8):  # portrait photo
                    width, height = height, width
            info.update(width=width, height=height)
        except Exception:
            pass
    return info


def find_cover(folder, depth=5):
    """First photo found in the folder (or a subfolder), used as its cover."""
    try:
        entries = sorted((e for e in os.scandir(folder)
                          if not e.name.startswith(".") and not hidden(Path(e.path))),
                         key=lambda e: e.name.lower())
    except OSError:
        return None
    for e in entries:
        if not e.is_dir() and Path(e.name).suffix.lower() in PHOTOS:
            return {"path": str(Path(e.path).relative_to(ROOT)), "v": int(e.stat().st_mtime)}
    if depth:
        for e in reversed(entries):  # newest subfolders first
            if e.is_dir():
                cover = find_cover(e.path, depth - 1)
                if cover:
                    return cover
    return None


def list_folder(folder, covers=False):
    dirs, files = [], []
    with os.scandir(folder) as entries:
        for e in entries:
            if e.name.startswith(".") or hidden(Path(e.path)):
                continue
            rel = str(Path(e.path).relative_to(ROOT))
            if e.is_dir():
                dirs.append({"name": e.name, "path": rel,
                             "cover": find_cover(e.path) if covers else None})
            elif kind(Path(e.name)):
                files.append({"name": e.name, "path": rel, "kind": kind(Path(e.name)),
                              "v": int(e.stat().st_mtime), "date": date_from_name(e.name)})
    dirs.sort(key=lambda d: d["name"].lower())
    files.sort(key=lambda f: f["name"].lower())
    return {"dirs": dirs, "files": files}


def make_jpeg(src, size_name):
    """Builds (once) a smaller JPEG and returns its path in the cache."""
    size = SIZES[size_name]
    stat = src.stat()
    key = hashlib.sha1(f"{src}|{stat.st_mtime_ns}|{stat.st_size}|{size}".encode()).hexdigest()
    out = CACHE / key[:2] / f"{key}.jpg"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    with WORKERS, tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        source = src
        if src.suffix.lower() in VIDEOS:
            source = Path(tmp) / "frame.jpg"
            for seek in ("1", "0"):  # videos shorter than 1s use the first frame
                subprocess.run(["ffmpeg", "-v", "error", "-ss", seek, "-i", str(src),
                                "-frames:v", "1", "-y", str(source)],
                               timeout=60, capture_output=True)
                if source.exists():
                    break
        elif src.suffix.lower() in RAW:
            source = Path(tmp) / "raw.jpg"
            subprocess.run(["sips", "-s", "format", "jpeg", "-Z", str(SIZES["view"]),
                            str(src), "--out", str(source)],
                           timeout=120, capture_output=True, check=True)
        with Image.open(source) as im:
            im.draft("RGB", (size, size))
            im = ImageOps.exif_transpose(im)
            im.thumbnail((size, size))
            result = Path(tmp) / "out.jpg"
            im.convert("RGB").save(result, "JPEG", quality=82)
            os.replace(result, out)
    return out


class Server(ThreadingHTTPServer):
    seen = set()

    def verify_request(self, request, client_address):
        # report each device's first connection, to debug network problems
        if client_address[0] not in self.seen:
            self.seen.add(client_address[0])
            print(f"Device connected: {client_address[0]}", flush=True)
        return True

    def handle_error(self, request, client_address):
        # browsers cancel downloads when switching photos; not an error
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


VIDEO_CACHE = None
VIDEO_CACHE_LIMIT = 20 * 10**9  # above this, the least used conversions are deleted
TRANSCODERS = threading.Semaphore(2)
JOBS = {}  # target -> "preparing" or "error"
JOBS_LOCK = threading.Lock()


def probe(src):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,codec_name,pix_fmt,width,height,level,avg_frame_rate", "-of", "json", str(src)],
                         capture_output=True, timeout=60, check=True).stdout
    streams = json.loads(out).get("streams", [])
    video = next((x for x in streams if x["codec_type"] == "video"), {})
    audio = next((x for x in streams if x["codec_type"] == "audio"), {})
    return video, audio


def tv_friendly(video):
    """H.264 up to Full HD and 30 fps. TVs reject, for example, 4K at 60 fps."""
    num, _, den = video.get("avg_frame_rate", "0/1").partition("/")
    fps = int(num) / int(den) if den and int(den) else 0
    return (video.get("codec_name") == "h264"
            and video.get("pix_fmt") in ("yuv420p", "yuvj420p")
            and max(video.get("width", 0), video.get("height", 0)) <= 1920
            and video.get("level", 0) <= 42 and fps <= 31)


def video_target(src):
    stat = src.stat()
    key = hashlib.sha1(f"v2|{src}|{stat.st_mtime_ns}|{stat.st_size}".encode()).hexdigest()
    return VIDEO_CACHE / f"{key}.mp4"


def prune_videos(keep):
    files = sorted((f for f in VIDEO_CACHE.glob("*.mp4") if not f.name.endswith(".part.mp4")),
                   key=lambda f: f.stat().st_mtime)
    total = sum(f.stat().st_size for f in files)
    for f in files:
        if total <= VIDEO_CACHE_LIMIT:
            break
        if f != keep:
            total -= f.stat().st_size
            f.unlink(missing_ok=True)


def convert(src, out, video, audio):
    """Converts to H.264 + AAC MP4, which plays in almost any browser."""
    part = out.with_suffix(".part.mp4")
    vcodec = ["-c:v", "copy"] if tv_friendly(video) else [
        "-vf", "scale='min(1920,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease"
               ":force_divisible_by=2,fps='min(30,source_fps)',format=yuv420p",
        "-c:v", "h264_videotoolbox", "-allow_sw", "1", "-profile:v", "high",
        "-level:v", "4.1", "-b:v", "8M"]
    acodec = ["-c:a", "copy"] if audio.get("codec_name") == "aac" else [
        "-c:a", "aac", "-ac", "2", "-ar", "48000", "-b:a", "128k"]
    try:
        with TRANSCODERS:
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(src),
                            "-map", "0:v:0", "-map", "0:a:0?", *vcodec, *acodec,
                            "-movflags", "+faststart", str(part)],
                           check=True, timeout=3600, capture_output=True)
        os.replace(part, out)
        with JOBS_LOCK:
            JOBS.pop(out, None)
        prune_videos(out)
    except Exception as err:
        print(f"Could not convert {src.name}: {getattr(err, 'stderr', None) or err}", flush=True)
        part.unlink(missing_ok=True)
        with JOBS_LOCK:
            JOBS[out] = "error"


def prepare_video(src):
    """Tells whether the video can play now; if needed, starts converting in the background."""
    out = video_target(src)
    if out.exists():
        os.utime(out)
        return "ready", out
    with JOBS_LOCK:
        if out in JOBS:
            return JOBS[out], out
    video, audio = probe(src)
    if (src.suffix.lower() in (".mp4", ".m4v") and tv_friendly(video)
            and audio.get("codec_name") in (None, "aac", "mp3")):
        return "ready", src
    with JOBS_LOCK:
        if out not in JOBS:
            JOBS[out] = "preparing"
            VIDEO_CACHE.mkdir(parents=True, exist_ok=True)
            threading.Thread(target=convert, args=(src, out, video, audio), daemon=True).start()
    return "preparing", out


LOGIN = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Photo Album</title>
<style>body{font:16px -apple-system,sans-serif;background:#111;color:#eee;display:grid;place-items:center;height:90vh}
form{display:grid;gap:12px;text-align:center}input,button{font:inherit;padding:12px;border-radius:8px;border:0}
button{background:#3b82f6;color:#fff}</style>
<form method="post" action="/login"><h2>Photo Album</h2>
<input type="password" name="password" inputmode="numeric" placeholder="Password" autofocus required>
<button>Sign in</button></form>
<script>if (localStorage.getItem("lang") === "pt") {
  document.documentElement.lang = "pt-BR";
  document.querySelector("h2").textContent = "Álbum de Fotos";
  document.querySelector("input").placeholder = "Senha";
  document.querySelector("button").textContent = "Entrar";
}</script>"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, *args):
        pass

    def local_host(self):
        host = urlsplit("//" + self.headers.get("Host", "")).hostname or ""
        try:
            ipaddress.ip_address(host)
            return True
        except ValueError:
            return host == "localhost" or host.endswith(".local") or host == socket.gethostname().lower()

    def authorized(self):
        if not PASSWORD:
            return True
        cookie = SimpleCookie(self.headers.get("Cookie", "")).get("album")
        return bool(cookie) and hmac.compare_digest(cookie.value.encode(), TOKEN.encode())

    def send_bytes(self, body, ctype, status=200, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_file(self, path, ctype=None, download=False, cache="private, max-age=86400"):
        size = path.stat().st_size
        start, end, status = 0, size - 1, 200
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes=") and "," not in rng:  # needed for video on iPhone
            a, _, b = rng[6:].partition("-")
            try:
                if a:
                    start, end = int(a), min(int(b), size - 1) if b else size - 1
                else:
                    start = max(size - int(b), 0)
                status = 206
            except ValueError:
                pass
        if status == 206 and (start >= size or start > end):
            return self.send_bytes(b"", "text/plain", 416, [("Content-Range", f"bytes */{size}")])
        self.send_response(status)
        self.send_header("Content-Type", ctype or mimetypes.guess_type(path.name)[0]
                         or "application/octet-stream")
        self.send_header("Content-Length", str(max(end - start + 1, 0)))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", cache)
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download:
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(path.name)}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with path.open("rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(left, 1 << 18))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        rel = query.get("p", [""])[0]
        try:
            if not self.local_host():
                return self.send_error(HTTPStatus.FORBIDDEN)
            if not self.authorized():
                if url.path == "/":
                    return self.send_bytes(LOGIN.encode(), "text/html; charset=utf-8")
                return self.send_error(HTTPStatus.UNAUTHORIZED)
            if url.path.startswith("/assets/"):
                asset = ASSETS / Path(url.path).name
                if asset.suffix not in (".js", ".css", ".ttf") or not asset.is_file():
                    return self.send_error(HTTPStatus.NOT_FOUND)
                ctype = {".js": "text/javascript", ".css": "text/css", ".ttf": "font/ttf"}[asset.suffix]
                return self.send_file(asset, ctype, cache="no-cache")
            if url.path == "/":
                return self.send_file(ASSETS / "index.html", "text/html; charset=utf-8", cache="no-cache")
            path = safe_path(rel)
            if path is None:
                return self.send_error(HTTPStatus.NOT_FOUND)
            if url.path == "/api/list" and path.is_dir():
                return self.send_bytes(json.dumps(list_folder(path, "covers" in query)).encode(),
                                       "application/json")
            if not path.is_file() or not kind(path):
                return self.send_error(HTTPStatus.NOT_FOUND)
            if url.path == "/api/info":
                return self.send_bytes(json.dumps(file_info(path, "details" in query)).encode(),
                                       "application/json")
            if url.path in ("/thumb", "/view"):
                # GIF needs the original to stay animated
                if url.path == "/view" and path.suffix.lower() == ".gif":
                    return self.send_file(path)
                try:
                    jpeg = make_jpeg(path, url.path[1:])
                except Exception as err:
                    print(f"No preview for {path.name}: {err}")
                    return self.send_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
                return self.send_file(jpeg, "image/jpeg")
            if url.path in ("/api/play", "/video") and path.suffix.lower() in VIDEOS:
                try:
                    state, playable = prepare_video(path)
                except Exception as err:
                    print(f"Could not read {path.name}: {err}", flush=True)
                    state, playable = "error", None
                if url.path == "/api/play":
                    return self.send_bytes(json.dumps({"state": state}).encode(), "application/json",
                                           headers=[("Cache-Control", "no-store")])
                if state != "ready":
                    return self.send_error(HTTPStatus.CONFLICT)
                return self.send_file(playable, "video/mp4")
            if url.path == "/file":
                return self.send_file(path, download="dl" in query)
            self.send_error(HTTPStatus.NOT_FOUND)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        if self.path != "/login" or not 0 < length < 1000:
            self.close_connection = True
            return self.send_error(HTTPStatus.BAD_REQUEST)
        if not self.local_host():
            self.close_connection = True
            return self.send_error(HTTPStatus.FORBIDDEN)
        given = parse_qs(self.rfile.read(length).decode(errors="ignore")).get("password", [""])[0]
        with LOGIN_LOCK:  # one attempt at a time, with a delay, against guessing
            ok = hmac.compare_digest(given.strip().encode(), PASSWORD.encode())
            global FAILURES
            FAILURES = 0 if ok else FAILURES + 1
            if not ok:  # after many failures every attempt gets much slower
                time.sleep(1 if FAILURES < 20 else 15)
        headers = [("Location", "/")]
        if ok:
            headers.append(("Set-Cookie",
                            f"album={TOKEN}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax"))
        self.send_bytes(b"", "text/plain", 303, headers)


LOGIN_LOCK = threading.Lock()
FAILURES = 0


def local_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def main():
    args = argparse.ArgumentParser(description="Photo album for your local network (read-only).")
    args.add_argument("folder", help="folder with your photos")
    args.add_argument("--port", type=int, default=8080)
    args.add_argument("--no-password", action="store_true", help="anyone on the network will be able to see the photos")
    opts = args.parse_args()
    configure(opts.folder, opts.port, not opts.no_password)
    server = Server(("0.0.0.0", PORT), Handler)
    host = socket.gethostname().removesuffix(".local")
    print("\nAlbum is running. On a phone, tablet or TV (same Wi-Fi), open:\n")
    print(f"    http://{local_ip()}:{PORT}")
    print(f"    http://{host}.local:{PORT}\n")
    print(f"Password: see the file {PASSWORD_FILE}" if PASSWORD else "NO PASSWORD: anyone on the network can see the photos.")
    print("To stop: Ctrl+C\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
