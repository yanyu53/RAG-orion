import json
from datetime import datetime

from app.services.db_backend import get_conn, is_mysql


class SessionStore:
    def __init__(self):
        self._init_table()

    def _migrate_sqlite_updated_at(self, cur) -> None:
        cur.execute("PRAGMA table_info(chat_history)")
        cols = {row[1] for row in cur.fetchall()}
        if cols and "updated_at" not in cols:
            cur.execute("ALTER TABLE chat_history ADD COLUMN updated_at TEXT")

    def _init_table(self):
        with get_conn() as conn:
            cur = conn.cursor()
            if is_mysql():
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS chat_history (
                        session_id VARCHAR(191) PRIMARY KEY,
                        messages_json LONGTEXT NOT NULL,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                    ) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci
                    """
                )
            else:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS chat_history (
                        session_id TEXT PRIMARY KEY,
                        messages_json TEXT NOT NULL,
                        updated_at TEXT NOT NULL DEFAULT ''
                    )
                    """
                )
                self._migrate_sqlite_updated_at(cur)
            conn.commit()

    def get_messages(self, session_id: str) -> list[dict]:
        with get_conn() as conn:
            cur = conn.cursor()
            if is_mysql():
                cur.execute("SELECT messages_json FROM chat_history WHERE session_id = %s", (session_id,))
            else:
                cur.execute("SELECT messages_json FROM chat_history WHERE session_id = ?", (session_id,))
            row = cur.fetchone()
        if not row:
            return []
        try:
            return json.loads(row[0])
        except Exception:
            return []

    def save_messages(self, session_id: str, messages: list[dict]):
        data = json.dumps(messages, ensure_ascii=False)
        now_iso = datetime.now().isoformat(timespec="seconds")
        with get_conn() as conn:
            cur = conn.cursor()
            if is_mysql():
                cur.execute(
                    """
                    INSERT INTO chat_history(session_id, messages_json)
                    VALUES(%s, %s)
                    ON DUPLICATE KEY UPDATE messages_json=VALUES(messages_json)
                    """,
                    (session_id, data),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO chat_history(session_id, messages_json, updated_at)
                    VALUES(?, ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        messages_json=excluded.messages_json,
                        updated_at=excluded.updated_at
                    """,
                    (session_id, data, now_iso),
                )
            conn.commit()

    def list_sessions(self) -> list[dict]:
        with get_conn() as conn:
            cur = conn.cursor()
            if is_mysql():
                cur.execute(
                    "SELECT session_id, messages_json FROM chat_history ORDER BY updated_at DESC"
                )
            else:
                cur.execute(
                    """
                    SELECT session_id, messages_json FROM chat_history
                    ORDER BY COALESCE(NULLIF(updated_at, ''), '1970-01-01T00:00:00') DESC
                    """
                )
            rows = cur.fetchall()
        result = []
        for sid, messages_json in rows:
            try:
                msgs = json.loads(messages_json)
            except Exception:
                msgs = []
            preview = ""
            for m in reversed(msgs):
                if m.get("role") == "user":
                    raw = (m.get("content") or "").replace("\n", " ").strip()
                    preview = raw[:72] + ("…" if len(raw) > 72 else "")
                    break
            result.append(
                {
                    "session_id": sid,
                    "turns": len(msgs) // 2,
                    "preview": preview or sid,
                }
            )
        return result

    def delete_session(self, session_id: str):
        with get_conn() as conn:
            cur = conn.cursor()
            if is_mysql():
                cur.execute("DELETE FROM chat_history WHERE session_id = %s", (session_id,))
            else:
                cur.execute("DELETE FROM chat_history WHERE session_id = ?", (session_id,))
            conn.commit()
