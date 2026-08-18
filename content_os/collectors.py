"""Source collectors and migration helpers for Content OS."""
from __future__ import annotations

import json
import re
import subprocess
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import db, processes

ATOM = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
YOUTUBE_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
RELEVANT = {
    "ai", "ia", "claude", "chatgpt", "gemini", "agent", "agents", "automation",
    "automação", "workflow", "productivity", "produtividade", "tutorial", "tool",
    "tools", "prompt", "coding", "code", "design", "video", "youtube", "n8n",
    "notebooklm", "copilot", "openai", "anthropic", "obsidian", "voice",
}
ANGLE_SIGNALS = {
    "best", "beginners", "como", "complete", "completo", "erros", "free",
    "gratis", "guia", "how", "melhor", "new", "novo", "review", "teste",
    "tutorial", "versus", "vs",
}


def youtube_id(url: str) -> str | None:
    try:
        parsed = urllib.parse.urlsplit(url.strip())
        port = parsed.port
    except (TypeError, ValueError):
        return None
    if parsed.scheme != "https" or parsed.username is not None or parsed.password is not None or port is not None:
        return None
    host = (parsed.hostname or "").lower()
    candidate = None
    if host in {"youtu.be", "www.youtu.be"}:
        match = re.fullmatch(r"/([A-Za-z0-9_-]{11})/?", parsed.path)
        candidate = match.group(1) if match else None
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if parsed.path == "/watch":
            candidate = urllib.parse.parse_qs(parsed.query).get("v", [None])[0]
        else:
            match = re.fullmatch(r"/(?:shorts|live|embed)/([A-Za-z0-9_-]{11})/?", parsed.path)
            candidate = match.group(1) if match else None
    return candidate if candidate and YOUTUBE_VIDEO_ID.fullmatch(candidate) else None


def canonical_youtube_url(url: str) -> str:
    video_id = youtube_id(url)
    if not video_id:
        raise ValueError("Informe uma URL HTTPS válida de vídeo do YouTube")
    return f"https://www.youtube.com/watch?v={video_id}"


def fetch_youtube_feed(channel_id: str) -> list[dict[str, Any]]:
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    req = urllib.request.Request(url, headers={"User-Agent": "ContentOS/1.0 YouTube Collector"})
    with urllib.request.urlopen(req, timeout=25) as response:
        payload = response.read(2_000_001)
    if len(payload) > 2_000_000:
        raise ValueError("Feed do YouTube excedeu 2 MB")
    # Endpoint fixo HTTPS e payload limitado; ElementTree não resolve entidades externas.
    root = ET.fromstring(payload)
    items = []
    for entry in root.findall("a:entry", ATOM):
        vid = entry.findtext("yt:videoId", default="", namespaces=ATOM)
        if not YOUTUBE_VIDEO_ID.fullmatch(vid):
            continue
        items.append({
            "platform": "youtube",
            "external_id": vid,
            "url": f"https://www.youtube.com/watch?v={vid}",
            "title": entry.findtext("a:title", default="Sem título", namespaces=ATOM),
            "published_at": entry.findtext("a:published", default="", namespaces=ATOM),
            "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "source_kind": "monitored",
        })
    return items


def yt_dlp_metadata(url: str) -> dict[str, Any]:
    url = canonical_youtube_url(url)
    proc = processes.spawn(
        ["yt-dlp", "--skip-download", "--no-warnings", "--dump-single-json", url],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        encoding="utf-8", errors="replace",
    )
    try:
        stdout, stderr = proc.communicate(timeout=90)
    except subprocess.TimeoutExpired as exc:
        processes.terminate_tree(proc)
        raise RuntimeError("yt-dlp excedeu o timeout e sua árvore foi encerrada") from exc
    finally:
        if proc.poll() is not None:
            processes.close_job(proc)
    if proc.returncode != 0:
        raise RuntimeError(stderr.strip() or "yt-dlp não conseguiu ler a URL")
    data = json.loads(stdout)
    vid = data.get("id") or youtube_id(url)
    try:
        vid = db.validate_youtube_video_id(vid)
    except ValueError as exc:
        raise ValueError("Não foi possível identificar um ID válido do vídeo") from exc
    upload = data.get("upload_date")
    published = None
    if upload and len(upload) == 8:
        published = f"{upload[:4]}-{upload[4:6]}-{upload[6:8]}T00:00:00+00:00"
    views = data.get("view_count")
    age_days = 1.0
    if published:
        age_days = max((datetime.now(timezone.utc) - datetime.fromisoformat(published)).total_seconds() / 86400, 0.25)
    return {
        "platform": "youtube", "external_id": vid,
        "url": f"https://www.youtube.com/watch?v={vid}",
        "title": data.get("title") or "Sem título", "channel": data.get("uploader"),
        "published_at": published, "duration_seconds": data.get("duration"), "views": views,
        "views_per_day": round((views or 0) / age_days),
        "thumbnail_url": data.get("thumbnail") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
    }


