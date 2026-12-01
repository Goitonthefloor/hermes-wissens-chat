"""Wissens-Chat: read-only Markdown knowledge base API.

Lists, searches and reads Markdown notes from a knowledge root (default
~/wissen, override with WISSENS_ROOT or per-profile
plugins.wissens-chat.root in the active profile's config.yaml). Path-safe:
every request resolves inside the root; traversal, symlinks and hidden
files/directories are rejected.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

_log = logging.getLogger(__name__)
router = APIRouter()

MAX_NOTES = 5_000
DEFAULT_ROOT_NAME = "wissen"


def _profile_root() -> Path:
    """Root for the ACTIVE profile, resolved per request (the host scopes
    ?profile= via HERMES_HOME). Precedence: WISSENS_ROOT env >
    plugins.wissens-chat.root in config.yaml > ~/wissen."""
    env = os.environ.get("WISSENS_ROOT")
    if env:
        return Path(env).expanduser().resolve()

    home = Path.home()
    try:
        from hermes_constants import get_hermes_home

        home = Path(get_hermes_home())
    except Exception:  # pragma: no cover - host API unavailable
        _log.debug("wissens-chat: hermes_constants unavailable, using Path.home()")

    configured = None
    cfg = home / "config.yaml"
    try:
        import yaml  # bundled with the Hermes gateway

        if cfg.is_file():
            data = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
            configured = (data.get("plugins") or {}).get("wissens-chat", {}).get("root")
    except Exception as e:  # pragma: no cover - config read must never 500 a request
        _log.warning("wissens-chat: config.yaml unreadable (%s), using default root", e)

    if configured:
        return Path(configured).expanduser().resolve()
    return (Path.home() / DEFAULT_ROOT_NAME).resolve()


def _safe_relative(raw: str, root: Path) -> Path:
    """Resolve a client-supplied relative path inside root, fail-closed."""
    if not raw or "\x00" in raw:
        raise HTTPException(status_code=400, detail="invalid path")
    raw_path = root / raw
    if raw_path.is_symlink():
        raise HTTPException(status_code=400, detail="symlinks not allowed")
    p = raw_path.resolve()
    try:
        rel = p.relative_to(root)
    except ValueError:
        raise HTTPException(status_code=400, detail="path outside knowledge root")
    if any(part.startswith(".") for part in rel.parts):
        raise HTTPException(status_code=404, detail="hidden path")
    return p


def _title_from(content: str, fallback: str) -> str:
    m = re.search(r"^\s*#\s+(.+?)\s*$", content, re.MULTILINE)
    if m:
        return m.group(1).strip()
    return fallback


def _walk(root: Path) -> list[dict]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        # deterministic, skip hidden dirs; prune symlinked dirs (never descend into them)
        dirnames[:] = sorted(
            d for d in dirnames if not d.startswith(".") and not (Path(dirpath) / d).is_symlink()
        )
        for fn in sorted(filenames):
            if fn.startswith(".") or not fn.endswith(".md"):
                continue
            full = Path(dirpath) / fn
            if full.is_symlink():  # symlinked notes may point outside the root
                continue
            rel = full.relative_to(root).as_posix()
            try:
                content = full.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            out.append(
                {
                    "path": rel,
                    "title": _title_from(content, full.stem),
                    "size": full.stat().st_size,
                    "prefix": content[:300].replace("\n", " ").strip(),
                }
            )
            if len(out) >= MAX_NOTES:
                return out
    return out


@router.get("/list")
def list_notes() -> dict:
    root = _profile_root()
    notes = _walk(root)
    # group by top-level folder ("" = root)
    groups: dict[str, list[dict]] = {}
    for n in notes:
        top = n["path"].split("/", 1)[0] if "/" in n["path"] else "Übersicht"
        groups.setdefault(top, []).append(n)
    return {"root": str(root), "groups": groups, "count": len(notes)}


@router.get("/search")
def search(q: str = Query(..., min_length=1, max_length=200)) -> dict:
    root = _profile_root()
    needle = q.lower()
    hits = []
    for n in _walk(root):
        full = root / n["path"]
        if full.is_symlink():  # safety: never read a symlinked note outside the root
            continue
        try:
            content = full.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if needle in content.lower():
            idx = content.lower().find(needle)
            start = max(0, idx - 120)
            end = min(len(content), idx + 240)
            snippet = content[start:end].replace("\n", " ").strip()
            hits.append({"path": n["path"], "title": n["title"], "snippet": snippet})
    return {"query": q, "hits": hits}


@router.get("/note")
def read_note(path: str = Query(..., max_length=500)) -> dict:
    root = _profile_root()
    p = _safe_relative(path, root)
    if not p.is_file() or p.suffix != ".md":
        raise HTTPException(status_code=404, detail="not a markdown note")
    try:
        content = p.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"read failed: {e}")
    return {"path": path, "title": _title_from(content, p.stem), "content": content}