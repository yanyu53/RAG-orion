#!/usr/bin/env python3
"""
一键启动后端（FastAPI / uvicorn）与前端（Vite dev）。

用法（在项目根目录）:
    python run_dev.py
    python run_dev.py --no-reload          # 后端不启用 --reload
    python run_dev.py --backend-only
    python run_dev.py --frontend-only

依赖: 已 pip install -r requirements.txt；frontend 已 npm install。
Ctrl+C 会尝试结束两个子进程。

若当前不是用项目 .venv 里的 Python 运行本脚本，会自动改用 ROOT/.venv 下的解释器启动 uvicorn（存在时）。
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
ENV_FILE = ROOT / ".env"
VENV_DIR = ROOT / ".venv"


def _resolve_backend_python() -> str:
    """
    优先使用项目 .venv：若当前 sys.executable 已在 .venv 内则沿用；
    否则若存在 .venv/Scripts/python.exe（Windows）或 .venv/bin/python（Unix）则用之；
    否则退回 sys.executable。
    """
    try:
        venv_resolved = VENV_DIR.resolve()
        cur = Path(sys.executable).resolve()
        if venv_resolved in cur.parents:
            return str(cur)
    except (OSError, ValueError):
        pass

    if sys.platform == "win32":
        candidate = VENV_DIR / "Scripts" / "python.exe"
    else:
        candidate = VENV_DIR / "bin" / "python"
        if not candidate.is_file():
            candidate = VENV_DIR / "bin" / "python3"
    if candidate.is_file():
        return str(candidate.resolve())
    return sys.executable


def _parse_app_port() -> int:
    if not ENV_FILE.is_file():
        return 8090
    try:
        text = ENV_FILE.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 8090
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.upper().startswith("APP_PORT="):
            try:
                return int(line.split("=", 1)[1].strip())
            except ValueError:
                break
    return 8090


def _which_npm() -> str | None:
    npm = shutil.which("npm")
    if npm:
        return npm
    if sys.platform == "win32":
        return shutil.which("npm.cmd")
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="启动 Orion 后端 + 前端开发服务")
    parser.add_argument("--no-reload", action="store_true", help="后端关闭 uvicorn --reload")
    parser.add_argument("--backend-only", action="store_true", help="只启动后端")
    parser.add_argument("--frontend-only", action="store_true", help="只启动前端")
    args = parser.parse_args()

    if args.backend_only and args.frontend_only:
        print("不能同时指定 --backend-only 与 --frontend-only", file=sys.stderr)
        sys.exit(2)

    os.chdir(ROOT)
    port = _parse_app_port()
    procs: list[subprocess.Popen] = []

    def cleanup() -> None:
        for p in procs:
            if p.poll() is not None:
                continue
            try:
                p.terminate()
            except OSError:
                pass
        deadline = time.monotonic() + 8.0
        for p in procs:
            if p.poll() is not None:
                continue
            remaining = max(0, deadline - time.monotonic())
            try:
                p.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                try:
                    p.kill()
                except OSError:
                    pass

    def on_signal(_sig: int, _frame: object) -> None:
        cleanup()
        sys.exit(130)

    if hasattr(signal, "SIGINT"):
        signal.signal(signal.SIGINT, on_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, on_signal)

    if not args.frontend_only:
        backend_py = _resolve_backend_python()
        if backend_py != sys.executable:
            print(f"[run_dev] 当前解释器非项目 .venv，后端改用: {backend_py}")
        cmd = [
            backend_py,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ]
        if not args.no_reload:
            cmd.append("--reload")
        print(f"[run_dev] 后端: {' '.join(cmd)}")
        print(f"[run_dev] API: http://127.0.0.1:{port}/docs")
        p_be = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            env=os.environ.copy(),
        )
        procs.append(p_be)

    if not args.backend_only:
        if not FRONTEND.is_dir():
            print(f"[run_dev] 未找到 frontend 目录: {FRONTEND}", file=sys.stderr)
            cleanup()
            sys.exit(1)
        npm = _which_npm()
        if not npm:
            print("[run_dev] 未找到 npm，请先安装 Node.js 并将 npm 加入 PATH", file=sys.stderr)
            cleanup()
            sys.exit(1)
        print(f"[run_dev] 前端: npm run dev （目录 {FRONTEND}）")
        print("[run_dev] 页面: http://127.0.0.1:5173")
        p_fe = subprocess.Popen(
            [npm, "run", "dev"],
            cwd=str(FRONTEND),
            env=os.environ.copy(),
            shell=False,
        )
        procs.append(p_fe)

    try:
        while True:
            time.sleep(0.5)
            for p in procs:
                code = p.poll()
                if code is not None and code != 0:
                    print(f"[run_dev] 子进程已退出 (code={code})，正在停止其余进程…", file=sys.stderr)
                    cleanup()
                    sys.exit(code if code is not None else 1)
    except KeyboardInterrupt:
        on_signal(signal.SIGINT, None)


if __name__ == "__main__":
    main()