def evaluate_item(item: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Explainable editorial potential score; it is guidance, not a views forecast."""
    title = re.sub(r"[^\wÀ-ÿ]+", " ", item.get("title", "").lower())
    tokens = set(title.split())
    relevance = min(len(tokens & RELEVANT) * 10, 40)

    try:
        velocity = max(0, int(item.get("views_per_day") or 0))
    except (TypeError, ValueError):
        velocity = 0
    if velocity >= 50_000: traction = 30
    elif velocity >= 15_000: traction = 26
    elif velocity >= 5_000: traction = 21
    elif velocity >= 1_500: traction = 15
    elif velocity >= 500: traction = 8
    elif velocity > 0: traction = 3
    else: traction = 0

    freshness = 0
    published = item.get("published_at")
    if published:
        try:
            published_at = datetime.fromisoformat(str(published).replace("Z", "+00:00"))
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)
            reference = now or datetime.now(timezone.utc)
            age_days = max(0.0, (reference - published_at.astimezone(timezone.utc)).total_seconds() / 86_400)
            if age_days <= 3: freshness = 20
            elif age_days <= 7: freshness = 16
            elif age_days <= 14: freshness = 11
            elif age_days <= 30: freshness = 6
            elif age_days <= 90: freshness = 2
        except (TypeError, ValueError, OverflowError):
            freshness = 0

    title_length = len(str(item.get("title") or "").strip())
    clarity = (4 if 25 <= title_length <= 90 else 0) + (6 if tokens & ANGLE_SIGNALS else 0)
    components = {
        "relevance": relevance,
        "traction": traction,
        "freshness": freshness,
        "clarity": clarity,
    }
    total = min(100, sum(components.values()))
    if total >= 75:
        grade, label = "A", "Muito forte"
    elif total >= 55:
        grade, label = "B", "Boa oportunidade"
    elif total >= 35:
        grade, label = "C", "Acompanhar"
    else:
        grade, label = "D", "Baixa aderência"
    return {"total": total, "grade": grade, "label": label, "components": components}


def score_item(item: dict[str, Any]) -> int:
    return int(evaluate_item(item)["total"])


def collect_sources(db_path: Path | str, enrich_new: bool = True) -> dict[str, Any]:
    created, refreshed, errors = [], 0, []
    for source in db.list_sources(db_path):
        if not source["enabled"] or source["kind"] != "youtube_channel": continue
        try:
            for item in fetch_youtube_feed(source["external_id"]):
                item["source_id"] = source["id"]
                item["channel"] = source["label"]
                existing = db.get_item_by_external(db_path, "youtube", item["external_id"])
                if not existing and enrich_new:
                    try: item.update(yt_dlp_metadata(item["url"]))
                    except Exception: pass
                item["priority_score"] = score_item(item)
                item_id, was_created = db.upsert_item(db_path, item)
                if was_created: created.append(item_id)
                else: refreshed += 1
            db.set_source_result(db_path, source["id"], None)
        except Exception as exc:
            message = str(exc)
            db.set_source_result(db_path, source["id"], message)
            errors.append({"source": source["label"], "error": message})
    return {"created": created, "refreshed": refreshed, "errors": errors}


def enrich_items(db_path: Path | str, status: str = "inbox", limit: int = 50) -> dict[str, Any]:
    """Fetch full metadata for imported cards that only came from RSS/snapshots."""
    enriched, errors = [], []
    candidates = [
        item for item in db.list_items(db_path, status=status, limit=limit)
        if item.get("views") is None or item.get("duration_seconds") is None
    ]
    for item in candidates:
        try:
            metadata = yt_dlp_metadata(item["url"])
            metadata.update({
                "source_id": item.get("source_id"),
                "source_kind": item.get("source_kind", "baseline"),
                "priority_score": score_item(metadata),
            })
            item_id, _ = db.upsert_item(db_path, metadata, preserve_status=True)
            enriched.append(item_id)
        except Exception as exc:
            errors.append({"item_id": item["id"], "url": item["url"], "error": str(exc)})
    return {"requested": len(candidates), "enriched": enriched, "errors": errors}


def add_manual_url(db_path: Path | str, url: str, auto_process: bool = False) -> dict[str, Any]:
    url = canonical_youtube_url(url)
    item = yt_dlp_metadata(url)
    item.update({
        "source_kind": "manual",
        "status": "approved" if auto_process else "inbox",
        "priority_score": max(score_item(item), 60 if auto_process else 0),
    })
    item_id, _ = db.upsert_item(db_path, item, preserve_status=True)
    if auto_process:
        db.queue_for_processing(db_path, item_id)
    return db.get_item(db_path, item_id) or {}


def import_channels(db_path: Path | str, channels_file: Path | str) -> int:
    data = json.loads(Path(channels_file).read_text(encoding="utf-8-sig"))
    for channel in data.get("channels", []):
        db.upsert_source(db_path, {
            "kind": "youtube_channel", "label": channel["label"],
            "external_id": channel["channel_id"], "url": channel["url"], "enabled": True,
        })
    return len(data.get("channels", []))


def import_snapshot(db_path: Path | str, snapshot_file: Path | str, inbox_per_channel: int = 3) -> dict[str, int]:
    data = json.loads(Path(snapshot_file).read_text(encoding="utf-8-sig"))
    sources = {s["label"]: s for s in db.list_sources(db_path)}
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in data.get("items", []): grouped.setdefault(item.get("channel", ""), []).append(item)
    created = inbox = archived = 0
    for channel, items in grouped.items():
        items.sort(key=lambda x: x.get("published", ""), reverse=True)
        for index, source_item in enumerate(items):
            vid = source_item.get("video_id", "")
            if not YOUTUBE_VIDEO_ID.fullmatch(vid) or youtube_id(str(source_item.get("url", ""))) != vid:
                continue
            normalized = {
                "source_id": sources.get(channel, {}).get("id"), "platform": "youtube",
                "external_id": vid, "url": source_item["url"], "title": source_item["title"],
                "channel": channel, "published_at": source_item.get("published"),
                "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "status": "inbox" if index < inbox_per_channel else "rejected",
                "source_kind": "baseline", "priority_score": 0,
            }
            _, was_created = db.upsert_item(db_path, normalized, preserve_status=True)
            if was_created:
                created += 1
                if index < inbox_per_channel: inbox += 1
                else: archived += 1
    return {"created": created, "inbox": inbox, "archived": archived}
