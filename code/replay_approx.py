"""D：预测层面近似重放评估。

局限（必须写清）：
- phase2_with_notes 的 raw_llm / preds 是在「看到当时采纳笔记」条件下生成的；
  离线无法还原「若没给被门禁拒绝的笔记，大模型会怎么答」。
- 可做的近似：统计这些预测的 trace.used_note_ids / offered_note_ids 中，
  有多少引用了将被门禁拒绝的笔记；以及若仅看「完全未引用拒纳笔记」的子集病例，
  其与 E1 OOF 的差异（描述性，不是因果效应）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import paths_v3 as P

# local imports
from eval_oof import evaluate_preds, load_gold, merge_fold_preds, read_train_ids


def main():
    P.REPLAY_DIR.mkdir(parents=True, exist_ok=True)
    gate_sum = json.loads((P.GATE_DIR / "gate_summary.json").read_text(encoding="utf-8"))
    rejected = set(gate_sum["accepted11"]["reject_ids"])

    preds_path = P.V2_RESULTS / "phase2_with_notes" / "preds_rep0.json"
    if not preds_path.exists():
        out = {
            "can_replay_reliably": False,
            "reason": "missing phase2_with_notes preds",
            "api_estimate_for_opt5": None,
        }
        (P.REPLAY_DIR / "replay_report.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return

    preds = json.loads(preds_path.read_text(encoding="utf-8"))
    train_ids = read_train_ids()
    ids = [i for i in train_ids if i in preds]
    cite_reject = []
    no_reject_cite = []
    for sid in ids:
        tr = (preds[sid].get("trace") or {})
        offered = set(tr.get("offered_note_ids") or [])
        used = set(tr.get("used_note_ids") or [])
        hit = (offered | used) & rejected
        rec = {
            "id": sid,
            "offered_rejected": sorted(offered & rejected),
            "used_rejected": sorted(used & rejected),
        }
        if hit:
            cite_reject.append(rec)
        else:
            no_reject_cite.append(sid)

    e1 = merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    gold = load_gold(train_ids)

    metrics_all = evaluate_preds(preds, gold, ids)
    metrics_clean_subset = evaluate_preds(preds, gold, no_reject_cite) if no_reject_cite else None
    metrics_e1_same = evaluate_preds(e1, gold, ids)
    metrics_e1_clean = evaluate_preds(e1, gold, no_reject_cite) if no_reject_cite else None

    estimate = {
        "method": "第5条对照：每条候选笔记在折外子集上各跑「给/不给」两条件",
        "assumptions": "每条笔记评估 50 例 × 2 条件；若只评 gate 通过后的候选；可复用同一批病例降低次数",
        "per_note_calls": 100,
        "if_all_80_notes": 8000,
        "if_18_priority_notes_30cases_x2": 18 * 60,
        "recommended_design": (
            "门禁后对优先轴（E/A/C）约 18 条做 30 例×2 对照 = 1080 次，接近剩余预算 1085；"
            "或共享 40 例、一次请求带/不带笔记的配对设计需改 prompt 协议"
        ),
        "remaining_budget": "1085 (3600-2515)",
    }

    out = {
        "can_replay_reliably": False,
        "limitation": (
            "离线 raw_llm 无法还原「未提供某条笔记」时的模型输出；"
            "只能统计拒纳笔记被引用的频率，并对「未引用拒纳笔记」的病例子集做描述性指标对比。"
            "该对比不是因果效应，不能当作第3/4条带来的预测提升。"
        ),
        "rejected_note_ids_from_accepted11": sorted(rejected),
        "phase2_with_notes_n_preds": len(ids),
        "n_cases_citing_rejected": len(cite_reject),
        "n_cases_not_citing_rejected": len(no_reject_cite),
        "cite_examples": cite_reject[:15],
        "metrics_phase2_subset_alias_4class": metrics_all["alias"]["case_4class"]["accuracy"],
        "metrics_e1_same_subset_alias_4class": metrics_e1_same["alias"]["case_4class"]["accuracy"],
        "metrics_phase2_clean_subset_alias_4class": (
            metrics_clean_subset["alias"]["case_4class"]["accuracy"] if metrics_clean_subset else None
        ),
        "metrics_e1_clean_subset_alias_4class": (
            metrics_e1_clean["alias"]["case_4class"]["accuracy"] if metrics_e1_clean else None
        ),
        "full_metrics_phase2_subset": metrics_all,
        "api_estimate_for_opt5_ab_test": estimate,
        "api_calls_this_script": 0,
    }
    (P.REPLAY_DIR / "replay_report.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    slim = {k: out[k] for k in out if k not in ("full_metrics_phase2_subset", "cite_examples")}
    slim["cite_examples_n"] = len(cite_reject)
    print(json.dumps(slim, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
