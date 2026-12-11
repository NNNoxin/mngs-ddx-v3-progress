"""一键跑 A 评测底座 + B 门禁 + C 骨架 + D 近似重放。不调用大模型。"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = "/workspace/mngs-takeover/.venv/bin/python"


def run(script: str):
    print("=" * 60, script, flush=True)
    subprocess.check_call([PY, "-B", str(ROOT / script)], cwd=str(ROOT))


def main():
    run("eval_oof.py")
    run("fact_gate.py")
    run("stats_skeleton.py")
    run("replay_approx.py")
    print("ALL_DONE", flush=True)


if __name__ == "__main__":
    main()
