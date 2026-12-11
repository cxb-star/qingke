"""逐文件跑 pytest 并带超时，用于定位卡住的文件（开发辅助，不被 pytest 收集）。"""
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
env = dict(os.environ, PYTEST_CURRENT_TEST="1", REDIS_URL="")

files = sorted(p for p in (ROOT / "tests").glob("test_*.py"))
summary = []
for f in files:
    try:
        r = subprocess.run(
            [sys.executable, "-B", "-m", "pytest", str(f), "-q", "-p", "no:cacheprovider"],
            cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=100,
        )
        tail = [ln for ln in r.stdout.strip().splitlines() if ln.strip()][-1:] or ["?"]
        summary.append((f.name, "ok" if r.returncode == 0 else "FAIL", tail[0][:90]))
    except subprocess.TimeoutExpired:
        summary.append((f.name, "TIMEOUT", ">100s"))

for name, status, line in summary:
    print(f"{status:8} {name:42} {line}")
