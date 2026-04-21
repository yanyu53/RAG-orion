# GitHub 上传指南（Windows / PowerShell）

本指南用于将当前项目首次上传到 GitHub，并避免把敏感文件与大体积依赖提交上去。

## 1. 上传前检查

- 已确认 `.gitignore` 生效（会忽略 `.env`、`.venv`、`frontend/node_modules`、`frontend/dist` 等）。
- 已确认仓库中不包含真实 API Key。
- 建议先执行一轮本地验证：
  - `python run_dev.py --backend-only`
  - `cd frontend && npm run build`

## 2. 初始化与提交

在项目根目录执行：

```powershell
git init
git add .
git commit -m "chore: initialize Orion Vertical RAG LoRA Lab repository"
```

## 3. 关联远程仓库并推送

1. 在 GitHub 网页创建一个新仓库（例如：`orion-vertical-rag-lora-lab`）。
2. 回到本地执行：

```powershell
git remote add origin https://github.com/<your-account>/<your-repo>.git
git branch -M main
git push -u origin main
```

## 4. 推荐仓库设置

- 在 GitHub 仓库首页启用：
  - Issues（方便缺陷跟踪）
  - Discussions（可选）
  - Pull Request（默认）
- 在 `Settings -> Branches` 中为 `main` 开启保护策略（可选）：
  - Require pull request before merging
  - Require status checks to pass

## 5. 后续协作建议

- 新需求走 feature 分支：
  - `git checkout -b feature/xxx`
- 修复问题走 fix 分支：
  - `git checkout -b fix/xxx`
- 发 PR 时使用仓库内置模板（`.github/pull_request_template.md`）。
