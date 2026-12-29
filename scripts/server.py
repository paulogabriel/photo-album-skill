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
import warnings
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from PIL import Image, ImageOps

SKILL = Path(__file__).resolve().parent.parent
ASSETS = SKILL / "assets"
# set from the command line (see configure); data lives outside the skill and the photo folder
ROOT = DATA = CACHE = PASSWORD_FILE = None
PORT = 8080

# o conteúdo decide o formato, não a extensão: limita o que os leitores podem abrir
# PSD e TIFF ficam de fora de propósito: quem os converte é o sips, do macOS
IMAGE_FORMATS = ["JPEG", "PNG", "WEBP", "GIF", "BMP", "MPO"]
SAFE_INPUT = ["-protocol_whitelist", "file", "-format_whitelist",
              "mov,mp4,m4a,3gp,3g2,mj2,avi,matroska,webm,mpeg,mpegts,mpegvideo,m4v"]
# refuse images above 150 megapixels, which would take gigabytes of memory to decode
Image.MAX_IMAGE_PIXELS = 75_000_000
warnings.filterwarnings("ignore", category=Image.DecompressionBombWarning)
PHOTOS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
RAW = {".cr2", ".psd", ".psb", ".heic", ".tif", ".tiff"}  # converted to JPEG
VIDEOS = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mpg", ".mpeg", ".3gp"}
DOCS = {".pdf"}
SIZES = {"thumb": 360, "view": 2048}

