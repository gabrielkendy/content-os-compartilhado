#!/usr/bin/env python3
"""Content OS local server and command-line interface."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hmac
import json
import mimetypes
import os
import re
import secrets
import sys
import tempfile
import threading
import time
import urllib.parse
from http.cookies import SimpleCookie
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "content_os.db"
STATIC_DIR = BASE_DIR / "static"
DEFAULT_CHANNELS_FILE = BASE_DIR / "config" / "default-channels.json"
LOGS_DIR = BASE_DIR / "logs"
CONTENT_ROOT = BASE_DIR.parent
MONITOR_ROOT = CONTENT_ROOT / "02-MONITORAMENTO"
METHOD_ROOT = CONTENT_ROOT / "00-METODO"
PROJECTS_ROOT = CONTENT_ROOT / "01-PROJETOS"
CHANNELS_FILE = MONITOR_ROOT / "canais.json"
SNAPSHOT_FILE = MONITOR_ROOT / "ultima-verificacao.json"
SESSION_TOKEN_FILE = DATA_DIR / ".session-token"
MAX_JSON_BYTES = 65_536
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
_SESSION_TOKEN: str | None = None
_SESSION_TOKEN_LOCK = threading.RLock()
_SESSION_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}\Z")


@contextmanager
def _exclusive_file_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOINHERIT", 0)
    fd = os.open(lock_path, flags, 0o600)
    locked = False
    try:
        if os.name == "nt":
            import msvcrt

            if os.fstat(fd).st_size == 0:
                os.write(fd, b"0")
                os.fsync(fd)
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX)
        locked = True
        yield
    finally:
        if locked:
            if os.name == "nt":
                import msvcrt

                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _read_valid_session_token(path: Path) -> str | None:
    try:
        token = path.read_text(encoding="ascii").strip()
    except (FileNotFoundError, OSError, UnicodeError):
        return None
    return token if _SESSION_TOKEN_RE.fullmatch(token) else None

sys.path.insert(0, str(BASE_DIR))
from content_os import __version__, collectors, db, pipeline, seo  # noqa: E402

COLLECT_LOCK = threading.Lock()


def json_bytes(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")


def load_session_token(path: Path) -> str:
    """Atomically publish one complete local-session secret across processes."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _SESSION_TOKEN_LOCK:
        lock_path = path.with_name(f".{path.name}.lock")
        with _exclusive_file_lock(lock_path):
            existing = _read_valid_session_token(path)
            if existing is not None:
                return existing

            candidate = secrets.token_urlsafe(32)
            if not _SESSION_TOKEN_RE.fullmatch(candidate):
                raise RuntimeError("Gerador retornou token de sessão inválido")
            fd, temporary_name = tempfile.mkstemp(
                prefix=f".{path.name}.", suffix=".tmp", dir=path.parent,
            )
            temporary = Path(temporary_name)
            try:
                payload = (candidate + "\n").encode("ascii")
                if os.write(fd, payload) != len(payload):
                    raise OSError("gravação incompleta do token")
                os.fsync(fd)
                os.close(fd)
                fd = -1
                try:
                    os.chmod(temporary, 0o600)
                except OSError:
                    pass
                os.replace(temporary, path)
                try:
                    os.chmod(path, 0o600)
                except OSError:
                    pass
                if os.name != "nt":
                    directory_fd = os.open(path.parent, os.O_RDONLY)
                    try:
                        os.fsync(directory_fd)
                    finally:
                        os.close(directory_fd)
            except OSError as exc:
                raise RuntimeError("Não foi possível publicar a sessão local") from exc
            finally:
                if fd >= 0:
                    os.close(fd)
                temporary.unlink(missing_ok=True)
            published = _read_valid_session_token(path)
            if published != candidate:
                raise RuntimeError("Publicação do token de sessão não pôde ser confirmada")
            return published


def get_session_token() -> str:
    global _SESSION_TOKEN
    if _SESSION_TOKEN:
        return _SESSION_TOKEN
    token = load_session_token(SESSION_TOKEN_FILE)
    _SESSION_TOKEN = token
    return token


