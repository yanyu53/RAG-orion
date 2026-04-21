# 贡献指南（Contributing）

感谢你对本项目的关注。为了保证代码质量与协作效率，请在提交前阅读本指南。

## 1. 分支与提交建议

- 使用功能分支开发，例如：`feature/rag-ranking-tune`、`fix/workflow-sse-bug`。
- 提交信息建议清晰描述变更目的，例如：
  - `feat: add workflow node retry guard`
  - `fix: handle empty retrieval references in stream mode`

## 2. 本地开发流程

1. 安装后端依赖：
   - `pip install -r requirements.txt`
2. 安装前端依赖：
   - `cd frontend && npm install`
3. 启动开发环境：
   - `python run_dev.py`

## 3. 代码规范

- Python：
  - 保持函数职责单一，新增配置请统一放在 `app/config.py`。
  - 路由层尽量保持轻量，复杂逻辑放入 `app/services/`。
- Frontend：
  - 保持组件状态最小化，SSE 解析逻辑建议集中在调用层。
  - 工作流节点字段变更需同步后端 `schemas.py` 与前端保存/加载逻辑。

## 4. 提交 PR 前检查

- 后端可运行，`GET /health` 正常返回。
- 前端可构建：`cd frontend && npm run build`。
- 不要提交敏感信息（如 `.env`、API Key、私有证书）。
- 涉及接口字段调整时，请同步更新 `README.md` 与 `docs/智能体开发文档.md`。

## 5. Issue 与 PR

- Bug 请附带复现步骤、日志片段、环境信息。
- 功能 PR 请说明：
  - 改动背景（为什么要改）
  - 主要改动点
  - 测试方式与结果
