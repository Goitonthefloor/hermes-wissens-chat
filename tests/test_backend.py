"""Read-only knowledge base API — backend test suite.

Runs against the router module inside the repo (dashboard/plugin_api.py),
not against any installed copy. The knowledge root is swapped for a tmp
directory per test so nothing touches a real home folder.
"""
import os
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "dashboard"))

import plugin_api  # noqa: E402

app = FastAPI()
app.include_router(plugin_api.router)
client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture()
def root(tmp_path, monkeypatch):
    """A disposable knowledge root with known fixtures."""
    (tmp_path / "netzwerk").mkdir()
    (tmp_path / "netzwerk" / "README.md").write_text(
        "# Netzwerk\n\nTopologie und IPs.\n", encoding="utf-8"
    )
    (tmp_path / "hermes").mkdir()
    (tmp_path / "hermes" / "README.md").write_text(
        "Notiz über Hermes: Fallstricke und Pfade.\n", encoding="utf-8"
    )
    (tmp_path / "top.md").write_text("# Top\n\nErste Notiz.\n", encoding="utf-8")
    # ignored: non-md, hidden file, hidden dir
    (tmp_path / "notes.txt").write_text("keine md\n", encoding="utf-8")
    (tmp_path / ".secret.md").write_text("# Geheim\n", encoding="utf-8")
    (tmp_path / ".cache").mkdir()
    (tmp_path / ".cache" / "x.md").write_text("# x\n", encoding="utf-8")
    # hidden path part: served only if the path-confinement checks regress
    (tmp_path / ".private").mkdir()
    (tmp_path / ".private" / "x.md").write_text("# privat\n", encoding="utf-8")
    monkeypatch.setattr(plugin_api, "_profile_root", lambda: tmp_path)
    return tmp_path


def _can_symlink(tmp_path):
    try:
        probe = tmp_path / "_probe"
        probe.symlink_to(tmp_path)
        probe.unlink()
        return True
    except (OSError, NotImplementedError):
        return False


# ---------------------------------------------------------------- /list

def test_list_groups_and_counts(root):
    r = client.get("/list")
    assert r.status_code == 200
    data = r.json()
    assert data["count"] == 3
    assert data["root"] == str(root)
    groups = data["groups"]
    assert "netzwerk" in groups and "hermes" in groups
    assert "Übersicht" in groups  # root-level notes
    assert len(groups["netzwerk"]) == 1
    assert groups["netzwerk"][0]["title"] == "Netzwerk"
    assert groups["netzwerk"][0]["path"] == "netzwerk/README.md"
    # hidden files, hidden dirs and non-md files must never appear
    titles = [n["title"] for g in groups.values() for n in g]
    assert "Geheim" not in titles
    assert "privat" not in titles
    assert "notes" not in titles


def test_list_skips_symlinked_note(root):
    """A symlinked .md pointing elsewhere must not be listed."""
    if not _can_symlink(root):
        pytest.skip("symlinks not available here")
    target = root / "top.md"
    (root / "outlink.md").symlink_to(target)
    r = client.get("/list")
    assert r.status_code == 200
    paths = [n["path"] for g in r.json()["groups"].values() for n in g]
    assert "outlink.md" not in paths


# -------------------------------------------------------------- /search

def test_search_finds_and_snippets(root):
    r = client.get("/search", params={"q": "fallstricke"})
    assert r.status_code == 200
    hits = r.json()["hits"]
    assert len(hits) == 1
    assert hits[0]["path"] == "hermes/README.md"
    assert "Fallstricke" in hits[0]["snippet"]

def test_search_case_insensitive(root):
    r = client.get("/search", params={"q": "NETZWERK"})
    assert r.status_code == 200
    hits = r.json()["hits"]
    assert any(h["path"] == "netzwerk/README.md" for h in hits)

def test_search_no_match(root):
    r = client.get("/search", params={"q": "gibtesnicht"})
    assert r.status_code == 200
    assert r.json()["hits"] == []

