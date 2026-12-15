"""核对账本：行数、run_seq 连续、cum_used = start + run_seq、与汇总 json / 进程内计数 / call_log 条数一致。只读 v3 目录内文件。
用法：python -B code/verify_ledger_r3e.py <账本.jsonl> <汇总.json> [<run 目录>]
"""
import json
import sys
from pathlib import Path

led, summ = Path(sys.argv[1]), Path(sys.argv[2])
rows = [json.loads(l) for l in led.read_text(encoding="utf-8").splitlines() if l.strip()]
s = json.loads(summ.read_text(encoding="utf-8"))
mine = [r for r in rows if r["run_id"] == s["run_id"]]
start = s["budget_used_start"]
chk = {
    "n_lines_this_run": len(mine),
    "run_seq_1_to_n": sorted(r["run_seq"] for r in mine) == list(range(1, len(mine) + 1)),
    "cum_equals_start_plus_seq": all(r["cum_used"] == start + r["run_seq"] for r in mine),
    "final_cum_from_ledger": max((r["cum_used"] for r in mine), default=start),
    "summary_final_cum": s["final_cum_used_from_ledger"],
    "process_counter": s["budget_used_final_in_process"],
    "ledger_summary_process_all_equal": max((r["cum_used"] for r in mine), default=start) == s["final_cum_used_from_ledger"] == s["budget_used_final_in_process"],
    "stopped": s["stopped_at_stop_line"], "ended_by": s["ended_by"],
    "no_cum_above_stop_line": all(r["cum_used"] <= s["stop_line"] for r in mine),
}
if len(sys.argv) > 3:
    d = Path(sys.argv[3])
    prs = {}
    for f in sorted(d.glob("fold*/preds.json")):
        prs[f.parent.name] = sum(1 for p in json.loads(f.read_text(encoding="utf-8")).values() if p.get("llm_status") not in ("skipped_by_design", "not_run_budget"))
    chk["cases_with_llm_status_not_skipped_per_fold"] = prs
print(json.dumps(chk, ensure_ascii=False, indent=1))
sys.exit(0 if chk["run_seq_1_to_n"] and chk["cum_equals_start_plus_seq"] and chk["ledger_summary_process_all_equal"] and chk["no_cum_above_stop_line"] else 1)