def parse_json_object(payload: bytes, content_type: str, declared_length: int) -> dict:
    if declared_length < 0 or declared_length > MAX_JSON_BYTES:
        raise ValueError("Tamanho do payload inválido")
    if content_type.split(";", 1)[0].strip().lower() != "application/json":
        raise ValueError("Content-Type deve ser application/json")
    if len(payload) != declared_length:
        raise ValueError("Payload incompleto")

    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise ValueError("Chave JSON duplicada")
            result[key] = value
        return result

    try:
        value = json.loads(
            payload.decode("utf-8"), object_pairs_hook=pairs,
            parse_constant=lambda _value: (_ for _ in ()).throw(ValueError("Número JSON inválido")),
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("JSON inválido") from exc
    if not isinstance(value, dict):
        raise ValueError("O corpo JSON deve ser um objeto")
    return value


def validate_request_metadata(host: str | None, origin: str | None) -> None:
    raw_host = (host or "").strip().lower()
    parsed_host = urllib.parse.urlsplit(f"//{raw_host}")
    if parsed_host.hostname not in LOCAL_HOSTS:
        raise PermissionError("Host não permitido")
    if origin:
        parsed_origin = urllib.parse.urlsplit(origin)
        if (
            parsed_origin.scheme != "http"
            or parsed_origin.hostname not in LOCAL_HOSTS
            or parsed_origin.netloc.lower() != raw_host
        ):
            raise PermissionError("Origin não permitido")


def session_cookie_matches(cookie_header: str | None, token: str) -> bool:
    cookie = SimpleCookie()
    try:
        cookie.load(cookie_header or "")
        candidate = cookie.get("content_os_session")
        return bool(candidate and hmac.compare_digest(candidate.value, token))
    except Exception:
        return False


def validate_manual_item_body(body: dict) -> tuple[str, bool]:
    if set(body) - {"url", "auto_process"}:
        raise ValueError("Campos desconhecidos no cadastro de vídeo")
    url = body.get("url")
    auto_process = body.get("auto_process", False)
    if not isinstance(url, str) or not 1 <= len(url.strip()) <= 2_048:
        raise ValueError("URL do vídeo inválida")
    if type(auto_process) is not bool:
        raise ValueError("auto_process deve ser booleano")
    return collectors.canonical_youtube_url(url), auto_process


def validate_source_body(body: dict) -> dict:
    if set(body) != {"label", "external_id", "url"}:
        raise ValueError("Fonte deve conter somente label, external_id e url")
    if not all(isinstance(body.get(key), str) for key in ("label", "external_id", "url")):
        raise ValueError("Campos da fonte devem ser texto")
    label = body["label"].strip()
    channel_id = body["external_id"].strip()
    url = body["url"]
    if not 1 <= len(label) <= 200:
        raise ValueError("Nome da fonte deve ter entre 1 e 200 caracteres")
    if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", channel_id):
        raise ValueError("Informe um channel ID válido, começando por UC")
    canonical_url = re.fullmatch(
        rf"https://(?:www\.|m\.)?youtube\.com"
        rf"(?:/@[A-Za-z0-9._-]{{3,100}}|/channel/{re.escape(channel_id)})"
        r"(?:/videos)?/?",
        url,
    )
    if not 1 <= len(url) <= 2_048 or canonical_url is None:
        raise ValueError("Informe uma URL HTTPS válida do canal no YouTube")
    return {"kind": "youtube_channel", "label": label, "external_id": channel_id, "url": url, "enabled": True}


def validate_seo_body(body: dict) -> dict[str, str]:
    if set(body) != {"topic", "title", "description"}:
        raise ValueError("A análise deve conter somente topic, title e description")
    if not all(isinstance(body.get(key), str) for key in ("topic", "title", "description")):
        raise ValueError("Tema, título e descrição devem ser texto")
    topic = body["topic"].strip()
    title = body["title"].strip()
    description = body["description"].strip()
    if not 1 <= len(topic) <= 200:
        raise ValueError("O tema deve ter entre 1 e 200 caracteres")
    if len(title) > 200:
        raise ValueError("O título deve ter no máximo 200 caracteres")
    if len(description) > 10_000:
        raise ValueError("A descrição deve ter no máximo 10.000 caracteres")
    return {"topic": topic, "title": title, "description": description}


def validate_patch_body(body: dict) -> tuple[str, dict]:
    allowed = set(db.USER_EDITABLE_FIELDS) | {"expected_updated_at"}
    if set(body) - allowed:
        raise ValueError("Campos inválidos no PATCH editorial")
    expected = body.get("expected_updated_at")
    if not isinstance(expected, str) or not expected or len(expected) > 100:
        raise ValueError("expected_updated_at é obrigatório")
    return expected, {key: value for key, value in body.items() if key != "expected_updated_at"}


def present_item(item: dict) -> dict:
    """Add calculated, explainable UI fields without changing persisted source data."""
    presented = dict(item)
    presented["editorial_evaluation"] = collectors.evaluate_item(presented)
    return presented


def initialize_database(
    db_path: Path = DB_PATH,
    channels_file: Path = DEFAULT_CHANNELS_FILE,
) -> int:
    """Initialize local storage and seed defaults only for an empty source list."""
    db.init_db(db_path)
    if db.list_sources(db_path) or not channels_file.exists():
        return 0
    return collectors.import_channels(db_path, channels_file)


def migrate() -> dict:
    initialize_database()
    channels = collectors.import_channels(DB_PATH, CHANNELS_FILE) if CHANNELS_FILE.exists() else 0
    snapshot = collectors.import_snapshot(DB_PATH, SNAPSHOT_FILE, inbox_per_channel=3) if SNAPSHOT_FILE.exists() else {}
    pilot = {}
    pilot_path = PROJECTS_ROOT / "Q-i7s2pkmk8-noiz-vs-elevenlabs"
    if pilot_path.exists():
        try:
            pilot = collectors.add_manual_url(DB_PATH, "https://www.youtube.com/watch?v=Q-i7s2pkmk8", False)
            pilot = db.update_item(DB_PATH, pilot["id"], {
                "status": "ready_review", "project_path": str(pilot_path),
                "worker_status": "migrated_existing",
            })
        except Exception as exc:
            pilot = {"error": str(exc)}
    return {"channels": channels, "snapshot": snapshot, "pilot": pilot.get("id") if isinstance(pilot, dict) else None}


def append_log_safely(path: Path, content: str) -> bool:
    try:
        pipeline.safe_append_text(path, content, LOGS_DIR)
        return True
    except (OSError, ValueError):
        return False


def collect_background() -> None:
    if not COLLECT_LOCK.acquire(blocking=False): return
    try:
        result = collectors.collect_sources(DB_PATH, enrich_new=True)
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        append_log_safely(
            LOGS_DIR / "collector.jsonl",
            json.dumps({"at": db.now_iso(), **result}, ensure_ascii=False) + "\n",
        )
    finally:
        COLLECT_LOCK.release()


def collector_loop(stop_event: threading.Event, interval: int) -> None:
    while not stop_event.is_set():
        try:
            collect_background()
        except Exception as exc:
            try:
                LOGS_DIR.mkdir(parents=True, exist_ok=True)
                append_log_safely(
                    LOGS_DIR / "collector-errors.log",
                    f"{db.now_iso()} {type(exc).__name__}: {exc}\n",
                )
            except Exception:
                pass
        if stop_event.wait(interval):
            break


class Handler(BaseHTTPRequestHandler):
    server_version = "ContentOS/0.1"

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, fmt: str, *args) -> None:
        try:
            LOGS_DIR.mkdir(parents=True, exist_ok=True)
            append_log_safely(
                LOGS_DIR / "http.log",
                f"{self.log_date_time_string()} {self.client_address[0]} {fmt % args}\n",
            )
        except Exception:
            pass

    def send_json(self, value, status: int = 200) -> None:
        payload = json_bytes(value)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_security_headers()
        self.end_headers(); self.wfile.write(payload)

    def send_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' https://i.ytimg.com https://yt3.ggpht.com; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )

    def require_local_request(self, session: bool = False) -> None:
        validate_request_metadata(self.headers.get("Host"), self.headers.get("Origin"))
        if session and not session_cookie_matches(self.headers.get("Cookie"), get_session_token()):
            raise PermissionError("Sessão local inválida; recarregue o painel")

    def read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("Content-Length inválido") from exc
        if length < 0 or length > MAX_JSON_BYTES:
            raise ValueError("Tamanho do payload inválido")
        return parse_json_object(
            self.rfile.read(length), self.headers.get("Content-Type", ""), length,
        )

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        try:
            self.require_local_request(session=path.startswith("/api/") and path != "/api/health")
            if path == "/api/health":
                return self.send_json({
                    "ok": True, "version": __version__,
                    "worker_enabled": pipeline.AUTOMATED_AGENT_ENABLED,
                })
            if path == "/api/stats": return self.send_json(db.stats(DB_PATH))
            if path == "/api/items":
                status = query.get("status", [None])[0]
                search = query.get("q", [None])[0]
                return self.send_json([
                    present_item(item) for item in db.list_items(DB_PATH, status=status, query=search)
                ])
            if path == "/api/sources": return self.send_json(db.list_sources(DB_PATH))
            if path == "/api/events": return self.send_json(db.recent_events(DB_PATH))
            match = re.fullmatch(r"/api/items/(\d+)", path)
            if match:
                item = db.get_item(DB_PATH, int(match.group(1)))
                return self.send_json(present_item(item) if item else {"error": "Não encontrado"}, 200 if item else 404)
            return self.serve_static(path)
        except PermissionError as exc:
            self.send_json({"error": str(exc)}, 403)
        except Exception as exc:
            self.send_json({"error": str(exc)}, 500)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            self.require_local_request(session=True)
            body = self.read_json()
            if path == "/api/items":
                url, auto_process = validate_manual_item_body(body)
                item = collectors.add_manual_url(DB_PATH, url, auto_process)
                return self.send_json(item, 201)
            if path == "/api/collect":
                if body:
                    raise ValueError("A coleta não aceita parâmetros")
                threading.Thread(target=collect_background, daemon=True).start()
                return self.send_json({"accepted": True}, 202)
            if path == "/api/seo/analyze":
                request = validate_seo_body(body)
                corpus = [item for item in db.list_items(DB_PATH, limit=500) if item.get("status") != "error"]
                return self.send_json(seo.analyze_youtube_package(corpus=corpus, **request))
            if path == "/api/sources":
                source_id = db.upsert_source(DB_PATH, validate_source_body(body))
                return self.send_json({"id": source_id}, 201)
            match = re.fullmatch(r"/api/items/(\d+)/open", path)
            if match:
                if body:
                    raise ValueError("A abertura de projeto não aceita parâmetros")
                item = db.get_item(DB_PATH, int(match.group(1)))
                if not item or not item.get("project_path"): raise ValueError("Card ainda não possui pasta de projeto")
                project = pipeline.validate_project_directory(item["project_path"], PROJECTS_ROOT)
                if os.name == "nt": os.startfile(project)  # type: ignore[attr-defined]
                return self.send_json({"opened": True})
            self.send_json({"error": "Rota não encontrada"}, 404)
        except PermissionError as exc:
            self.send_json({"error": str(exc)}, 403)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
        except Exception as exc:
            self.send_json({"error": str(exc)}, 500)

    def do_PATCH(self) -> None:
        match = re.fullmatch(r"/api/items/(\d+)", urllib.parse.urlparse(self.path).path)
        if not match: return self.send_json({"error": "Rota não encontrada"}, 404)
        try:
            self.require_local_request(session=True)
            item_id = int(match.group(1))
            expected_updated_at, changes = validate_patch_body(self.read_json())
            item = db.update_user_item_cas(DB_PATH, item_id, changes, expected_updated_at)
            self.send_json(present_item(item))
        except PermissionError as exc:
            self.send_json({"error": str(exc)}, 403)
        except KeyError:
            self.send_json({"error": "Card não encontrado"}, 404)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
        except db.EditConflict as exc:
            self.send_json({"error": str(exc)}, 409)
        except Exception as exc:
            self.send_json({"error": str(exc)}, 500)

    def serve_static(self, path: str) -> None:
        relative = "index.html" if path in {"", "/"} else path.lstrip("/")
        candidate = (STATIC_DIR / relative).resolve()
        if STATIC_DIR.resolve() not in candidate.parents and candidate != STATIC_DIR.resolve():
            return self.send_error(HTTPStatus.FORBIDDEN)
        if not candidate.exists() or not candidate.is_file(): return self.send_error(HTTPStatus.NOT_FOUND)
        payload = candidate.read_bytes()
        content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", content_type + ("; charset=utf-8" if content_type.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(payload)))
        self.send_security_headers()
        if candidate.name == "index.html":
            self.send_header(
                "Set-Cookie",
                f"content_os_session={get_session_token()}; Path=/; HttpOnly; SameSite=Strict",
            )
        self.end_headers(); self.wfile.write(payload)


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, server_address, handler_class, max_threads: int = 32):
        self._slots = threading.BoundedSemaphore(max_threads)
        super().__init__(server_address, handler_class)

    def process_request(self, request, client_address) -> None:
        if not self._slots.acquire(blocking=False):
            request.close()
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


