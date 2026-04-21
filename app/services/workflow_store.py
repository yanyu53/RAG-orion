import json

from app.services.db_backend import get_conn, is_mysql


class WorkflowStore:
    def __init__(self):
        self._init_table()

    def _init_table(self):
        with get_conn() as conn:
            cur = conn.cursor()
            if is_mysql():
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS workflow_defs (
                        name VARCHAR(191) PRIMARY KEY,
                        payload_json LONGTEXT NOT NULL,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
                    """
                )
            else:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS workflow_defs (
                        name TEXT PRIMARY KEY,
                        payload_json TEXT NOT NULL,
                        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                cols = [x[1] for x in cur.execute("PRAGMA table_info(workflow_defs)").fetchall()]
                if "updated_at" not in cols:
                    cur.execute("ALTER TABLE workflow_defs ADD COLUMN updated_at TEXT")
                    cur.execute("UPDATE workflow_defs SET updated_at = CURRENT_TIMESTAMP WHERE updated_at IS NULL")
            conn.commit()

    def save(self, name: str, payload: dict):
        with get_conn() as conn:
            cur = conn.cursor()
            body = json.dumps(payload, ensure_ascii=False)
            if is_mysql():
                cur.execute(
                    """
                    INSERT INTO workflow_defs(name, payload_json, updated_at)
                    VALUES (%s, %s, CURRENT_TIMESTAMP)
                    ON DUPLICATE KEY UPDATE payload_json=VALUES(payload_json), updated_at=CURRENT_TIMESTAMP
                    """,
                    (name, body),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO workflow_defs(name, payload_json, updated_at)
                    VALUES (?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(name) DO UPDATE SET payload_json=excluded.payload_json, updated_at=CURRENT_TIMESTAMP
                    """,
                    (name, body),
                )
            conn.commit()

    def list_names(self) -> list[str]:
        with get_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT name FROM workflow_defs ORDER BY name")
            return [x[0] for x in cur.fetchall()]

    def list_items(self) -> list[dict]:
        with get_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT name, payload_json, updated_at FROM workflow_defs ORDER BY updated_at DESC, name ASC")
            rows = cur.fetchall()
        result = []
        for name, payload_json, updated_at in rows:
            node_count = 0
            edge_count = 0
            try:
                payload = json.loads(payload_json or "{}")
                node_count = len(payload.get("nodes") or [])
                edge_count = len(payload.get("edges") or [])
            except Exception:
                pass
            result.append(
                {
                    "name": name,
                    "node_count": node_count,
                    "edge_count": edge_count,
                    "updated_at": updated_at,
                }
            )
        return result

    def load(self, name: str) -> dict | None:
        with get_conn() as conn:
            cur = conn.cursor()
            if is_mysql():
                cur.execute("SELECT payload_json FROM workflow_defs WHERE name = %s", (name,))
            else:
                cur.execute("SELECT payload_json FROM workflow_defs WHERE name = ?", (name,))
            row = cur.fetchone()
        if not row:
            return None
        try:
            return json.loads(row[0])
        except Exception:
            return None

    def delete(self, name: str) -> bool:
        with get_conn() as conn:
            cur = conn.cursor()
            if is_mysql():
                cur.execute("DELETE FROM workflow_defs WHERE name = %s", (name,))
            else:
                cur.execute("DELETE FROM workflow_defs WHERE name = ?", (name,))
            conn.commit()
            return cur.rowcount > 0


workflow_store = WorkflowStore()
