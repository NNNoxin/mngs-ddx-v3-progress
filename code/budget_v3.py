"""v3 预算与停止线（新文件；不改 v2 的 DDx_v2_实验/code/budget.py，也不 import 它）。

- CALL_BUDGET = 3600（总上限，与 v2 一致）；STOP_LINE = 3320（= 3600 − 测试集终评最坏预留 280，Coco 定）。
- 有效上限 EFFECTIVE_LIMIT = min(CALL_BUDGET, STOP_LINE) = 3320。
- 计数来源：调用方传入当前累计用量（不读取 v2 的 results/api_budget.json）。
- charge()：若 当前累计 + n > 有效上限，抛 BudgetStopLine，不计数；否则计数。
- 到线即停，调用方须把停止记录写入 <outdir>/budget_stop.json（字段见交付文）。
本模块不调用大模型、不读 key。
"""
from __future__ import annotations

import threading

CALL_BUDGET = 3600
STOP_LINE = 3320
FINAL_EVAL_RESERVE_WORST = 280
EFFECTIVE_LIMIT = min(CALL_BUDGET, STOP_LINE)


class BudgetStopLine(RuntimeError):
    pass


class BudgetV3:
    def __init__(self, used: int, call_budget: int = CALL_BUDGET, stop_line: int = STOP_LINE):
        self.used = int(used)
        self.limit = min(int(call_budget), int(stop_line))
        self._lock = threading.Lock()

    def charge(self, n: int = 1) -> int:
        with self._lock:
            if self.used + n > self.limit:
                raise BudgetStopLine(f"budget {self.used}+{n} > effective limit {self.limit} (stop line)")
            self.used += n
            return self.used

    def remaining_to_stop_line(self) -> int:
        return max(0, self.limit - self.used)
