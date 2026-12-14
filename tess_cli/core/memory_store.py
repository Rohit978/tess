import json
import os
import re
import sqlite3
import tempfile
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional


def resolve_tess_home() -> str:
    """Resolve TESS home directory with TESS_HOME override and temp fallback."""
    env_home = os.environ.get("TESS_HOME")
    base = env_home or os.path.join(os.path.expanduser("~"), ".tess")
    try:
        os.makedirs(base, exist_ok=True)
        return base
    except (PermissionError, OSError):
        fallback = os.path.join(tempfile.gettempdir(), "tess_fallback")
        os.makedirs(fallback, exist_ok=True)
        return fallback


class MemoryStore:
    """
    Unified SQLite-backed memory store for TESS:
      - facts: user profile facts, preferences, structured key-values
      - episodes: distilled session summaries and episodic checkpoints
      - documents: searchable knowledge chunks with FTS5 + LIKE fallback
    """

    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            db_path = os.path.join(resolve_tess_home(), "memory.db")
        self.db_path = db_path
        parent = os.path.dirname(os.path.abspath(self.db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        self.fts_enabled = True
        self._init_db()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self):
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    key TEXT,
                    value TEXT NOT NULL,
                    source TEXT,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_facts_user_key
                ON facts(user_id, key)
                WHERE key IS NOT NULL
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    metadata_json TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    source TEXT,
                    content TEXT NOT NULL,
                    metadata_json TEXT,
                    updated_at TEXT NOT NULL
                )
                """
            )
            try:
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts
                    USING fts5(doc_id UNINDEXED, source, content)
                    """
                )
            except sqlite3.OperationalError:
                self.fts_enabled = False

    @staticmethod
    def _now_iso() -> str:
        return datetime.now().isoformat()

    # ── Facts ────────────────────────────────────────────────────────────────

    def upsert_fact(
        self,
        user_id: str,
        key: Optional[str],
        value: str,
        source: str = "manual",
    ) -> bool:
        val = str(value).strip()
        if not val:
            return False
        uid = str(user_id or "default")
        now = self._now_iso()
        with self._connect() as conn:
            if key is not None:
                k = str(key).strip()
                conn.execute(
                    """
                    INSERT INTO facts (user_id, key, value, source, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, key) WHERE key IS NOT NULL
                    DO UPDATE SET value=excluded.value, source=excluded.source, updated_at=excluded.updated_at
                    """,
                    (uid, k, val, source, now),
                )
                return True

            existing = conn.execute(
                "SELECT 1 FROM facts WHERE user_id = ? AND lower(value) = lower(?) LIMIT 1",
                (uid, val),
            ).fetchone()
            if existing:
                return False
            conn.execute(
                "INSERT INTO facts (user_id, key, value, source, updated_at) VALUES (?, NULL, ?, ?, ?)",
                (uid, val, source, now),
            )
            return True

    def get_fact(self, user_id: str, key: str) -> Optional[str]:
        uid = str(user_id or "default")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM facts WHERE user_id = ? AND key = ? LIMIT 1",
                (uid, str(key)),
            ).fetchone()
            return row["value"] if row else None

    def list_facts(self, user_id: str = "default") -> List[Dict[str, Any]]:
        uid = str(user_id or "default")
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, user_id, key, value, source, updated_at FROM facts WHERE user_id = ? ORDER BY id ASC",
                (uid,),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_fact(self, user_id: str, key: str) -> bool:
        uid = str(user_id or "default")
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM facts WHERE user_id = ? AND key = ?",
                (uid, str(key)),
            )
            return cur.rowcount > 0

    # ── Episodes ─────────────────────────────────────────────────────────────

    def add_episode(
        self,
        user_id: str,
        summary: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> int:
        uid = str(user_id or "default")
        meta_json = json.dumps(metadata or {}, default=str)
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO episodes (user_id, summary, metadata_json, created_at) VALUES (?, ?, ?, ?)",
                (uid, str(summary), meta_json, self._now_iso()),
            )
            return int(cur.lastrowid)

    def list_episodes(self, user_id: str = "default", limit: int = 20) -> List[Dict[str, Any]]:
        uid = str(user_id or "default")
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, user_id, summary, metadata_json, created_at FROM episodes WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (uid, int(limit)),
            ).fetchall()
            out = []
            for r in rows:
                item = dict(r)
                try:
                    item["metadata"] = json.loads(item.get("metadata_json") or "{}")
                except Exception:
                    item["metadata"] = {}
                out.append(item)
            return out

    # ── Documents & Search ───────────────────────────────────────────────────

    def upsert_document(
        self,
        doc_id: str,
        content: str,
        source: str = "memory",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        meta_json = json.dumps(metadata or {}, default=str)
        now = self._now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents (id, source, content, metadata_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    source=excluded.source,
                    content=excluded.content,
                    metadata_json=excluded.metadata_json,
                    updated_at=excluded.updated_at
                """,
                (str(doc_id), str(source), str(content), meta_json, now),
            )
            if self.fts_enabled:
                conn.execute("DELETE FROM documents_fts WHERE doc_id = ?", (str(doc_id),))
                conn.execute(
                    "INSERT INTO documents_fts (doc_id, source, content) VALUES (?, ?, ?)",
                    (str(doc_id), str(source), str(content)),
                )

    def search_documents(self, query: str, limit: int = 3) -> List[Dict[str, Any]]:
        tokens = re.findall(r"[A-Za-z0-9_]+", str(query or ""))
        if not tokens:
            return []

        with self._connect() as conn:
            if self.fts_enabled:
                fts_expr = " OR ".join(f'"{t}"' for t in tokens)
                try:
                    rows = conn.execute(
                        """
                        SELECT d.id, d.source, d.content, d.metadata_json, d.updated_at
                        FROM documents_fts f
                        JOIN documents d ON d.id = f.doc_id
                        WHERE documents_fts MATCH ?
                        ORDER BY bm25(documents_fts)
                        LIMIT ?
                        """,
                        (fts_expr, int(limit)),
                    ).fetchall()
                    if rows:
                        return [dict(r) for r in rows]
                except sqlite3.OperationalError:
                    pass

            # LIKE fallback
            clauses = " OR ".join(["content LIKE ? OR source LIKE ?"] * len(tokens))
            params: List[Any] = []
            for t in tokens:
                pat = f"%{t}%"
                params.extend([pat, pat])
            params.append(int(limit))
            rows = conn.execute(
                f"SELECT id, source, content, metadata_json, updated_at FROM documents WHERE {clauses} ORDER BY updated_at DESC LIMIT ?",
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    # ── Stats & Legacy Migration ─────────────────────────────────────────────

    def get_stats(self) -> Dict[str, int]:
        with self._connect() as conn:
            facts = conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0]
            episodes = conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
            documents = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        return {"facts": int(facts), "episodes": int(episodes), "documents": int(documents)}

    def import_legacy_user_profile(self, profile_path: str, user_id: str = "default") -> int:
        if not profile_path or not os.path.exists(profile_path):
            return 0
        try:
            with open(profile_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return 0

        imported = 0
        for fact in data.get("facts", []):
            text = fact.get("text") if isinstance(fact, dict) else str(fact)
            source = fact.get("source", "legacy_profile") if isinstance(fact, dict) else "legacy_profile"
            if text and self.upsert_fact(user_id, None, text, source=source):
                imported += 1
        return imported

    def import_legacy_memory_centric(self, mc_path: str, user_id: str = "default") -> int:
        if not mc_path or not os.path.exists(mc_path):
            return 0
        try:
            with open(mc_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return 0

        imported = 0
        structured = data.get("structured_memory", {})
        if isinstance(structured, dict):
            for k, v in structured.items():
                if self.upsert_fact(user_id, str(k), str(v), source="legacy_memory_centric"):
                    imported += 1
        return imported
