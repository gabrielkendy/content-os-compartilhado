"""SQLite persistence for Content OS."""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

VALID_STATUSES = {
    "inbox", "approved", "processing", "ready_review", "ready_record",
    "published", "rejected", "error",
}
USER_EDITABLE_FIELDS = {"status", "decision_notes", "priority_score"}
USER_STATUS_TRANSITIONS = {
    "inbox": {"approved", "rejected"},
    "approved": {"inbox", "rejected"},
    "processing": set(),
    "ready_review": {"ready_record", "approved", "rejected"},
    "ready_record": {"ready_review", "published"},
    "published": {"ready_record"},
    "rejected": {"inbox"},
    "error": {"approved", "inbox", "rejected"},
}
YOUTUBE_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


class EditConflict(RuntimeError):
    """The client attempted to overwrite a newer item version."""

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    external_id TEXT NOT NULL,
    url TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    last_checked_at TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(kind, external_id)
);
CREATE TABLE IF NOT EXISTS content_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER REFERENCES sources(id) ON DELETE SET NULL,
    platform TEXT NOT NULL DEFAULT 'youtube',
    external_id TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    channel TEXT,
    published_at TEXT,
    duration_seconds INTEGER,
    views INTEGER,
    views_per_day INTEGER,
    thumbnail_url TEXT,
    status TEXT NOT NULL DEFAULT 'inbox',
    priority_score INTEGER NOT NULL DEFAULT 0,
    decision_notes TEXT NOT NULL DEFAULT '',
    source_kind TEXT NOT NULL DEFAULT 'monitored',
    project_path TEXT,
    worker_status TEXT NOT NULL DEFAULT 'idle',
    worker_log_path TEXT,
    worker_id TEXT,
    claimed_at TEXT,
    lease_expires_at TEXT,
    discovered_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(platform, external_id)
);
CREATE INDEX IF NOT EXISTS idx_items_status ON content_items(status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_published ON content_items(published_at DESC);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER REFERENCES content_items(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_item ON events(item_id, created_at DESC);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_youtube_video_id(value: Any) -> str:
    candidate = value if isinstance(value, str) else ""
    if not YOUTUBE_VIDEO_ID.fullmatch(candidate):
        raise ValueError("ID do YouTube inválido")
    return candidate


@contextmanager
def connect(db_path: Path | str) -> Iterator[sqlite3.Connection]:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=30000")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def init_db(db_path: Path | str) -> None:
    with connect(db_path) as con:
        con.executescript(SCHEMA)
        columns = {row["name"] for row in con.execute("PRAGMA table_info(content_items)")}
        for name in ("worker_id", "claimed_at", "lease_expires_at"):
            if name not in columns:
                con.execute(f"ALTER TABLE content_items ADD COLUMN {name} TEXT")
        con.execute("PRAGMA user_version=2")
        defaults = {
            "collector_interval_seconds": "900",
            "worker_enabled": "1",
            "first_run_complete": "0",
        }
        for key, value in defaults.items():
            con.execute(
                "INSERT OR IGNORE INTO settings(key,value,updated_at) VALUES(?,?,?)",
                (key, value, now_iso()),
            )
        # Recover only legacy claims or leases that have actually expired.
        con.execute(
            """UPDATE content_items
               SET status='approved',worker_status='recovered',worker_id=NULL,
                   claimed_at=NULL,lease_expires_at=NULL,updated_at=?
               WHERE status='processing' AND (lease_expires_at IS NULL OR lease_expires_at < ?)""",
            (now_iso(), now_iso()),
        )


def add_event(con: sqlite3.Connection, item_id: int | None, event_type: str, payload: dict | None = None) -> None:
    con.execute(
        "INSERT INTO events(item_id,event_type,payload_json,created_at) VALUES(?,?,?,?)",
        (item_id, event_type, json.dumps(payload or {}, ensure_ascii=False), now_iso()),
    )


def upsert_source(db_path: Path | str, source: dict[str, Any]) -> int:
    with connect(db_path) as con:
        con.execute(
            """INSERT INTO sources(kind,label,external_id,url,enabled,created_at)
               VALUES(?,?,?,?,?,?)
               ON CONFLICT(kind,external_id) DO UPDATE SET
                 label=excluded.label,url=excluded.url,enabled=excluded.enabled""",
            (
                source["kind"], source["label"], source["external_id"], source["url"],
                int(source.get("enabled", True)), now_iso(),
            ),
        )
        row = con.execute(
            "SELECT id FROM sources WHERE kind=? AND external_id=?",
            (source["kind"], source["external_id"]),
        ).fetchone()
        return int(row["id"])


def list_sources(db_path: Path | str) -> list[dict[str, Any]]:
    with connect(db_path) as con:
        return [dict(r) for r in con.execute("SELECT * FROM sources ORDER BY label COLLATE NOCASE")]


def set_source_result(db_path: Path | str, source_id: int, error: str | None) -> None:
    with connect(db_path) as con:
        con.execute(
            "UPDATE sources SET last_checked_at=?, last_error=? WHERE id=?",
            (now_iso(), error, source_id),
        )


def upsert_item(db_path: Path | str, item: dict[str, Any], preserve_status: bool = True) -> tuple[int, bool]:
    """Insert or refresh an item. Returns (id, created)."""
    item = dict(item)
    platform = item.get("platform", "youtube")
    if platform == "youtube":
        external_id = validate_youtube_video_id(item.get("external_id"))
        item["url"] = f"https://www.youtube.com/watch?v={external_id}"
    status = item.get("status", "inbox")
    if status not in VALID_STATUSES:
        raise ValueError("Status inválido")
    now = now_iso()
    with connect(db_path) as con:
        cur = con.execute(
            """INSERT INTO content_items(
                 source_id,platform,external_id,url,title,channel,published_at,duration_seconds,
                 views,views_per_day,thumbnail_url,status,priority_score,decision_notes,
                 source_kind,project_path,worker_status,discovered_at,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(platform,external_id) DO NOTHING""",
            (
                item.get("source_id"), platform, item["external_id"],
                item["url"], item["title"], item.get("channel"), item.get("published_at"),
                item.get("duration_seconds"), item.get("views"), item.get("views_per_day"),
                item.get("thumbnail_url"), status,
                int(item.get("priority_score", 0)), item.get("decision_notes", ""),
                item.get("source_kind", "monitored"), item.get("project_path"),
                item.get("worker_status", "idle"), item.get("discovered_at", now), now, now,
            ),
        )
        if cur.rowcount == 1:
            item_id = int(cur.lastrowid)
            add_event(con, item_id, "discovered", {"source_kind": item.get("source_kind", "monitored")})
            return item_id, True

        existing = con.execute(
            "SELECT id,status FROM content_items WHERE platform=? AND external_id=?",
            (platform, item["external_id"]),
        ).fetchone()
        if not existing:
            raise RuntimeError("Conflito de upsert sem item persistido")
        next_status = existing["status"] if preserve_status or existing["status"] == "processing" else status
        con.execute(
            """UPDATE content_items SET
                source_id=COALESCE(?,source_id),url=?,title=?,channel=?,published_at=?,
                duration_seconds=COALESCE(?,duration_seconds),views=COALESCE(?,views),
                views_per_day=COALESCE(?,views_per_day),thumbnail_url=COALESCE(?,thumbnail_url),
                priority_score=MAX(priority_score,?),source_kind=?,updated_at=?,status=?
                WHERE id=?""",
            (
                item.get("source_id"), item["url"], item["title"], item.get("channel"),
                item.get("published_at"), item.get("duration_seconds"), item.get("views"),
                item.get("views_per_day"), item.get("thumbnail_url"),
                int(item.get("priority_score", 0)), item.get("source_kind", "monitored"),
                now, next_status, int(existing["id"]),
            ),
        )
        return int(existing["id"]), False


def queue_for_processing(db_path: Path | str, item_id: int) -> bool:
    """Queue an editorial item without ever stealing an active worker claim."""
    queueable = {"inbox", "rejected", "error", "approved"}
    now = now_iso()
    with connect(db_path) as con:
        row = con.execute("SELECT status FROM content_items WHERE id=?", (item_id,)).fetchone()
        if not row or row["status"] not in queueable:
            return False
        cur = con.execute(
            """UPDATE content_items SET status='approved',worker_status='queued',
                 worker_id=NULL,claimed_at=NULL,lease_expires_at=NULL,updated_at=?
                 WHERE id=? AND status=? AND status<>'processing'""",
            (now, item_id, row["status"]),
        )
        if cur.rowcount == 1:
            add_event(con, item_id, "queued", {"from": row["status"]})
            return True
        return False


def get_item(db_path: Path | str, item_id: int) -> dict[str, Any] | None:
    with connect(db_path) as con:
        row = con.execute("SELECT * FROM content_items WHERE id=?", (item_id,)).fetchone()
        return dict(row) if row else None


def get_item_by_external(db_path: Path | str, platform: str, external_id: str) -> dict[str, Any] | None:
    with connect(db_path) as con:
        row = con.execute(
            "SELECT * FROM content_items WHERE platform=? AND external_id=?",
            (platform, external_id),
        ).fetchone()
        return dict(row) if row else None


def list_items(db_path: Path | str, status: str | None = None, query: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
    clauses, args = [], []
    if status:
        clauses.append("status=?"); args.append(status)
    if query:
        clauses.append("(title LIKE ? OR channel LIKE ?)"); args += [f"%{query}%", f"%{query}%"]
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    sql = (
        "SELECT * FROM content_items" + where +
        " ORDER BY CASE status WHEN 'processing' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, "
        "priority_score DESC, COALESCE(published_at,discovered_at) DESC LIMIT ?"
    )
    args.append(limit)
    with connect(db_path) as con:
        return [dict(r) for r in con.execute(sql, args)]


def update_item(db_path: Path | str, item_id: int, changes: dict[str, Any]) -> dict[str, Any]:
    allowed = {"status", "decision_notes", "priority_score", "project_path", "worker_status", "worker_log_path"}
    clean = {k: v for k, v in changes.items() if k in allowed}
    if "status" in clean and clean["status"] not in VALID_STATUSES:
        raise ValueError("Status inválido")
    if "priority_score" in clean:
        score = clean["priority_score"]
        if type(score) is not int or not 0 <= score <= 100:
            raise ValueError("Score deve ser um inteiro entre 0 e 100")
    if "decision_notes" in clean:
        notes = clean["decision_notes"]
        if not isinstance(notes, str) or len(notes) > 20_000:
            raise ValueError("Notas editoriais inválidas")
    if not clean:
        item = get_item(db_path, item_id)
        if not item:
            raise KeyError(item_id)
        return item
    clean["updated_at"] = now_iso()
    with connect(db_path) as con:
        current = con.execute("SELECT * FROM content_items WHERE id=?", (item_id,)).fetchone()
        if not current: raise KeyError(item_id)
        sets = ",".join(f"{k}=?" for k in clean)
        con.execute(f"UPDATE content_items SET {sets} WHERE id=?", [*clean.values(), item_id])
        add_event(con, item_id, "updated", {"changes": clean, "previous_status": current["status"]})
    return get_item(db_path, item_id) or {}


def validate_user_changes(current: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """Validate mutations coming from the local HTTP UI, not internal workers."""
    unknown = set(changes) - USER_EDITABLE_FIELDS
    if unknown:
        raise ValueError("Campos internos não podem ser alterados pela interface")
    if "priority_score" in changes:
        score = changes["priority_score"]
        if type(score) is not int or not 0 <= score <= 100:
            raise ValueError("Score deve ser um inteiro entre 0 e 100")
    if "decision_notes" in changes:
        notes = changes["decision_notes"]
        if not isinstance(notes, str) or len(notes) > 20_000:
            raise ValueError("Notas devem ser texto com até 20.000 caracteres")
    target = changes.get("status")
    source = current.get("status")
    if target is not None and target != source:
        allowed = USER_STATUS_TRANSITIONS.get(str(source), set())
        if target not in allowed:
            raise ValueError(f"Transição inválida: {source} → {target}")
    return changes


def update_user_item_cas(
    db_path: Path | str, item_id: int, changes: dict[str, Any], expected_updated_at: str,
) -> dict[str, Any]:
    """Apply a UI edit only if the item is still the version the client read."""
    if not isinstance(expected_updated_at, str) or not expected_updated_at or len(expected_updated_at) > 100:
        raise ValueError("Versão esperada inválida")
    with connect(db_path) as con:
        con.execute("BEGIN IMMEDIATE")
        current_row = con.execute("SELECT * FROM content_items WHERE id=?", (item_id,)).fetchone()
        if not current_row:
            raise KeyError(item_id)
        current = dict(current_row)
        if current["updated_at"] != expected_updated_at:
            raise EditConflict("conflito de edição: o card foi alterado por outro processo")
        clean = dict(validate_user_changes(current, changes))
        if not clean:
            return current
        updated_at = now_iso()
        clean["updated_at"] = updated_at
        sets = ",".join(f"{key}=?" for key in clean)
        cur = con.execute(
            f"UPDATE content_items SET {sets} WHERE id=? AND updated_at=?",
            [*clean.values(), item_id, expected_updated_at],
        )
        if cur.rowcount != 1:
            raise EditConflict("conflito de edição: o card foi alterado por outro processo")
        add_event(con, item_id, "updated", {"changes": clean, "previous_status": current["status"]})
        result = con.execute("SELECT * FROM content_items WHERE id=?", (item_id,)).fetchone()
        return dict(result)


def recover_expired_claims(db_path: Path | str, cutoff: str | None = None) -> int:
    now = cutoff or now_iso()
    with connect(db_path) as con:
        cur = con.execute(
            """UPDATE content_items
               SET status='approved',worker_status='recovered',worker_id=NULL,
                   claimed_at=NULL,lease_expires_at=NULL,updated_at=?
               WHERE status='processing' AND (lease_expires_at IS NULL OR lease_expires_at < ?)""",
            (now_iso(), now),
        )
        return int(cur.rowcount)


def claim_next_approved(
    db_path: Path | str, worker_id: str, lease_seconds: int = 300,
) -> dict[str, Any] | None:
    if not worker_id or len(worker_id) > 200:
        raise ValueError("worker_id inválido")
    now = datetime.now(timezone.utc)
    claimed_at = now.isoformat()
    lease_expires_at = (now + timedelta(seconds=max(30, lease_seconds))).isoformat()
    with connect(db_path) as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            """UPDATE content_items
               SET status='approved',worker_status='recovered',worker_id=NULL,
                   claimed_at=NULL,lease_expires_at=NULL,updated_at=?
               WHERE status='processing' AND (lease_expires_at IS NULL OR lease_expires_at < ?)""",
            (claimed_at, claimed_at),
        )
        row = con.execute(
            "SELECT id FROM content_items WHERE status='approved' ORDER BY priority_score DESC, updated_at LIMIT 1"
        ).fetchone()
        if not row:
            return None
        cur = con.execute(
            """UPDATE content_items
               SET status='processing',worker_status='starting',worker_id=?,claimed_at=?,
                   lease_expires_at=?,updated_at=?
               WHERE id=? AND status='approved'""",
            (worker_id, claimed_at, lease_expires_at, claimed_at, row["id"]),
        )
        if cur.rowcount != 1:
            return None
        add_event(con, int(row["id"]), "worker_claimed", {"worker_id": worker_id})
        return dict(con.execute("SELECT * FROM content_items WHERE id=?", (row["id"],)).fetchone())


def renew_claim(db_path: Path | str, item_id: int, worker_id: str, lease_seconds: int = 300) -> bool:
    now = now_iso()
    expires = (datetime.now(timezone.utc) + timedelta(seconds=max(30, lease_seconds))).isoformat()
    with connect(db_path) as con:
        cur = con.execute(
            """UPDATE content_items SET lease_expires_at=?,updated_at=?
               WHERE id=? AND status='processing' AND worker_id=? AND lease_expires_at>=?""",
            (expires, now, item_id, worker_id, now),
        )
        return cur.rowcount == 1


def update_claim(
    db_path: Path | str, item_id: int, worker_id: str, changes: dict[str, Any],
) -> bool:
    """Update intermediate worker fields only while owner and lease are current."""
    allowed = {"project_path", "worker_log_path", "worker_status"}
    if not changes or set(changes) - allowed:
        raise ValueError("Campos intermediários do worker inválidos")
    clean: dict[str, str | None] = {}
    for key, value in changes.items():
        if value is not None and (not isinstance(value, str) or len(value) > 4_096):
            raise ValueError(f"{key} inválido")
        clean[key] = value
    now = now_iso()
    clean["updated_at"] = now
    sets = ",".join(f"{key}=?" for key in clean)
    with connect(db_path) as con:
        cur = con.execute(
            f"""UPDATE content_items SET {sets}
                 WHERE id=? AND status='processing' AND worker_id=? AND lease_expires_at>=?""",
            [*clean.values(), item_id, worker_id, now],
        )
        return cur.rowcount == 1


def finish_claim(
    db_path: Path | str, item_id: int, worker_id: str, changes: dict[str, Any],
) -> bool:
    allowed = {"status", "decision_notes", "project_path", "worker_status", "worker_log_path"}
    clean = {key: value for key, value in changes.items() if key in allowed}
    if clean.get("status") not in {"ready_review", "error"}:
        raise ValueError("Finalização do worker deve resultar em ready_review ou error")
    clean.update({
        "worker_id": None, "claimed_at": None, "lease_expires_at": None,
        "updated_at": now_iso(),
    })
    with connect(db_path) as con:
        sets = ",".join(f"{key}=?" for key in clean)
        now = now_iso()
        cur = con.execute(
            f"""UPDATE content_items SET {sets}
                 WHERE id=? AND status='processing' AND worker_id=? AND lease_expires_at>=?""",
            [*clean.values(), item_id, worker_id, now],
        )
        if cur.rowcount == 1:
            add_event(con, item_id, "worker_finished", {"status": clean["status"]})
            return True
        return False


def stats(db_path: Path | str) -> dict[str, Any]:
    with connect(db_path) as con:
        counts = {r["status"]: r["n"] for r in con.execute("SELECT status,COUNT(*) n FROM content_items GROUP BY status")}
        source_count = con.execute("SELECT COUNT(*) n FROM sources WHERE enabled=1").fetchone()["n"]
        last_check = con.execute("SELECT MAX(last_checked_at) v FROM sources").fetchone()["v"]
        return {"counts": counts, "sources": source_count, "last_check": last_check, "total": sum(counts.values())}


def recent_events(db_path: Path | str, limit: int = 100) -> list[dict[str, Any]]:
    with connect(db_path) as con:
        rows = con.execute(
            """SELECT e.*,i.title FROM events e LEFT JOIN content_items i ON i.id=e.item_id
               ORDER BY e.created_at DESC LIMIT ?""", (limit,),
        )
        return [dict(r) for r in rows]
