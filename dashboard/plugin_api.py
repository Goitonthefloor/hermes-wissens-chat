"""Wissens-Chat: read-only Markdown knowledge base API.

Lists, searches and reads Markdown notes from a knowledge root (default
~/wissen, override with WISSENS_ROOT). Path-safe: every request resolves
inside the root; traversal, symlinks and hidden files are rejected.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

router = APIRouter()


def _root() -> Path:
    env = os.environ.get("WISSENS_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    return (Path.home() / "wissen").resolve()


ROOT = _root()
MAX_NOTES = 5_000


def _safe_relative(raw: str) -> Path:
    """Resolve a client-supplied relative path inside ROOT, fail-closed."""
    if not raw or "\x00" in raw:
        raise HTTPException(status_code=400, detail="invalid path")
    raw_path = ROOT / raw
    if raw_path.is_symlink():
        raise HTTPException(status_code=400, detail="symlinks not allowed")
    p = raw_path.resolve()
    try:
        p.relative_to(ROOT)
    except ValueError:
        raise HTTPException(status_code=400, detail="path outside knowledge root")
    return p


def _title_from(content: str, fallback: str) -> str:
    m = re.search(r"^\s*#\s+(.+?)\s*$", content, re.MULTILINE)
    if m:
        return m.group(1).strip()
    return fallback


def _walk(root: Path) -> list[dict]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        # deterministic, skip hidden
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for fn in sorted(filenames):
            if fn.startswith(".") or not fn.endswith(".md"):
                continue
            full = Path(dirpath) / fn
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
    notes = _walk(ROOT)
    # group by top-level folder ("" = root)
    groups: dict[str, list[dict]] = {}
    for n in notes:
        top = n["path"].split("/", 1)[0] if "/" in n["path"] else "Übersicht"
        groups.setdefault(top, []).append(n)
    return {"root": str(ROOT), "groups": groups, "count": len(notes)}


@router.get("/search")
def search(q: str = Query(..., min_length=1, max_length=200)) -> dict:
    needle = q.lower()
    notes = _walk(ROOT)
    hits = []
    for n in notes:
        try:
            content = (ROOT / n["path"]).read_text(encoding="utf-8", errors="replace")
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
    p = _safe_relative(path)
    if not p.is_file() or p.suffix != ".md":
        raise HTTPException(status_code=404, detail="not a markdown note")
    if p.name.startswith("."):
        raise HTTPException(status_code=404, detail="hidden file")
    try:
        content = p.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"read failed: {e}")
    return {"path": path, "title": _title_from(content, p.stem), "content": content}
