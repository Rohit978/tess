import json
import os
import subprocess
import sys
from types import SimpleNamespace

from tess_cli.core.cognitive_layers import MemoryCentricCore
from tess_cli.core.knowledge_base import KnowledgeBase
from tess_cli.core.librarian import LibrarianHandler, is_excluded_path
from tess_cli.core.memory_store import MemoryStore
from tess_cli.core.user_profile import UserProfile


def test_memory_store_facts_episodes_and_fts(tmp_path):
    store = MemoryStore(db_path=str(tmp_path / "memory.db"))

    # Keyed fact upsert + update
    assert store.upsert_fact("u1", "editor", "neovim", source="test") is True
    assert store.upsert_fact("u1", "editor", "vscode", source="test") is True
    assert store.get_fact("u1", "editor") == "vscode"

    # Unkeyed fact deduplication (case-insensitive)
    assert store.upsert_fact("u1", None, "Likes dark mode", source="test") is True
    assert store.upsert_fact("u1", None, "likes dark mode", source="test") is False
    assert len(store.list_facts("u1")) == 2

    # Delete keyed fact
    assert store.delete_fact("u1", "editor") is True
    assert store.get_fact("u1", "editor") is None

    # Episodes
    ep_id = store.add_episode("u1", "Reviewed TESS architecture", {"step": 1})
    assert ep_id > 0
    eps = store.list_episodes("u1")
    assert len(eps) == 1
    assert eps[0]["summary"] == "Reviewed TESS architecture"
    assert eps[0]["metadata"]["step"] == 1

    # Documents + FTS5 search (including punctuation-heavy queries)
    store.upsert_document("doc1", "TESS uses SQLite FTS5 for unified memory!", source="notes.md")
    store.upsert_document("doc2", "WhatsApp adapter uses dry-run mode.", source="wa.md")
    hits = store.search_documents("SQLite FTS5?!", limit=2)
    assert len(hits) >= 1
    assert hits[0]["id"] == "doc1"

    stats = store.get_stats()
    assert stats == {"facts": 1, "episodes": 1, "documents": 2}


def test_legacy_json_migration_and_facades(monkeypatch, tmp_path):
    monkeypatch.setenv("TESS_HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    # Write legacy JSON files
    legacy_profile = tmp_path / "user_profile.json"
    legacy_profile.write_text(
        json.dumps({"facts": [{"text": "Drinks black coffee", "source": "legacy"}]}),
        encoding="utf-8",
    )
    legacy_mc = tmp_path / "memory_centric_u9.json"
    legacy_mc.write_text(
        json.dumps({"structured_memory": {"timezone": "IST"}, "procedural_memory": [], "episodic_memory": []}),
        encoding="utf-8",
    )

    profile = UserProfile(track_session=False)
    profile.learn_fact("Uses Windows 11", source="test")
    mc = MemoryCentricCore(user_id="u9")
    mc.store_fact("theme", "dark")

    kb = KnowledgeBase(use_chroma=False)
    kb.store_memory("Phase 1B unified memory test snippet", metadata={"type": "session_summary", "user_id": "u9"})
    search_out = kb.search_memory("unified memory snippet", n_results=2)
    assert "Phase 1B unified memory test snippet" in search_out
    assert "Unified Memory:" in kb.get_stats()

    store = MemoryStore(db_path=str(tmp_path / "memory.db"))
    default_facts = [f["value"] for f in store.list_facts("default")]
    assert "Drinks black coffee" in default_facts
    assert "Uses Windows 11" in default_facts
    assert store.get_fact("u9", "timezone") == "IST"
    assert store.get_fact("u9", "theme") == "dark"


def test_librarian_excludes_secrets_and_indexes_without_chroma(monkeypatch, tmp_path):
    monkeypatch.setenv("TESS_HOME", str(tmp_path))
    (tmp_path / ".gitignore").write_text("*.secret\nignored_dir/\n", encoding="utf-8")

    assert is_excluded_path(str(tmp_path / ".env"), str(tmp_path)) is True
    assert is_excluded_path(str(tmp_path / "token_gmail.json"), str(tmp_path)) is True
    assert is_excluded_path(str(tmp_path / "credentials.json"), str(tmp_path)) is True
    assert is_excluded_path(str(tmp_path / "notes.secret"), str(tmp_path)) is True
    assert is_excluded_path(str(tmp_path / "ignored_dir" / "a.py"), str(tmp_path)) is True
    assert is_excluded_path(str(tmp_path / "app.py"), str(tmp_path)) is False

    kb = KnowledgeBase(use_chroma=False)
    handler = LibrarianHandler(kb, watch_root=str(tmp_path))

    # Secret file must be skipped
    env_file = tmp_path / ".env"
    env_file.write_text("GROQ_API_KEY=secret123", encoding="utf-8")
    handler.on_modified(SimpleNamespace(is_directory=False, src_path=str(env_file)))
    assert "GROQ_API_KEY" not in kb.search_memory("GROQ_API_KEY")

    # Normal code file must be indexed into MemoryStore even with collection=None
    app_file = tmp_path / "app.py"
    app_file.write_text("def hello_tess():\n    return 'unified_librarian_ok'\n", encoding="utf-8")
    handler.on_modified(SimpleNamespace(is_directory=False, src_path=str(app_file)))
    assert "unified_librarian_ok" in kb.search_memory("unified_librarian_ok")


def test_cli_help_fast_exit():
    res = subprocess.run(
        [sys.executable, "-m", "tess_cli", "--help"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0
    assert "Usage:" in res.stdout
