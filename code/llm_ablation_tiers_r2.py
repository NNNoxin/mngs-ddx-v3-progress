"""第 5 条 r2：由 llm_ablation_estimate_r2.py 产出的逐笔记受影响病例清单，算三档调用数（精确；零调用）。

公式（每条笔记一个「给 X / 不给」配对，两臂同提示版本、同模型、同温度、同解析）：
  受影响病例 aff_i = 需调模型(need_call，其余 skipped_by_design 扣除) ∧ 笔记 i 被检索进提示词 (offered)
  「给」臂调用数 = Σ_i |aff_i ∩ 评估集|
  「不给」臂：同一病例的无笔记提示词相同，故共享：调用数 = |∪_i (aff_i ∩ 评估集)|（若不共享则为 Σ_i |aff_i ∩ 评估集|，也列出）
  合计 = 「给」+「不给」；失败重试一次后的最坏次数 = 2 × 合计（每个请求都失败一次再重试，各计 1 次预算）。
  「不给」可复用已有推理：否（见 estimate.json reuse_check），扣除 0。
档位：全量两折 / 只折0 / 折0 公共样本 N（seed=42，从折0 的 offered 并集里抽 N 例；各笔记只跑落在样本内的受影响病例）。
轴 A 的 r14 笔记（N-A-a332f78db8）不在门禁 6 条内，单独一行；样本档里它的受影响病例很少，样本档对它取全部受影响病例。
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

GATE6 = ["N-E-case_neg_vs_pos", "N-R-17a358de0b", "N-R-a72db1c79c", "N-R-9d410cb0cc", "N-R-3db6dedd4b", "N-R-e34c464dd8"]
NA = "N-A-a332f78db8"


def calls(aff, eval_set, notes):
    give = {n: len(set(aff[n]) & eval_set) for n in notes}
    union = set().union(*[set(aff[n]) & eval_set for n in notes])
    g = sum(give.values())
    return {"per_note_give": give, "give_total": g, "nogive_shared": len(union), "nogive_independent": g,
            "total_shared": g + len(union), "total_independent": 2 * g,
            "worst_x2_shared": 2 * (g + len(union)), "worst_x2_independent": 4 * g}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--est", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.out.exists():
        raise SystemExit(f"拒绝覆盖 {a.out}")
    det = json.loads(a.est.read_text(encoding="utf-8"))["detail"]
    res = {}
    for key in ("offered", "task_match"):
        aff = {k: {n: set(d[key]) for n, d in det[k].items()} for k in det}
        r = {}
        for tag, folds in (("both_folds", ["0", "1"]), ("fold0_only", ["0"])):
            a_ = {n: set().union(*[{(k, s) for s in aff[k][n]} for k in folds]) for n in GATE6 + [NA]}
            ev = {(k, s) for k in folds for n in GATE6 + [NA] for s in aff[k][n]}
            r[tag] = {"gate6": calls(a_, ev, GATE6), "gate6_plus_NA": calls(a_, ev, GATE6 + [NA])}
        a0 = aff["0"]
        pool = sorted(set().union(*[a0[n] for n in GATE6]))
        for N in (15, 30, 60):
            S = set(random.Random(42).sample(pool, min(N, len(pool))))
            sub = {n: a0[n] & S for n in GATE6}
            sub_na = dict(sub); sub_na[NA] = set(a0[NA])
            ev_g = S
            ev_na = S | a0[NA]
            r[f"fold0_common_sample_N{N}"] = {"gate6": calls(sub, ev_g, GATE6),
                                              "gate6_plus_NA_full_NA": calls(sub_na, ev_na, GATE6 + [NA]),
                                              "sample_size": len(S), "pool": len(pool)}
        res[key] = r
    res["reuse_nogive_deduction"] = 0
    res["budget"] = {"cap": 3600, "used": 2515, "remaining": 1085, "item1_real_run": {"expected": 646, "p95_upper": 664, "worst": 1292}}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    def row(c): return (c["give_total"], c["nogive_shared"], c["total_shared"], c["worst_x2_shared"], c["total_independent"], c["worst_x2_independent"])
    for key in res:
        if key in ("offered", "task_match"):
            for tag, v in res[key].items():
                for g, c in v.items():
                    if isinstance(c, dict) and "give_total" in c:
                        print(key, tag, g, "give,nogive,total,worst | indep total,worst", row(c))
    # per-note table fold0 offered / task_match
    for key in ("offered", "task_match"):
        print(key, "fold0 per note", {n: len(set(det["0"][n][key])) for n in det["0"]}, "fold1", {n: len(set(det["1"][n][key])) for n in det["1"]})


if __name__ == "__main__":
    main()
