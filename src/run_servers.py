# -*- coding: utf-8 -*-
"""
统一启动脚本：同时启动 web_api 和 admin_api
运行：python src/run_servers.py
"""
import subprocess
import sys
import os
import time


def run_servers():
    """同时启动两个 FastAPI 服务"""
    # 获取项目根目录
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.chdir(project_root)

    # 启动前先尝试修复 / 预热 Chroma collection，尽量在首轮检索前恢复可用性
    try:
        from vector_retrieval import ensure_stage_collections
        repaired = ensure_stage_collections()
        print(f"[启动预检] Chroma collection 预修复完成: {repaired}")
    except Exception as exc:
        print(f"[启动预检] Chroma collection 预修复失败: {exc}")

    print("=" * 60)
    print("启动医学心理治疗智能体后端服务")
    print("=" * 60)
    print("启动 web_api (患者端) - 端口 8000...")
    print("启动 admin_api (管理端) - 端口 8001...")
    print("=" * 60)

    # 启动 web_api
    reload_args = []
    if str(os.environ.get('MPA_DEV', '')).lower() in ('1', 'true', 'yes'):
        reload_args = ["--reload", "--reload-dir", "src"]

    web_cmd = [sys.executable, "-m", "uvicorn", "src.web_api:app", "--host", "0.0.0.0", "--port", "8000", *reload_args]
    web_process = subprocess.Popen(web_cmd)

    # 稍微延迟后启动 admin_api
    time.sleep(2)

    admin_cmd = [sys.executable, "-m", "uvicorn", "src.admin_api:app", "--host", "0.0.0.0", "--port", "8001", *reload_args]
    admin_process = subprocess.Popen(admin_cmd)

    print("\n✓ 两个服务已启动")
    print("  - 患者端 API: http://0.0.0.0:8000")
    print("  - 管理端 API: http://0.0.0.0:8001")
    print("\n按 Ctrl+C 停止所有服务\n")

    try:
        # 等待两个进程
        web_process.wait()
        admin_process.wait()
    except KeyboardInterrupt:
        print("\n\n正在停止服务...")
        web_process.terminate()
        admin_process.terminate()
        try:
            web_process.wait(timeout=5)
            admin_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            web_process.kill()
            admin_process.kill()
        print("✓ 服务已停止")
        sys.exit(0)


if __name__ == '__main__':
    run_servers()

