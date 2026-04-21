from datetime import datetime

from app.config import settings
from app.services.db_backend import get_conn, is_mysql


def _migrate_sqlite_tenant(cur) -> None:
    cur.execute("PRAGMA table_info(knowledge_documents)")
    cols = {row[1] for row in cur.fetchall()}
    if cols and "tenant_id" not in cols:
        cur.execute(
            "ALTER TABLE knowledge_documents ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default'"
        )


def _migrate_mysql_tenant(cur) -> None:
    cur.execute(
        """
        SELECT COUNT(*) FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'knowledge_documents' AND COLUMN_NAME = 'tenant_id'
        """
    )
    row = cur.fetchone()
    if row and row[0] == 0:
        cur.execute(
            "ALTER TABLE knowledge_documents ADD COLUMN tenant_id VARCHAR(64) NOT NULL DEFAULT 'default'"
        )


class KnowledgeStore:
    def __init__(self, db_path: str = "./data/session/knowledge_docs.db"):
        self._init_db()

    def _init_db(self):
        with get_conn() as conn:
            cur = conn.cursor()
            if is_mysql():
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS knowledge_documents (
                        source VARCHAR(512) PRIMARY KEY,
                        name VARCHAR(255) NOT NULL,
                        tenant_id VARCHAR(64) NOT NULL DEFAULT 'default',
                        source_tag VARCHAR(128),
                        size_bytes BIGINT DEFAULT 0,
                        status VARCHAR(64) DEFAULT 'parsed',
                        imported_at VARCHAR(64) NOT NULL,
                        preview LONGTEXT
                    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
                    """
                )
                try:
                    _migrate_mysql_tenant(cur)
                except Exception:
                    pass
            else:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS knowledge_documents (
                        source TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        tenant_id TEXT NOT NULL DEFAULT 'default',
                        source_tag TEXT,
                        size_bytes INTEGER DEFAULT 0,
                        status TEXT DEFAULT 'parsed',
                        imported_at TEXT NOT NULL,
                        preview TEXT DEFAULT ''
                    )
                    """
                )
                _migrate_sqlite_tenant(cur)
            conn.commit()

    def upsert_documents(self, docs: list[dict]):
        now = datetime.now().isoformat(timespec="seconds")
        with get_conn() as conn:
            cur = conn.cursor()
            for d in docs:
                tid = (d.get("tenant_id") or settings.default_tenant_id or "default").strip() or "default"
                params = (
                    d.get("source", ""),
                    d.get("name", ""),
                    tid,
                    d.get("source_tag", ""),
                    int(d.get("size_bytes", 0)),
                    d.get("status", "parsed"),
                    d.get("imported_at", now),
                    d.get("preview", ""),
                )
                if is_mysql():
                    cur.execute(
                        """
                        INSERT INTO knowledge_documents
                        (source, name, tenant_id, source_tag, size_bytes, status, imported_at, preview)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE
                            name=VALUES(name),
                            tenant_id=VALUES(tenant_id),
                            source_tag=VALUES(source_tag),
                            size_bytes=VALUES(size_bytes),
                            status=VALUES(status),
                            imported_at=VALUES(imported_at),
                            preview=VALUES(preview)
                        """,
                        params,
                    )
                else:
                    cur.execute(
                        """
                        INSERT INTO knowledge_documents
                        (source, name, tenant_id, source_tag, size_bytes, status, imported_at, preview)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(source) DO UPDATE SET
                            name=excluded.name,
                            tenant_id=excluded.tenant_id,
                            source_tag=excluded.source_tag,
                            size_bytes=excluded.size_bytes,
                            status=excluded.status,
                            imported_at=excluded.imported_at,
                            preview=excluded.preview
                        """,
                        params,
                    )
            conn.commit()

    def list_documents(self, tenant_id: str | None = None) -> list[dict]:
        tid = (tenant_id or settings.default_tenant_id or "default").strip() or "default"
        with get_conn() as conn:
            cur = conn.cursor()
            if is_mysql():
                if settings.multi_tenant_enabled:
                    cur.execute(
                        """
                        SELECT source, name, tenant_id, source_tag, size_bytes, status, imported_at, preview
                        FROM knowledge_documents
                        WHERE tenant_id = %s
                        ORDER BY imported_at DESC
                        """,
                        (tid,),
                    )
                else:
                    cur.execute(
                        """
                        SELECT source, name, tenant_id, source_tag, size_bytes, status, imported_at, preview
                        FROM knowledge_documents
                        ORDER BY imported_at DESC
                        """
                    )
            else:
                if settings.multi_tenant_enabled:
                    cur.execute(
                        """
                        SELECT source, name, tenant_id, source_tag, size_bytes, status, imported_at, preview
                        FROM knowledge_documents
                        WHERE tenant_id = ?
                        ORDER BY imported_at DESC
                        """,
                        (tid,),
                    )
                else:
                    cur.execute(
                        """
                        SELECT source, name, tenant_id, source_tag, size_bytes, status, imported_at, preview
                        FROM knowledge_documents
                        ORDER BY imported_at DESC
                        """
                    )
            rows = cur.fetchall()
        out: list[dict] = []
        for r in rows:
            if len(r) >= 8:
                out.append(
                    {
                        "source": r[0],
                        "name": r[1],
                        "tenant_id": r[2],
                        "source_tag": r[3],
                        "size_bytes": r[4],
                        "status": r[5],
                        "imported_at": r[6],
                        "preview": r[7],
                    }
                )
            else:
                out.append(
                    {
                        "source": r[0],
                        "name": r[1],
                        "tenant_id": settings.default_tenant_id,
                        "source_tag": r[2],
                        "size_bytes": r[3],
                        "status": r[4],
                        "imported_at": r[5],
                        "preview": r[6],
                    }
                )
        return out

    def get_document(self, source: str, tenant_id: str | None = None) -> dict | None:
        tid = (tenant_id or settings.default_tenant_id or "default").strip() or "default"
        with get_conn() as conn:
            cur = conn.cursor()
            if is_mysql():
                if settings.multi_tenant_enabled:
                    cur.execute(
                        """
                        SELECT source, name, tenant_id, source_tag, size_bytes, status, imported_at, preview
                        FROM knowledge_documents
                        WHERE source = %s AND tenant_id = %s
                        """,
                        (source, tid),
                    )
                else:
                    cur.execute(
                        """
                        SELECT source, name, tenant_id, source_tag, size_bytes, status, imported_at, preview
                        FROM knowledge_documents
                        WHERE source = %s
                        """,
                        (source,),
                    )
            else:
                if settings.multi_tenant_enabled:
                    cur.execute(
                        """
                        SELECT source, name, tenant_id, source_tag, size_bytes, status, imported_at, preview
                        FROM knowledge_documents
                        WHERE source = ? AND tenant_id = ?
                        """,
                        (source, tid),
                    )
                else:
                    cur.execute(
                        """
                        SELECT source, name, tenant_id, source_tag, size_bytes, status, imported_at, preview
                        FROM knowledge_documents
                        WHERE source = ?
                        """,
                        (source,),
                    )
            row = cur.fetchone()
        if not row:
            return None
        if len(row) >= 8:
            return {
                "source": row[0],
                "name": row[1],
                "tenant_id": row[2],
                "source_tag": row[3],
                "size_bytes": row[4],
                "status": row[5],
                "imported_at": row[6],
                "preview": row[7],
            }
        return {
            "source": row[0],
            "name": row[1],
            "tenant_id": settings.default_tenant_id,
            "source_tag": row[2],
            "size_bytes": row[3],
            "status": row[4],
            "imported_at": row[5],
            "preview": row[6],
        }

    def delete_document(self, source: str, tenant_id: str | None = None) -> bool:
        tid = (tenant_id or settings.default_tenant_id or "default").strip() or "default"
        with get_conn() as conn:
            cur = conn.cursor()
            if is_mysql():
                if settings.multi_tenant_enabled:
                    cur.execute(
                        "DELETE FROM knowledge_documents WHERE source = %s AND tenant_id = %s",
                        (source, tid),
                    )
                else:
                    cur.execute("DELETE FROM knowledge_documents WHERE source = %s", (source,))
            else:
                if settings.multi_tenant_enabled:
                    cur.execute(
                        "DELETE FROM knowledge_documents WHERE source = ? AND tenant_id = ?",
                        (source, tid),
                    )
                else:
                    cur.execute("DELETE FROM knowledge_documents WHERE source = ?", (source,))
            conn.commit()
            return cur.rowcount > 0