def serve(port: int, no_worker: bool = False) -> None:
    initialize_database()
    get_session_token()
    stop_event = threading.Event()
    interval = 900
    threading.Thread(target=collector_loop, args=(stop_event, interval), daemon=True, name="collector").start()
    if not no_worker and pipeline.AUTOMATED_AGENT_ENABLED:
        threading.Thread(
            target=pipeline.worker_loop,
            args=(stop_event, DB_PATH, PROJECTS_ROOT, METHOD_ROOT, LOGS_DIR),
            daemon=True, name="production-worker",
        ).start()
    server = BoundedThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Content OS em http://127.0.0.1:{port}")
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        stop_event.set(); server.server_close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Content OS")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("migrate")
    sub.add_parser("collect")
    enrich = sub.add_parser("enrich"); enrich.add_argument("--status", default="inbox"); enrich.add_argument("--limit", type=int, default=50)
    add = sub.add_parser("add-url"); add.add_argument("url"); add.add_argument("--process", action="store_true")
    worker = sub.add_parser("worker-once"); worker.add_argument("--dry-run", action="store_true")
    run = sub.add_parser("serve"); run.add_argument("--port", type=int, default=8765); run.add_argument("--no-worker", action="store_true")
    args = parser.parse_args()
    initialize_database()
    if args.command == "init": print(json.dumps({"db": str(DB_PATH)})); return 0
    if args.command == "migrate": print(json.dumps(migrate(), ensure_ascii=False, indent=2)); return 0
    if args.command == "collect": print(json.dumps(collectors.collect_sources(DB_PATH), ensure_ascii=False, indent=2)); return 0
    if args.command == "enrich": print(json.dumps(collectors.enrich_items(DB_PATH, args.status, args.limit), ensure_ascii=False, indent=2)); return 0
    if args.command == "add-url": print(json.dumps(collectors.add_manual_url(DB_PATH, args.url, args.process), ensure_ascii=False, indent=2)); return 0
    if args.command == "worker-once": print(json.dumps(pipeline.run_one(DB_PATH, PROJECTS_ROOT, METHOD_ROOT, LOGS_DIR, args.dry_run), ensure_ascii=False, indent=2)); return 0
    if args.command == "serve": serve(args.port, args.no_worker); return 0
    return 1


if __name__ == "__main__": raise SystemExit(main())
