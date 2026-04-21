# MySQL + Navicat 一键落库说明

## 1. 在 Navicat 建库建表

1. 打开 Navicat Premium 17，连接你的 MySQL 实例。  
2. 新建查询，打开并执行：`sql/mysql_init_orion_rag.sql`。  
3. 执行后确认存在 3 张表：
   - `chat_history`
   - `workflow_defs`
   - `knowledge_documents`

## 2. 项目配置已切到 MySQL

项目 `.env` 已设置：

- `DB_BACKEND=mysql`
- `MYSQL_HOST=127.0.0.1`
- `MYSQL_PORT=3306`
- `MYSQL_USER=root`
- `MYSQL_PASSWORD=123456`
- `MYSQL_DATABASE=orion_rag`

如果你的账号密码不同，修改 `.env` 对应字段即可。

## 3. 迁移旧 SQLite 数据到 MySQL

在项目根目录执行：

```bash
pip install -r requirements.txt
python -m app.scripts.migrate_sqlite_to_mysql
```

迁移会把以下内容写入 MySQL：

- 会话历史（`chat_history`）
- 已保存工作流（`workflow_defs`）
- 知识库文档元信息（`knowledge_documents`）

## 4. 启动服务

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8090 --reload
```

## 5. 验证是否成功

在 Navicat 查询：

```sql
SELECT COUNT(*) FROM chat_history;
SELECT COUNT(*) FROM workflow_defs;
SELECT COUNT(*) FROM knowledge_documents;
```

如果记录数增长，说明持久化已走 MySQL，不会再因浏览器端口变化丢失。
