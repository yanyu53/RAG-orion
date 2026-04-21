# Orion Vertical RAG LoRA Lab

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111%2B-009688.svg)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18-61DAFB.svg)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-5-646CFF.svg)](https://vitejs.dev/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)

一个面向垂直领域知识问答与流程化求解的智能体工程模板。  
项目聚焦三件事：**RAG 检索增强**、**Orion 多 Agent 协作**、**可视化 DAG 工作流编排**。

**English Summary**: A practical full-stack template for domain-specific AI assistants, combining RAG, multi-agent orchestration, and visual DAG workflows.

---

## 项目亮点

- **RAG 闭环**：文档入库 -> 分块向量化 -> 相似检索 -> 引用增强生成
- **多 Agent 协作**：支持经典链路与 `orion-team` 三角色接力（监管/执行/校验）
- **工作流可编排**：前端拖拽 DAG，后端拓扑执行，SSE 实时回传节点状态
- **前后端分离**：FastAPI + React/Vite，易于二次开发与部署
- **训练入口齐全**：提供 LoRA 数据预处理、训练模板与 RAG 评测脚本

## 截图

> 建议将以下图片放在 `docs/assets/` 下，并替换为真实截图路径。

![App Overview](docs/assets/app-overview.png)
![Workflow DAG](docs/assets/workflow-dag.png)
![Orion Agent Stream](docs/assets/orion-agent-stream.png)

---

## 技术栈

| 层级 | 选型 |
|------|------|
| 后端 | Python、FastAPI、Uvicorn、Pydantic v2 |
| 检索 | Chroma、sentence-transformers、（可选）BM25/rerank |
| 模型调用 | OpenAI 兼容 API（`openai` SDK） |
| 前端 | React 18、Vite 5、Ant Design、@xyflow/react、framer-motion |
| 持久化 | SQLite（会话）、Chroma（向量） |

---

## 项目结构

```text
orion-vertical-rag-lora-lab/
├─ app/
│  ├─ main.py
│  ├─ config.py
│  ├─ schemas.py
│  ├─ deps.py
│  ├─ routes/
│  │  ├─ chat.py
│  │  ├─ knowledge.py
│  │  ├─ agents.py
│  │  ├─ workflow.py
│  │  └─ metrics.py
│  └─ services/
│     ├─ rag_pipeline.py
│     ├─ agent_orchestrator.py
│     ├─ agent_llm.py
│     ├─ vector_store.py
│     ├─ document_loader.py
│     ├─ splitter.py
│     ├─ reranker.py
│     ├─ session_store.py
│     └─ workflow_store.py
├─ frontend/
├─ scripts/
├─ docs/
│  ├─ 智能体开发文档.md
│  ├─ 项目技术解析与RAG实现.md
│  └─ GitHub上传指南.md
├─ run_dev.py
├─ requirements.txt
└─ .env.example
```

---

## 架构图（Mermaid）

```mermaid
flowchart LR
  U[User] --> FE[Frontend React + Vite]
  FE -->|HTTP/SSE| API[FastAPI Backend]
  API --> CHAT[chat routes]
  API --> AGENT[agents/workflow routes]
  CHAT --> RAG[rag_pipeline]
  AGENT --> ORCH[agent_orchestrator]
  RAG --> VS[Chroma Vector Store]
  RAG --> LLM[LLM Provider OpenAI Compatible]
  ORCH --> LLM
  API --> SS[(SQLite Session Store)]
```

---

## 核心能力

- **多轮会话**：按 `session_id` 持久化历史，支持上下文续聊
- **知识库问答（RAG）**：支持 `top_k`、`score_threshold`、流式输出
- **多格式文档入库**：`txt/md/pdf/docx/pptx/csv/json` 等
- **多 Agent 求解**：普通模式 + `orion-team` 模式
- **工作流引擎**：节点配置、保存/加载、可视化执行轨迹
- **可选多租户**：通过 `X-Tenant-Id` 与配置开关控制

---

## RAG 是如何实现的

RAG 主链路由 `app/services/rag_pipeline.py` 组织，`vector_store.py` 提供检索能力。

### 1) 入库阶段

1. 文档加载（`document_loader.py`）
2. 文本分块（`splitter.py`，默认有 `chunk_size` / `chunk_overlap`）
3. 嵌入向量化（`sentence-transformers`）
4. 写入 Chroma（文本 + 向量 + metadata）

### 2) 查询阶段

1. 用户 query 向量化
2. 向量检索 Top-K
3. 按相似度阈值过滤
4. 构造 `context` 与 `references`
5. 调用 LLM 生成答案（普通 / 流式）

### 3) 会话与可解释性

- 回答与历史轮次写入 SQLite
- 可附带引用信息，便于解释“回答依据来自哪里”
- 在多 Agent 模式下可写入 `orion_bubbles` 以支持分角色可视化回放

---

## Orion 多 Agent 与工作流机制

### Orion Agent Team

当 `AGENT_OUTPUT_MODE=orion-team` 时，采用三角色接力：

- **Harper（监管）**
- **Benjamin（执行）**
- **Lucas（校验）**

该模式强调单遍协作与结果可观测，前端展示为 `orionBubbles`。

### DAG 工作流

- 前端编辑节点与连线（XYFlow）
- 后端按拓扑关系执行节点
- SSE 逐步推送执行事件（如 `thinking`、`agent_bubble`、`done`）

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

```bash
cd frontend
npm install
cd ..
```

### 2. 配置环境变量

```bash
cp .env.example .env
```

请至少检查这些配置：

- `OPENAI_BASE_URL`
- `OPENAI_API_KEY`
- `LLM_MODEL`
- `EMBEDDING_MODEL`
- `AGENT_OUTPUT_MODE`（推荐 `orion-team`）

### 3. 启动项目

一键启动（推荐）：

```bash
python run_dev.py
```

或手动启动：

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8090 --reload
```

```bash
cd frontend
npm run dev
```

访问地址：

- 前端：`http://127.0.0.1:5173`
- Swagger：`http://127.0.0.1:8090/docs`
- 健康检查：`GET /health`

---

## 常用接口

### 知识库

- `POST /knowledge/ingest_path`
- `POST /knowledge/upload_files`

### RAG 对话

- `POST /chat/ask`
- `POST /chat/ask_stream`（SSE）
- `GET /chat/sessions`
- `DELETE /chat/sessions/{session_id}`

### Agent / 工作流

- `POST /agents/solve`
- `POST /agents/solve_stream`（SSE）
- `POST /agents/workflow/save`
- `GET /agents/workflow/list`
- `GET /agents/workflow/load/{name}`
- `POST /agents/workflow/stream`（SSE）

### 指标

- `GET /metrics/overview`

---

## GitHub 上传与协作

首次上传请参考：`docs/GitHub上传指南.md`

常用命令：

```bash
git init
git add .
git commit -m "chore: initial open-source release"
git remote add origin https://github.com/<your-account>/<your-repo>.git
git branch -M main
git push -u origin main
```

---

## 训练与评估

- 数据预处理：
  - `python scripts/prepare_dataset.py --input data/train/raw.json --output data/train/clean_sft.json`
- LoRA 训练模板：
  - `scripts/train_lora_qwen.sh`
- RAG 评测：
  - `python scripts/evaluate_rag.py --testset data/eval/testset.jsonl`

---

## 关键环境变量速查

完整说明见 `.env.example`，以下为常用项：

- `APP_PORT`：后端端口
- `LLM_PROVIDER` / `LLM_MODEL`：默认模型
- `OPENAI_BASE_URL` / `OPENAI_API_KEY`：模型网关配置
- `LLM_MODEL_SUPERVISOR` / `EXECUTOR` / `CHECKER` / `PLANNER`：工作流角色模型覆盖
- `EMBEDDING_MODEL` / `EMBEDDING_LOCAL_FILES_ONLY`：嵌入模型
- `CHROMA_DIR` / `CHROMA_COLLECTION`：向量库存储
- `WORKFLOW_USE_RAG`：工作流是否启用检索
- `AGENT_OUTPUT_MODE`：`orion-team` / `legacy`
- `MULTI_TENANT_ENABLED`：是否启用多租户

---

## 文档导航

- 提交/答辩主文档：`docs/智能体开发文档.md`
- 项目方法详解（含 RAG）：`docs/项目技术解析与RAG实现.md`
- GitHub 上传指南：`docs/GitHub上传指南.md`
- 贡献规范：`CONTRIBUTING.md`

---

## Roadmap

- [ ] 增加检索评估可视化面板（命中率、延迟、失败率）
- [ ] 增加统一鉴权与 API 访问控制
- [ ] 增加 Docker / Compose 一键部署
- [ ] 增加更多工作流节点模板（教育、政务、医疗）
- [ ] 增加自动化测试与 CI 工作流

---

## FAQ

### 1) 为什么回答里有时没有引用？

可能是 `score_threshold` 太高、`top_k` 太小、或者语料未命中。建议先降低阈值并确认知识库已成功入库。

### 2) 多 Agent 为什么没有分角色气泡？

检查 `.env` 中 `AGENT_OUTPUT_MODE=orion-team`，并使用 `POST /agents/solve_stream` 流式接口。

### 3) 启动后 `/health` 显示 `llm_ready=false` 怎么办？

检查 `OPENAI_BASE_URL`、`OPENAI_API_KEY`、`LLM_PROVIDER`、`LLM_MODEL` 是否配置正确。

### 4) 可以替换为本地模型吗？

可以，按 `.env.example` 配置 `LLM_PROVIDER` 与本地模型路径即可（例如 `local_qwen`）。

---

## 开源与合规说明

- 本项目依赖多项开源组件，请遵循对应许可证（见 `LICENSE` 与依赖仓库说明）。
- 演示数据请使用自有、公开许可或脱敏数据，不要上传敏感信息。
- `.env`、密钥、私有证书等已在 `.gitignore` 忽略，提交前请再次检查。