def test_search_requires_query(root):
    r = client.get("/search")
    assert r.status_code == 422  # missing query param

def test_search_empty_query_rejected(root):
    r = client.get("/search", params={"q": ""})
    assert r.status_code == 422  # min_length=1

def test_search_long_query_rejected(root):
    r = client.get("/search", params={"q": "x" * 201})
    assert r.status_code == 422  # max_length=200


# --------------------------------------------------------------- /note

def test_note_reads_content_and_title(root):
    r = client.get("/note", params={"path": "netzwerk/README.md"})
    assert r.status_code == 200
    data = r.json()
    assert data["title"] == "Netzwerk"
    assert data["path"] == "netzwerk/README.md"
    assert "Topologie und IPs" in data["content"]

def test_note_missing_file(root):
    r = client.get("/note", params={"path": "nope.md"})
    assert r.status_code == 404

def test_note_non_md_rejected(root):
    r = client.get("/note", params={"path": "notes.txt"})
    assert r.status_code == 404

def test_note_hidden_rejected(root):
    r = client.get("/note", params={"path": ".secret.md"})
    assert r.status_code == 404

def test_note_hidden_dir_rejected(root):
    """Any dot-prefixed path part is rejected, not just a hidden file name."""
    r = client.get("/note", params={"path": ".private/x.md"})
    assert r.status_code == 404

def test_note_traversal_rejected(root):
    r = client.get("/note", params={"path": "../README.md"})
    assert r.status_code == 400
    r2 = client.get("/note", params={"path": "netzwerk/../../top.md"})
    assert r2.status_code == 400

def test_note_nul_byte_rejected(root):
    r = client.get("/note", params={"path": "top.md\x00"})
    assert r.status_code == 400

def test_note_absolute_path_rejected(root):
    r = client.get("/note", params={"path": "/etc/passwd"})
    assert r.status_code == 400

def test_note_symlink_rejected(root):
    if not _can_symlink(root):
        pytest.skip("symlinks not available here")
    target = root / "top.md"
    link = root / "link.md"
    link.symlink_to(target)
    r = client.get("/note", params={"path": "link.md"})
    assert r.status_code == 400

def test_note_symlink_escape_rejected(root, tmp_path):
    if not _can_symlink(root):
        pytest.skip("symlinks not available here")
    outside = tmp_path / "outside.md"
    outside.write_text("raus\n", encoding="utf-8")
    link = root / "esc.md"
    link.symlink_to(outside)
    r = client.get("/note", params={"path": "esc.md"})
    assert r.status_code == 400


# ------------------------------------------------------------- root resolution

def test_root_default_is_wissen(tmp_path, monkeypatch):
    """Without WISSENS_ROOT the root resolves to ~/wissen."""
    monkeypatch.delenv("WISSENS_ROOT", raising=False)
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path / "h"))
    (tmp_path / "h" / "wissen").mkdir(parents=True)
    assert plugin_api._profile_root() == (tmp_path / "h" / "wissen")

def test_root_uses_env_override(monkeypatch):
    monkeypatch.setenv("WISSENS_ROOT", "/tmp/irgendwo")
    assert plugin_api._profile_root() == Path("/tmp/irgendwo")

def test_root_reads_profile_config(tmp_path, monkeypatch):
    """plugins.wissens-chat.root in the profile config.yaml wins over ~/wissen."""
    monkeypatch.delenv("WISSENS_ROOT", raising=False)
    yaml = pytest.importorskip("yaml")
    home = tmp_path / "h"
    home.mkdir(parents=True)
    custom = tmp_path / "custom"
    custom.mkdir()
    (home / "config.yaml").write_text(
        yaml.safe_dump({"plugins": {"wissens-chat": {"root": str(custom)}}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path / "h"))
    assert plugin_api._profile_root() == custom.resolve()


# ------------------------------------------------------------- helpers

def test_title_from_heading():
    assert plugin_api._title_from("# Überschrift\n\nText", "fallback.md") == "Überschrift"
    assert plugin_api._title_from("kein heading", "fallback.md") == "fallback.md"