"""第 5 条 r2：确定性笔记对照（无 LLM），修复监督员指出的切点泄漏与写死回退。

相对 notes_contrast_oof_v1.py 的改动：
  1) 切点/填数按折拟合：评估折 k 的病例只用「在折 1-k 上拟合」的 r15 fills（results/skeleton_v3_r15_perfold/fold{1-k}/），
     折 0 拟合的切点只用于折 1，反之亦然；不再用全 1000 例一次性拟合的 r14 fills。
  2) 去掉 v1 L138 写死的 hi = 4.5（以及 N-E 的 lo=3.0 初值）：笔记里找不到对应 fill 就 raise，不回退。
  3) 汇报折内与合计，并给出相对 E1 的 McNemar（精确二项）与 P2 F1 bootstrap。
仍然只是确定性规则层：5/6 条轴 R 笔记记 noop（无数值切点可映射到 annotations），N-E 的标本类型规则跳过。
所以本对照不能作为「笔记是否有用」的采纳依据；采纳依据需 LLM 逐条消融（见 交付_优化5_LLM消融调用估算_r2.md）。
不调用大模型；不读测试集；不覆盖已有文件。
"""
import sys; sys.dont_write_bytecode = True  # nobyte_r1：先置标志（不碰文件系统），再装守卫；任何 v2 模块都在 install() 之后才被 import
import test_guard_v3_r3_nobyte_r1 as _guard; _guard.install(profile="v2_whitelist")
# r3 白名单守卫版：原件 notes_contrast_oof_v2.py 与 r2 守卫版均保留不改；本文件相对原件只多这 2 行并删去 from __future__ import annotations。

import argparse
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa: E402
import train_stats_skeleton as TSS  # noqa: E402
import notes_contrast_oof_v1 as V1  # noqa: E402  只复用无泄漏的辅助函数
import graded_p2_v3_2d as G  # noqa: E402  复用 paired_tests（McNemar + bootstrap）
from eval_oof import evaluate_preds, load_gold, merge_fold_preds, pred_sets, read_train_ids  # noqa: E402

FOLD_PATHS = {0: P.PHASE1_E1_FOLD0, 1: P.PHASE1_E1_FOLD1}


def need_fill(note, field_prefix, metric, role=None):
    vals = []
    for f in note.get("fills_v3") or []:
        if f.get("metric") != metric or f.get("value") is None:
            continue
        if field_prefix and not str(f.get("field", "")).startswith(field_prefix):
            continue
        if role and f.get("semantic_role") != role:
            continue
        vals.append(float(f["value"]))
    if not vals:
        raise SystemExit(f"找不到 fill：{note['note_id']} {field_prefix} {metric} {role}；不回退写死值")
    return vals


def apply_NE(pred, sid, td, note, log):
    lo = min(need_fill(note, "interaction_rules[2].if", "cand_smrn"))
    p1, p2 = pred_sets(pred)
    if p1 or p2:
        log["NE_skip_nonempty"] = log.get("NE_skip_nonempty", 0) + 1
        return pred, False
    log["NE_skip_specimen_rules"] = log.get("NE_skip_specimen_rules", 0) + 1
    changed = False
    units = td.units_by_case.get(sid) or set()
    for sp in [V1.MTBC, *sorted(V1.BRU)]:
        if sp not in units:
            continue
        smrn, nc = td.cand[(sid, sp)]
        if smrn >= lo:
            pred, did = V1.add_p2(pred, sp, f"deterministic N-E: SMRN={smrn}>={lo}（折外拟合）", "N-E-case_neg_vs_pos")
            if did:
                changed = True
                log["NE_promote"] = log.get("NE_promote", 0) + 1
                log.setdefault("NE_promote_examples", []).append({"sid": sid, "species": sp, "smrn": smrn, "nc": nc, "lo": lo})
    return pred, changed


def apply_NA(pred, sid, td, note, log, tag="N-A-a332f78db8"):
    if V1.MTBC not in (td.units_by_case.get(sid) or set()):
        return pred, False
    r = V1.ratio(td, sid, V1.MTBC)
    if r is None:
        return pred, False
    hi = need_fill(note, "", "ratio_p1", "high")[0]
    if V1.has_species(pred, V1.MTBC):
        log["NA_keep_reported"] = log.get("NA_keep_reported", 0) + 1
        return pred, False
    if r >= hi:
        pred, did = V1.add_p2(pred, V1.MTBC, f"deterministic {tag}: ratio={r:.3f}>={hi}（折外拟合）", tag)
        if did:
            log["NA_promote"] = log.get("NA_promote", 0) + 1
            log.setdefault("NA_promote_examples", []).append({"sid": sid, "ratio": r, "hi": hi})
            return pred, True
    log["NA_no_action"] = log.get("NA_no_action", 0) + 1
    return pred, False


