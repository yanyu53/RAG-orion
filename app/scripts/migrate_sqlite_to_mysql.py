import sqlite3

from app.config import settings
from app.services.knowledge_store import KnowledgeStore
from app.services.session_store import SessionStore
from app.services.workflow_store import WorkflowStore


def main():
    sqlite_path = settings.session_db_path
    src = sqlite3.connect(sqlite_path)
    src_cur = src.cursor()

    # 初始化目标库表结构（由各 Store 自动建表）
    SessionStore()
    WorkflowStore()
    KnowledgeStore()

    from app.services.db_backend import get_conn, is_mysql

    if not is_mysql():
        print("当前 DB_BACKEND 不是 mysql，无需迁移。")
        return

    src_cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    src_tables = {x[0] for x in src_cur.fetchall()}

    with get_conn() as dst:
        dcur = dst.cursor()

        if "chat_history" in src_tables:
            src_cur.execute("SELECT session_id, messages_json FROM chat_history")
            for session_id, messages_json in src_cur.fetchall():
                dcur.execute(
                    """
                    INSERT INTO chat_history(session_id, messages_json)
                    VALUES(%s, %s)
                    ON DUPLICATE KEY UPDATE messages_json=VALUES(messages_json)
                    """,
                    (session_id, messages_json),
                )

        if "workflow_defs" in src_tables:
            src_cur.execute("SELECT name, payload_json FROM workflow_defs")
            for name, payload_json in src_cur.fetchall():
                dcur.execute(
                    """
                    INSERT INTO workflow_defs(name, payload_json, updated_at)
                    VALUES(%s, %s, CURRENT_TIMESTAMP)
                    ON DUPLICATE KEY UPDATE payload_json=VALUES(payload_json), updated_at=CURRENT_TIMESTAMP
                    """,
                    (name, payload_json),
                )

        if "knowledge_documents" in src_tables:
            src_cur.execute(
                """
                SELECT source, name, source_tag, size_bytes, status, imported_at, preview
                FROM knowledge_documents
                """
            )
            for row in src_cur.fetchall():
                dcur.execute(
                    """
                    INSERT INTO knowledge_documents
                    (source, name, source_tag, size_bytes, status, imported_at, preview)
                    VALUES(%s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        name=VALUES(name),
                        source_tag=VALUES(source_tag),
                        size_bytes=VALUES(size_bytes),
                        status=VALUES(status),
                        imported_at=VALUES(imported_at),
                        preview=VALUES(preview)
                    """,
                    row,
                )
        dst.commit()

    src.close()
    print("迁移完成：chat_history / workflow_defs / knowledge_documents")


if __name__ == "__main__":
    main()

