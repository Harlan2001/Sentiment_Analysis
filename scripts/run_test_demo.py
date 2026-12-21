"""Read-only local demo; closing its PowerShell also closes both services."""
from __future__ import annotations

import argparse
import errno
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def validate_target(database, host, port, expected_uuid):
    if database != "Sentiment_analysis_test" or not database.endswith("_test"):
        raise ValueError("演示只允许Sentiment_analysis_test")
    if host != "10.253.50.134" or port != 3306 or expected_uuid != "7f678dcf-c5dd-11ec-9b10-0242ac110002":
        raise ValueError("主机、端口或环境身份与已核验大前台测试环境不符")


def configure():
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    database = os.environ.get("MYSQL_TEST_DATABASE", "")
    host = os.environ.get("MYSQL_HOST", "")
    port = int(os.environ.get("MYSQL_PORT", "3306"))
    expected_uuid = "7f678dcf-c5dd-11ec-9b10-0242ac110002"
    validate_target(database, host, port, expected_uuid)
    os.environ.update({
        "MYSQL_DATABASE": database, "AUTH_ENABLED": "false", "AUTH_PHONE_LOGIN": "false",
        "P8_EXTERNAL_LLM_APPROVED": "false", "P8_DREAM_STRATEGY_APPROVED": "false",
        "P7_PAID_EXECUTION_APPROVAL_REFERENCE": "", "LLM_API_KEY": "disabled-local-demo",
        "LLM_BASE_URL": "http://127.0.0.1:9/v1", "OUTBOUND_PROXY_ENABLED": "false",
        "MARKET_VALIDATION_SNAPSHOT_KEY": "management-four-assets-20261218",
        "LOG_DIR": str(ROOT / ".codex_tmp/live_demo/logs"),
    })
    import pymysql
    original = pymysql.connect

    def guarded(*args, **kwargs):
        if args or (kwargs.get("database") or kwargs.get("db")) != database:
            raise RuntimeError("演示拒绝连接非目标测试库")
        if kwargs.get("host") != host or int(kwargs.get("port", 3306)) != port:
            raise RuntimeError("演示拒绝其他数据库端点")
        kwargs["init_command"] = "SET SESSION TRANSACTION READ ONLY"
        conn = original(**kwargs)
        with conn.cursor(pymysql.cursors.Cursor) as cursor:
            cursor.execute("SELECT DATABASE(),@@server_uuid,@@session.transaction_read_only")
            identity = cursor.fetchone()
        if identity != (database, expected_uuid, 1):
            conn.close()
            raise RuntimeError("实际演示会话身份或只读状态不符")
        return conn

    pymysql.connect = guarded
    from backend.common.database import DatabaseConfig, get_repo_connection, init_database
    from backend.config.config import MYSQL_CONFIG
    init_database(DatabaseConfig(**MYSQL_CONFIG), max_connections=3)
    with get_repo_connection() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT DATABASE() AS db,@@server_uuid AS uuid,@@session.transaction_read_only AS ro")
        return cursor.fetchone()


def require_free(port):
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE and getattr(exc, "winerror", None) != 10048:
            raise
        raise RuntimeError(
            f"演示端口 {port} 已被占用，本次未启动任何服务。\n"
            "如果已有本项目的演示正在运行，可打开 http://127.0.0.1:5180/info。\n"
            "如需重启，请先关闭原演示 PowerShell 窗口，再运行 ./start-demo.ps1。\n"
            "若找不到原终端，可用 PowerShell 查看占用者：\n"
            f"Get-NetTCPConnection -State Listen -LocalPort {port} | "
            "Select-Object LocalPort,OwningProcess\n"
            "确认进程身份后再处理；不要直接结束未知进程。"
        ) from None


def _windows_environment(name):
    if os.name != "nt":
        return None
    import winreg

    for hive, location in (
        (winreg.HKEY_CURRENT_USER, "Environment"),
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
    ):
        try:
            with winreg.OpenKey(hive, location) as key:
                value, _ = winreg.QueryValueEx(key, name)
            if isinstance(value, str) and value:
                return os.path.expandvars(value)
        except OSError:
            continue
    return None


def _node_candidates():
    if os.name != "nt":
        return []
    nvm_link = os.environ.get("NVM_SYMLINK") or _windows_environment("NVM_SYMLINK")
    folders = [nvm_link, r"C:\nvm4w\nodejs"]
    program_files = os.environ.get("ProgramFiles")
    if program_files:
        folders.append(str(Path(program_files) / "nodejs"))
    return [Path(folder) / "node.exe" for folder in folders if folder]