def run_condition(name, base, ids, fold_of, td, skel, use_gate6, use_na):
    log = {"condition": name, "use_gate6": use_gate6, "use_na": use_na}
    out, n_changed = {}, 0
    for sid in ids:
        notes = skel[1 - fold_of[sid]]  # 评估折 k 用在折 1-k 上拟合的 fills
        pred = copy.deepcopy(base[sid])
        ch = False
        if use_gate6:
            pred, d = apply_NE(pred, sid, td, notes["N-E-case_neg_vs_pos"], log)
            ch = ch or d
            for nid in V1.GATE_PASS_6:
                if nid.startswith("N-R-"):
                    log["R_noop"] = log.get("R_noop", 0) + 1
        if use_na:
            pred, d = apply_NA(pred, sid, td, notes["N-A-a332f78db8"], log)
            ch = ch or d
        n_changed += int(ch)
        out[sid] = pred
    log["n_cases_changed"] = n_changed
    return out, log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, required=True)
    ap.add_argument("--skel-root", type=Path, default=P.RESULTS / "skeleton_v3_r15_perfold")
    args = ap.parse_args()
    if args.outdir.exists():
        raise SystemExit(f"拒绝覆盖：{args.outdir}")
    ids = read_train_ids()
    gold = load_gold(ids)
    base = merge_fold_preds([FOLD_PATHS[0], FOLD_PATHS[1]])
    fold_of = {s: k for k in (0, 1) for s in json.loads(FOLD_PATHS[k].read_text(encoding="utf-8"))}
    assert set(base) == set(ids) == set(fold_of)
    td = TSS.TrainData()  # 只用于读取被评病例自己的候选读数（不参与任何拟合）
    skel = {}
    for k in (0, 1):
        meta = json.loads((args.skel_root / f"fold{k}" / "meta.json").read_text(encoding="utf-8"))
        assert meta["fit_fold"] == k and meta["apply_fold"] == 1 - k
        skel[k] = V1.load_skeleton_notes(args.skel_root / f"fold{k}")
    conds, logs = {}, {}
    for name, g6, na in [("A_no_notes", False, False), ("B_gate6", True, False),
                         ("C_gate6_plus_NA", True, True), ("C_only_NA", False, True)]:
        conds[name], logs[name] = run_condition(name, base, ids, fold_of, td, skel, g6, na)
    res = {}
    for name, preds in conds.items():
        by_fold = {}
        for k in (0, 1):
            fids = [s for s in ids if fold_of[s] == k]
            by_fold[f"fold{k}"] = V1.pack_metrics(evaluate_preds(preds, gold, fids))
        res[name] = {"all": V1.pack_metrics(evaluate_preds(preds, gold, ids)), **by_fold}
    tests = {}
    for name in ("B_gate6", "C_gate6_plus_NA", "C_only_NA"):
        tests[name] = {"all": G.paired_tests(conds["A_no_notes"], conds[name], gold, ids)}
        for k in (0, 1):
            fids = [s for s in ids if fold_of[s] == k]
            tests[name][f"fold{k}"] = G.paired_tests(conds["A_no_notes"], conds[name], gold, fids)
    cut = {f"fit_fold{k}_apply_fold{1-k}": {
        "N-A-a332f78db8_hi_ratio": need_fill(skel[k]["N-A-a332f78db8"], "", "ratio_p1", "high")[0],
        "N-E_lo_cand_smrn": min(need_fill(skel[k]["N-E-case_neg_vs_pos"], "interaction_rules[2].if", "cand_smrn"))}
        for k in (0, 1)}
    summary = {
        "split": "train_oof_2fold", "api_calls": 0, "test_split_read": False,
        "cutpoints_used": cut,
        "fold_sizes": {"fold0": sum(1 for s in ids if fold_of[s] == 0), "fold1": sum(1 for s in ids if fold_of[s] == 1)},
        "leak_fix": "评折k只用折(1-k)拟合的 r15 fills；无写死 hi=4.5 / lo=3.0 回退",
        "logs": {k: {kk: vv for kk, vv in v.items()} for k, v in logs.items()},
        "metrics": res, "paired_vs_E1": tests,
        "caveat": "确定性层：5/6 条轴 R 笔记 noop；N-E 标本类型规则跳过；不能作为笔记采纳依据",
    }
    args.outdir.mkdir(parents=True)
    (args.outdir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    for k, v in conds.items():
        (args.outdir / f"preds_{k}.json").write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
    short = {n: {"all": {m: {kk: res[n]["all"][m][kk] for kk in ("case_4class_num", "exact_num", "P2_f1")} for m in ("strict",)}} for n in res}
    print(json.dumps({"cutpoints": cut, "short": short,
                      "changed": {k: v.get("n_cases_changed") for k, v in logs.items()},
                      "NA_promote_examples": logs["C_gate6_plus_NA"].get("NA_promote_examples"),
                      "NE_promote": logs["B_gate6"].get("NE_promote"),
                      "mcnemar_C_all_strict": tests["C_gate6_plus_NA"]["all"]["strict"]["case_4class"],
                      "mcnemar_C_all_strict_exact": tests["C_gate6_plus_NA"]["all"]["strict"]["exact_report"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