WORKERS = threading.Semaphore(max(2, (os.cpu_count() or 4) // 2))


PASSWORD = TOKEN = ""


def secret_file(path, make):
    """Lê um segredo, criando-o já protegido (só o dono lê). Arquivo vazio é recriado."""
    if not path.exists() or not path.read_bytes().strip():
        path.unlink(missing_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(make() + "\n")
    return path.read_text().strip()


def data_home():
    return Path(os.environ.get("ALBUM_DATA", "~/.photo-album")).expanduser().resolve()


def refusal(folder):
    """Why this folder cannot be shared, or None."""
    path = Path(folder).expanduser().resolve()
    if not path.is_dir():
        return f"Folder not found: {path}"
    user = Path.home().resolve()
    if path == user or path in user.parents:
        return "Choose a folder that only has photos, not your home folder or a whole disk."
    return None


def ask_folder():
    """The macOS folder picker. None if the person cancels."""
    script = 'POSIX path of (choose folder with prompt "Which folder has your photos?")'
    picked = subprocess.run(["osascript", "-e", "activate", "-e", script], capture_output=True, text=True)
    return picked.stdout.rstrip("\n") if picked.returncode == 0 else None


def remembered_folder(choose=False):
    """The folder picked before; asks when there is none, it is gone, or a change was requested."""
    saved = data_home() / "folder.txt"
    folder = saved.read_text().rstrip("\n") if saved.is_file() and not choose else ""
    problem = refusal(folder) if folder else None
    while not folder or problem:
        if problem:
            print(problem, flush=True)
        folder = ask_folder()
        if folder is None:
            raise SystemExit("No folder chosen. Open the album again to choose one.")
        problem = refusal(folder)
    saved.parent.mkdir(parents=True, exist_ok=True)
    saved.parent.chmod(0o700)
    saved.write_text(folder + "\n")
    return folder


def configure(folder, port, password=True):
    """Prepara a pasta de fotos, o diretório de dados e a senha."""
    global ROOT, DATA, CACHE, PASSWORD_FILE, PASSWORD, TOKEN, PORT, VIDEO_CACHE
    if refusal(folder):
        raise SystemExit(refusal(folder))
    ROOT = Path(folder).expanduser().resolve()
    PORT = port
    home = data_home()
    DATA = home / hashlib.sha1(str(ROOT).encode()).hexdigest()[:12]
    CACHE = DATA / "cache"
    VIDEO_CACHE = CACHE / "videos"
    CACHE.mkdir(parents=True, exist_ok=True)
    home.chmod(0o700)
    DATA.chmod(0o700)
    PASSWORD_FILE = DATA / "password.txt"
    PASSWORD = secret_file(PASSWORD_FILE, lambda: f"{secrets.randbelow(10**8):08d}") if password else ""
    # o cookie usa uma chave aleatória: não dá para calculá-lo a partir da senha
    key = secret_file(DATA / "session.key", lambda: secrets.token_hex(32))
    TOKEN = hmac.new(bytes.fromhex(key), PASSWORD.encode(), hashlib.sha256).hexdigest()


class Guard:
    """Limita as tentativas de senha, sem segurar conexões abertas."""
    WINDOW, PER_DEVICE, TOTAL = 15 * 60, 5, 30

    def __init__(self):
        self.failures = []  # (instante, endereço)
        self.lock = threading.Lock()

    def attempt(self, address, correct):
        """Devolve "ok", "wrong" ou "blocked". Bloqueado, nem a senha certa entra."""
        with self.lock:
            now = time.monotonic()
            self.failures = [f for f in self.failures if now - f[0] < self.WINDOW]
            mine = sum(1 for f in self.failures if f[1] == address)
            if mine >= self.PER_DEVICE or len(self.failures) >= self.TOTAL:
                return "blocked"
            if correct:
                self.failures = [f for f in self.failures if f[1] != address]
                return "ok"
            self.failures.append((now, address))
            print(f"Wrong password from {address}", flush=True)
            return "wrong"


GUARD = Guard()


def inside(path, folder):
    return folder.exists() and any(p.samefile(folder) for p in (path, *path.parents))


def hidden(path):
    """True for what is never served: outside the folder, hidden files, the skill and its data."""
    try:
        real = path.resolve(strict=True)  # broken or looping links are skipped
    except (OSError, RuntimeError):
        return True
    if real != ROOT and ROOT not in real.parents:
        return True
    if any(x.startswith(".") for x in real.relative_to(ROOT).parts):
        return True
    # samefile, not text: macOS treats "Folder" and "FOLDER" as the same place
    return any(inside(real, private) for private in (SKILL, DATA.parent))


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
            with Image.open(path, formats=IMAGE_FORMATS) as im:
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
            with Image.open(path, formats=IMAGE_FORMATS) as im:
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
                subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", seek, *SAFE_INPUT, "-i", str(src),
                                "-frames:v", "1", "-y", str(source)],
                               timeout=60, capture_output=True)
                if source.exists():
                    break
        elif src.suffix.lower() in RAW:
            source = Path(tmp) / "raw.jpg"
            subprocess.run(["sips", "-s", "format", "jpeg", "-Z", str(SIZES["view"]),
                            str(src), "--out", str(source)],
                           timeout=120, capture_output=True, check=True)
        with Image.open(source, formats=IMAGE_FORMATS) as im:
            im.draft("RGB", (size, size))
            im = ImageOps.exif_transpose(im)
            im.thumbnail((size, size))
            result = Path(tmp) / "out.jpg"
            im.convert("RGB").save(result, "JPEG", quality=82)
            os.replace(result, out)
    return out


class Server(ThreadingHTTPServer):
    daemon_threads = True
    MAX, MAX_PER_DEVICE = 100, 24

    def __init__(self, *args):
        self.seen, self.open, self.lock = set(), {}, threading.Lock()
        super().__init__(*args)

    def verify_request(self, request, client_address):
        address = client_address[0]
        # recusa quem vem de fora da rede local (por exemplo, por uma porta aberta no roteador)
        ip = ipaddress.ip_address(address)
        if not (ip.is_private or ip.is_loopback or ip.is_link_local):
            return False
        with self.lock:
            if sum(self.open.values()) >= self.MAX or self.open.get(address, 0) >= self.MAX_PER_DEVICE:
                return False
        if address not in self.seen:
            self.seen.add(address)
            print(f"Device connected: {address}", flush=True)
        return True

    def process_request_thread(self, request, client_address):
        address = client_address[0]
        with self.lock:
            self.open[address] = self.open.get(address, 0) + 1
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self.lock:
                self.open[address] -= 1
                if not self.open[address]:
                    del self.open[address]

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
    out = subprocess.run(["ffprobe", "-v", "error", *SAFE_INPUT, "-show_entries",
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
        "-vf", "scale='min(iw,if(gt(iw,ih),1920,1080))':'min(ih,if(gt(iw,ih),1080,1920))':force_original_aspect_ratio=decrease"
               ":force_divisible_by=2,fps='min(30,source_fps)',format=yuv420p",
        "-c:v", "h264_videotoolbox", "-allow_sw", "1", "-profile:v", "high",
        "-level:v", "4.1", "-b:v", "8M"]
    acodec = ["-c:a", "copy"] if audio.get("codec_name") == "aac" else [
        "-c:a", "aac", "-ac", "2", "-ar", "48000", "-b:a", "128k"]
    try:
        with TRANSCODERS:
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *SAFE_INPUT, "-i", str(src),
                            "-map", "0:v:0", "-map", "0:a:0?", *vcodec, *acodec,
                            "-movflags", "+faststart", str(part)],
                           check=True, timeout=3600, capture_output=True)
        os.replace(part, out)
        with JOBS_LOCK:
            JOBS.pop(out, None)
        prune_videos(out)
    except Exception as err:
        print(f"Could not convert {src.name!r}: {getattr(err, 'stderr', None) or str(err)!r}", flush=True)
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
    timeout = 30
    server_version, sys_version = "PhotoAlbum", ""

    def log_message(self, *args):
        pass

    def deadline(self, seconds=30):
        """Closes the connection if the request does not arrive in time, however slowly it trickles."""
        def cut(connection=self.connection):
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        timer = threading.Timer(seconds, cut)
        timer.daemon = True
        timer.start()
        return timer

    def handle_one_request(self):
        self.timer = self.deadline()
        try:
            super().handle_one_request()
        finally:
            self.timer.cancel()

    def parse_request(self):
        parsed = super().parse_request()
        self.timer.cancel()  # headers are in; long downloads are not limited
        return parsed

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        # nada de fora é carregado e nenhum outro site pode embutir o álbum
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        super().end_headers()

    def local_host(self):
        try:
            host = urlsplit("//" + self.headers.get("Host", "")).hostname or ""
        except ValueError:
            return False
        try:
            ipaddress.ip_address(host)
            return True
        except ValueError:
            return host == "localhost" or host.endswith(".local") or host == socket.gethostname().lower()

    def authorized(self):
        if not PASSWORD:
            return True
        # read by hand: a malformed cookie from another app on this host must not sign people out
        pairs = (part.partition("=") for part in self.headers.get("Cookie", "").split(";"))
        return any(name.strip() == "album" and hmac.compare_digest(value.strip().encode(), TOKEN.encode())
                   for name, _, value in pairs)

    def send_bytes(self, body, ctype, status=200, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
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
                    print(f"No preview for {path.name!r}: {str(err)!r}")
                    return self.send_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
                return self.send_file(jpeg, "image/jpeg")
            if url.path in ("/api/play", "/video") and path.suffix.lower() in VIDEOS:
                try:
                    state, playable = prepare_video(path)
                except Exception as err:
                    print(f"Could not read {path.name!r}: {str(err)!r}", flush=True)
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
        self.close_connection = True
        length = self.headers.get("Content-Length", "")
        if self.path != "/login" or not (length.isascii() and length.isdigit() and 0 < int(length) < 1000):
            return self.send_error(HTTPStatus.BAD_REQUEST)
        origin = self.headers.get("Origin")
        if not self.local_host() or (origin and origin.lower() != f"http://{self.headers.get('Host', '')}".lower()):
            return self.send_error(HTTPStatus.FORBIDDEN)  # another website must not use up the attempts
        timer = self.deadline()
        try:
            body = self.rfile.read(int(length))
        finally:
            timer.cancel()
        given = parse_qs(body.decode(errors="ignore")).get("password", [""])[0]
        result = GUARD.attempt(self.client_address[0],
                               hmac.compare_digest(given.strip().encode(), PASSWORD.encode()))
        if result == "blocked":
            return self.send_bytes(b"Too many attempts. Wait 15 minutes.", "text/plain", 429,
                                   [("Retry-After", str(Guard.WINDOW))])
        headers = [("Location", "/")]
        if result == "ok":
            headers.append(("Set-Cookie",
                            f"album={TOKEN}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax"))
        self.send_bytes(b"", "text/plain", 303, headers)


def local_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def main():
    args = argparse.ArgumentParser(description="Photo album for your local network (read-only).")
    args.add_argument("folder", nargs="?", help="folder with your photos; asked for and remembered if omitted")
    args.add_argument("--choose", action="store_true", help="pick another folder")
    args.add_argument("--port", type=int, default=8080)
    args.add_argument("--no-password", action="store_true", help="anyone on the network will be able to see the photos")
    opts = args.parse_args()
    chosen_before = opts.folder is None or opts.choose
    folder = remembered_folder(opts.choose) if chosen_before else opts.folder
    configure(folder, opts.port, not opts.no_password)
    server = Server(("0.0.0.0", PORT), Handler)
    host = socket.gethostname().removesuffix(".local")
    print("\nAlbum is running. On a phone, tablet or TV (same Wi-Fi), open:\n")
    print(f"    http://{local_ip()}:{PORT}")
    print(f"    http://{host}.local:{PORT}\n")
    print(f"Photos: {ROOT}")
    if chosen_before:
        print("To use another folder, close this window and run:  sh ~/Desktop/'Photo Album.command' --choose")
    print(f"Password: see the file {PASSWORD_FILE}" if PASSWORD else "NO PASSWORD: anyone on the network can see the photos.")
    print("To stop: Ctrl+C\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
