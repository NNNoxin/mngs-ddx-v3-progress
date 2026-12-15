"""v3 累计 API 调用账本（r3e 新增）。

为什么需要：budget_v3.BudgetV3 只在进程内计数、不持久化；真跑中断或分多次跑时，下一次的 --budget-used-start 无处可查。
本模块把「每一次 client.chat 调用」追加写成一行 jsonl，并在每次运行结束（正常结束、触发停止线、异常退出）时写一份汇总 json。

约束：
- 只写调用方给定的路径（v3 目录内）；绝不读写 DDx_v2_实验/ 下任何文件；不调用大模型；不读 key。
- 追加写、每行 flush+fsync；不删除、不覆盖已有账本行；汇总文件每次运行单独新建（文件名含 run_id）。
- 一行 = 一次 chat() 调用（在转发给真 client 之前写入，所以即便 chat 抛异常或进程被杀，该次调用也已计入，宁多计不少计）。
  注意：账本按 chat() 次数计数；llm_client 内部对 5xx/429 的传输层重试不在本账本内（与 budget_v3.charge 同口径），真实服务端用量可能略高。

行字段：ts, run_id, arm, fold, sid, attempt, run_seq（本次运行第几次）, budget_used_start（本次运行起始累计）, cum_used（= budget_used_start + run_seq）。
下一次真跑的 --budget-used-start 来源：本账本所有行 cum_used 的最大值，用
  python -B code/api_ledger_v3.py --ledger <账本路径> --print-next-start
读出（账本为空/不存在时拒绝输出，须由用户给出）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S%z")


def read_lines(path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError as e:  # 账本损坏不静默跳过
            raise ValueError(f"账本 {p} 第 {i} 行不是合法 JSON：{e}") from e
    return out


def max_cum_used(path):
    """账本里记录的最大累计用量；账本不存在或无行时返回 None。"""
    rows = read_lines(path)
    vals = [int(r["cum_used"]) for r in rows if "cum_used" in r]
    return max(vals) if vals else None


class LedgerClient:
    """包在真/假 client 外面：每次 chat() 先追加一行账本，再转发。线程安全。"""

    def __init__(self, inner, ledger_path, run_id: str, arm: str, budget_used_start: int, fold_of: dict | None = None):
        self.inner = inner
        self.path = Path(ledger_path)
        self.run_id = run_id
        self.arm = arm
        self.start = int(budget_used_start)
        self.fold_of = fold_of or {}
        self.n = 0
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def chat(self, messages, **kw):
        meta = kw.get("meta") or {}
        sid = meta.get("sid")
        with self._lock:
            self.n += 1
            rec = {"ts": _now(), "run_id": self.run_id, "arm": self.arm, "fold": self.fold_of.get(sid),
                   "sid": sid, "attempt": meta.get("attempt"), "run_seq": self.n,
                   "budget_used_start": self.start, "cum_used": self.start + self.n}
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
        return self.inner.chat(messages, **kw)

    def __getattr__(self, name):  # calls 等属性透传给内层 client
        return getattr(self.inner, name)


def write_run_summary(summary_dir, ledger_path, run_id, arm, mode, start, budget_used_final, stopped, ended_by,
                      stop_events_n, stop_line):
    """每次运行结束写一份汇总（新建文件，不覆盖）。返回汇总 dict。"""
    rows = [r for r in read_lines(ledger_path) if r.get("run_id") == run_id]
    n = len(rows)
    last = max((int(r["cum_used"]) for r in rows), default=int(start))
    seqs_ok = [r["run_seq"] for r in rows] == list(range(1, n + 1)) or sorted(r["run_seq"] for r in rows) == list(range(1, n + 1))
    s = {"run_id": run_id, "arm": arm, "mode": mode, "written_at": _now(),
         "ledger_path": str(ledger_path),
         "ledger_sha256_at_write": hashlib.sha256(Path(ledger_path).read_bytes()).hexdigest() if Path(ledger_path).exists() else None,
         "budget_used_start": int(start), "stop_line": stop_line,
         "n_chat_calls_in_ledger_this_run": n, "final_cum_used_from_ledger": last,
         "budget_used_final_in_process": budget_used_final,
         "ledger_equals_budget_counter": (last == budget_used_final),
         "run_seq_contiguous_1_to_n": seqs_ok,
         "stopped_at_stop_line": bool(stopped), "stop_events": stop_events_n, "ended_by": ended_by,
         "next_budget_used_start": last,
         "note": "next_budget_used_start = 本次运行结束时的累计用量；多次运行请取账本全部行 cum_used 的最大值（--print-next-start）。"}
    p = Path(summary_dir) / f"api_ledger_v3_summary_{run_id}.json"
    if p.exists():
        raise FileExistsError(p)
    p.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    return s


def main():
    ap = argparse.ArgumentParser(description="读取 v3 累计账本，给出下一次真跑的 --budget-used-start")
    ap.add_argument("--ledger", type=Path, required=True)
    ap.add_argument("--print-next-start", action="store_true")
    a = ap.parse_args()
    m = max_cum_used(a.ledger)
    if m is None:
        print(f"[LEDGER_EMPTY] {a.ledger} 不存在或没有记录；没有可用的起始累计用量，须由用户确认后手工给出 --budget-used-start", file=sys.stderr)
        sys.exit(4)
    print(m)


if __name__ == "__main__":
    main()
