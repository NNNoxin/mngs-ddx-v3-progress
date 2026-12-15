"""第 1 条：按调用记录区分「按设计跳过」和「已调用但解析失败」。

不调用大模型。不把 gray=0 且 B=0 当成跳过：已调用的病例里也有这种组合，只要 axis E 被询问。
分类只看该病例是否出现在调用记录里，以及预测摘要是否写成解析失败。

历史 v2 的 17 例 CDAv2_PARSE_FAIL 没有调用记录。它们是路由进了预测函数，但函数内部
因为没有灰区、没有 B 配对、也没有询问轴 E/R，所以没有发出请求。旧代码把空回答一律写成
PARSE_FAIL，看起来像解析失败并静默沿用 E1。
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT.parent / "DDx_v2_实验"


def safe_write(path: Path, text: str) -> None:
    if path.exists():
        raise SystemExit(f"拒绝覆盖已有文件：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def load_called_sids(path: Path) -> set[str]:
    sids = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        sid = (row.get("meta") or {}).get("sid")
        if sid:
            sids.add(sid)
    return sids


def classify(pred: dict, called: bool) -> str:
    summary = str(pred.get("summary", ""))
    labeled_fail = "PARSE_FAIL" in summary
    if called and labeled_fail:
        return "called_but_parse_failed"
    if called:
        return "called_and_parsed"
    if summary.startswith("E1"):
        return "skipped_by_design_before_call"
    if labeled_fail:
        return "skipped_by_design_inside_predict"
    return "not_called_other"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--preds", default=str(V2 / "results" / "E3v2" / "preds.json"))
    ap.add_argument("--calls", default=str(V2 / "raw_llm" / "E3v2" / "llm_calls.jsonl"))
    args = ap.parse_args()
    outdir = Path(args.outdir)
    if not outdir.is_absolute():
        outdir = ROOT / outdir
    if outdir.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{outdir}")

    preds = json.loads(Path(args.preds).read_text(encoding="utf-8"))
    called = load_called_sids(Path(args.calls))
    rows = []
    for sid, pred in preds.items():
        status = classify(pred, sid in called)
        trace = pred.get("trace") or {}
        rows.append({
            "study_id": sid,
            "status": status,
            "in_call_log": sid in called,
            "summary": pred.get("summary"),
            "n_gray": len(trace.get("gray") or []),
            "n_B": len(trace.get("B") or []),
            "axis_E": trace.get("E"),
            "axis_R": trace.get("R"),
            "llm_ok": trace.get("llm_ok"),
        })
    counts = Counter(r["status"] for r in rows)
    summary = {
        "n_cases": len(rows),
        "n_call_log_sids": len(called),
        "counts": dict(counts),
        "skipped_by_design": counts["skipped_by_design_before_call"] + counts["skipped_by_design_inside_predict"],
        "called_but_parse_failed": counts["called_but_parse_failed"],
        "rule": "是否调用只看 llm_calls.jsonl 的 meta.sid，不看 gray 或 B 是否为 0",
        "api_calls": 0,
        "note": "本脚本只核对已保存的 v2 调用记录和预测摘要，不重新评测测试集指标，不调用大模型。",
    }
    outdir.mkdir(parents=True)
    safe_write(outdir / "parse_status_cases.json", json.dumps(rows, ensure_ascii=False, indent=2))
    safe_write(outdir / "parse_status_summary.json", json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