def find_node():
    available = shutil.which("node")
    if available:
        return str(Path(available).resolve())
    for candidate in _node_candidates():
        if candidate.is_file():
            return str(candidate.resolve())
    raise RuntimeError("未找到已安装的Node.js：已检查PATH、NVM配置和常见安装目录")


def main():
    parser = argparse.ArgumentParser(description="只读测试库展示；不启动全局任务或LLM")
    parser.add_argument("--backend-only", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--owner-pid", type=int, default=os.getppid(), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not args.check and not args.backend_only:
        for port in (8013, 5180):
            require_free(port)
        from scripts.demo_process_lifetime import bind_to_parent_terminal

        bind_to_parent_terminal(args.owner_pid)
    out = ROOT / ".codex_tmp/live_demo"
    out.mkdir(parents=True, exist_ok=True)
    identity = configure()
    print(json.dumps({"test_demo": True, "identity": identity, "production_writes": 0,
                      "paid_calls_on_start": 0, "lifespan": "off"}), flush=True)
    if args.check:
        return
    if args.backend_only:
        import uvicorn
        from starlette.responses import JSONResponse

        from backend.app import app
        from backend.common.http_runtime import server_keepalive_seconds
        from backend.common.request_trace import DiagnosticH11Protocol
        from backend.repositories.project_management_repository import ProjectManagementRepository
        app.state.repository = ProjectManagementRepository.from_environment()

        async def read_only(scope, receive, send):
            if scope["type"] == "http" and scope["method"] not in {"GET", "HEAD", "OPTIONS"}:
                return await JSONResponse({"detail": "本机测试展示为只读，未执行该操作"}, status_code=405)(scope, receive, send)
            return await app(scope, receive, send)

        (out / "backend.json").write_text(json.dumps({"pid": os.getpid(), "identity": identity}), encoding="utf8")
        uvicorn.run(read_only, host="127.0.0.1", port=8013, lifespan="off", access_log=False,
                    timeout_keep_alive=server_keepalive_seconds(), http=DiagnosticH11Protocol)
        return
    node = find_node()
    if not (ROOT / "frontend/node_modules/vite/bin/vite.js").is_file():
        raise RuntimeError("缺少frontend依赖，请在frontend目录执行npm install")
    # Current process and children only; do not change the user's system PATH.
    os.environ["PATH"] = str(Path(node).parent) + os.pathsep + os.environ.get("PATH", "")
    children = []
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        with (out / "backend.log").open("w", encoding="utf8") as backend_log, (out / "frontend.log").open("w", encoding="utf8") as frontend_log:
            children.append(subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--backend-only"],
                cwd=ROOT, stdout=backend_log, stderr=subprocess.STDOUT, creationflags=creationflags))
            vite_config = out / "vite.config.mts"
            vite_config.write_text(
                "import base from '../../frontend/vite.config'\n"
                "import {fileURLToPath} from 'node:url'\n"
                "export default {...base,root:fileURLToPath(new URL('../../frontend',import.meta.url)),"
                "server:{host:'127.0.0.1',port:5180,strictPort:true,proxy:"
                "{'/sapi':{target:'http://127.0.0.1:8013',changeOrigin:true}}}}\n",
                encoding="utf8",
            )
            children.append(subprocess.Popen([node, "node_modules/vite/bin/vite.js", "--config", str(vite_config)],
                cwd=ROOT / "frontend", stdout=frontend_log, stderr=subprocess.STDOUT, creationflags=creationflags))
            for _ in range(120):
                if any(child.poll() is not None for child in children):
                    raise RuntimeError("展示服务退出，请查看.codex_tmp/live_demo日志")
                try:
                    with urllib.request.urlopen("http://127.0.0.1:8013/health", timeout=1), urllib.request.urlopen("http://127.0.0.1:5180/info", timeout=1):
                        break
                except OSError:
                    time.sleep(0.5)
            else:
                raise RuntimeError("展示服务未就绪")
            print("展示地址 http://127.0.0.1:5180/info\n新闻入口 http://127.0.0.1:5180/market\n只读测试库；关闭本演示 PowerShell 窗口即可停止前后端。", flush=True)
            if not args.no_browser:
                webbrowser.open("http://127.0.0.1:5180/info")
            while all(child.poll() is None for child in children):
                time.sleep(0.5)
    except KeyboardInterrupt:
        print("正在关闭本次展示进程。", flush=True)
    finally:
        for child in children:
            if child.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(child.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                else:
                    child.terminate()
        for child in children:
            child.wait(timeout=10)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
