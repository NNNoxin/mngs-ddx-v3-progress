"""第 5 条：笔记采纳标准改为训练集折外对照（无 LLM / 确定性规则层）。

条件：
  A  不用笔记 = 复用 E1 两折折外预测
  B  用笔记   = A + 门禁 v2 通过的原采纳 6 条笔记中「可执行数值规则」（r13 骨架填数）
  C  用笔记+结核轴A修订 = B + N-A-a332f78db8 的 r14（已去 CRP）可执行规则

医学约束：
  - 结核不按炎症处理；r14 已去掉 CRP；执行层也不走炎症分支
  - 结核 never_drop：不对已报出的 MTBC 做降级/删除
  - 无标本类型字段：N-E 中依赖无菌/开放部位的规则跳过并记账
  - 不调用大模型；不读测试集；不覆盖已有文件
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa: E402
import train_stats_skeleton as TSS  # noqa: E402
from eval_oof import (  # noqa: E402
    evaluate_preds,
    load_gold,
    merge_fold_preds,
    pred_sets,
    read_train_ids,
)

MTBC = "结核分枝杆菌复合群"
BRU = {"绵羊布鲁菌", "猪布鲁菌", "意外布鲁菌"}  # 笔记举例「布鲁氏菌」；排除线虫
GATE_PASS_6 = [
    "N-E-case_neg_vs_pos",
    "N-R-17a358de0b",
    "N-R-a72db1c79c",
    "N-R-9d410cb0cc",
    "N-R-3db6dedd4b",
    "N-R-e34c464dd8",
]


def safe_write(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise SystemExit(f"refuse overwrite: {path}")
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def load_skeleton_notes(skel_dir: Path) -> dict:
    blob = json.loads((skel_dir / "notes_pool80_skeleton_v3.json").read_text(encoding="utf-8"))
    return {n["note_id"]: n for n in blob["notes"]}


def ratio(td, sid, unit) -> float | None:
    v = td.cand.get((sid, unit))
    if v is None:
        return None
    return (v[0] + 1.0) / (v[1] + 1.0)


def has_species(pred, sp) -> bool:
    return any((a.get("species") or "").strip() == sp for a in (pred.get("annotations") or []))


def add_p2(pred, sp, rationale, note_id):
    pred = copy.deepcopy(pred)
    anns = list(pred.get("annotations") or [])
    if any((a.get("species") or "").strip() == sp for a in anns):
        return pred, False
    anns.append({
        "species": sp,
        "label": "P2",
        "confidence": None,
        "rationale": rationale,
        "source_note": note_id,
    })
    pred["annotations"] = anns
    # 若原为阴性闸门，改为 P2_only / 保持结构由 annotations 决定
    if not pred.get("gate") or pred.get("gate") == "negative":
        pred["gate"] = "P2_only"
    pred.setdefault("trace", {})
    used = list(pred["trace"].get("deterministic_note_ids") or [])
    if note_id not in used:
        used.append(note_id)
    pred["trace"]["deterministic_note_ids"] = used
    return pred, True


def apply_NE(pred, sid, td, note, log):
    """N-E-case_neg_vs_pos：仅执行不依赖标本类型的规则。"""
    fills = { (f["field"], f["metric"]): f for f in note.get("fills_v3") or [] }
    # interaction_rules[2]：明确致病菌（结核/布鲁）即使低 SMRN → 弱阳性；阈值取填数 3.0
    lo = 3.0
    for f in note.get("fills_v3") or []:
        if f.get("field") == "interaction_rules[2].if" and f.get("metric") == "cand_smrn":
            try:
                lo = min(lo, float(f["value"]))
            except (TypeError, ValueError):
                pass
    p1, p2 = pred_sets(pred)
    changed = False
    if p1 or p2:
        log["NE_skip_nonempty"] = log.get("NE_skip_nonempty", 0) + 1
        return pred, changed
    # 标本依赖规则记账跳过
    log["NE_skip_specimen_rules"] = log.get("NE_skip_specimen_rules", 0) + 1
    units = td.units_by_case.get(sid) or set()
    for sp in [MTBC, *sorted(BRU)]:
        if sp not in units:
            continue
        smrn, nc = td.cand[(sid, sp)]
        if smrn >= lo:
            pred, did = add_p2(
                pred, sp,
                f"deterministic N-E: 明确致病菌 SMRN={smrn}>={lo}，判阴病例补报为弱 P2（跳过标本类型条件）",
                "N-E-case_neg_vs_pos",
            )
            if did:
                changed = True
                log["NE_promote"] = log.get("NE_promote", 0) + 1
                log.setdefault("NE_promote_examples", []).append(
                    {"sid": sid, "species": sp, "smrn": smrn, "nc": nc}
                )
    return pred, changed


def apply_NA_mtbc(pred, sid, td, note, log, tag="N-A-a332f78db8"):
    """结核 vs 背景：只执行 SMRN/NC 比值高侧补报；不降级；不走炎症。"""
    if MTBC not in (td.units_by_case.get(sid) or set()):
        return pred, False
    r = ratio(td, sid, MTBC)
    if r is None:
        return pred, False
    # 高侧切点：decision_rule / interaction_rules[2] 的 ratio_p1 fill（r14=4.5）
    hi = 4.5
    for f in note.get("fills_v3") or []:
        if f.get("metric") == "ratio_p1" and f.get("semantic_role") == "high" and f.get("value") is not None:
            try:
                hi = float(f["value"])
            except (TypeError, ValueError):
                pass
            break
    if has_species(pred, MTBC):
        log["NA_keep_reported"] = log.get("NA_keep_reported", 0) + 1  # never_drop
        return pred, False
    if r >= hi:
        pred, did = add_p2(
            pred, MTBC,
            f"deterministic {tag}: ratio_p1={r:.3f}>={hi}，补报 MTBC 为 P2（不去 CRP 后的比值规则；不按炎症）",
            tag,
        )
        if did:
            log["NA_promote"] = log.get("NA_promote", 0) + 1
            log.setdefault("NA_promote_examples", []).append(
                {"sid": sid, "ratio": r, "hi": hi}
            )
            return pred, True
    log["NA_no_action"] = log.get("NA_no_action", 0) + 1
    return pred, False


def apply_R_noop(log, note_id):
    log["R_noop"] = log.get("R_noop", 0) + 1
    log.setdefault("R_noop_ids", [])
    if note_id not in log["R_noop_ids"]:
        log["R_noop_ids"].append(note_id)


def run_condition(name, base, train_ids, td, notes_r13, notes_r14, use_gate6, use_na_r14):
    log = {"condition": name, "use_gate6": use_gate6, "use_na_r14": use_na_r14}
    out = {}
    n_changed = 0
    for sid in train_ids:
        pred = copy.deepcopy(base[sid])
        ch = False
        if use_gate6:
            ne = notes_r13["N-E-case_neg_vs_pos"]
            pred, d = apply_NE(pred, sid, td, ne, log)
            ch = ch or d
            for nid in GATE_PASS_6:
                if nid.startswith("N-R-"):
                    apply_R_noop(log, nid)
        if use_na_r14:
            pred, d = apply_NA_mtbc(pred, sid, td, notes_r14["N-A-a332f78db8"], log)
            ch = ch or d
        if ch:
            n_changed += 1
        out[sid] = pred
    log["n_cases_changed"] = n_changed
    return out, log


def pack_metrics(m):
    """抽出三套口径（严格+别名）关键数字。"""
    out = {}
    for mode in ("strict", "alias"):
        x = m[mode]
        out[mode] = {
            "case_4class": x["case_4class"]["accuracy"],
            "case_4class_num": x["case_4class"]["accuracy_num"],
            "exact": x["exact_report"]["accuracy"],
            "exact_num": x["exact_report"]["accuracy_num"],
            "P1_f1": x["item"]["P1_f1"],
            "P2_f1": x["item"]["P2_f1"],
            "P1_recall": x["item"]["P1_recall"],
            "P2_recall": x["item"]["P2_recall"],
            "P1_precision": x["item"]["P1_precision"],
            "P2_precision": x["item"]["P2_precision"],
        }
    return out


def delta(a, b):
    """b - a on numeric fields."""
    out = {}
    for mode in a:
        out[mode] = {}
        for k, v in a[mode].items():
            if isinstance(v, (int, float)) and isinstance(b[mode].get(k), (int, float)):
                out[mode][k] = b[mode][k] - v
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, required=True)
    ap.add_argument("--skel-r13", type=Path, default=P.RESULTS / "skeleton_v3_r13")
    ap.add_argument("--skel-r14", type=Path, default=P.RESULTS / "skeleton_v3_r14")
    args = ap.parse_args()

    train_ids = read_train_ids()
    gold = load_gold(train_ids)
    base = merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    assert set(base) == set(train_ids)
    td = TSS.TrainData()
    notes_r13 = load_skeleton_notes(args.skel_r13)
    notes_r14 = load_skeleton_notes(args.skel_r14)

    # 评估 r14 去掉 CRP 后是否还剩有效区分依据（比值切点）
    na = notes_r14["N-A-a332f78db8"]
    ratio_fills = [f for f in na["fills_v3"] if f.get("metric") == "ratio_p1"]
    crp_fills = [f for f in na["fills_v3"] if "C反应蛋白" in str(f.get("metric"))]
    rendered = na["text_rendered_v3"]
    still_mentions_crp = any("CRP" in v or "C反应蛋白" in v for v in rendered.values())
    adopt_assessment = {
        "note_id": "N-A-a332f78db8",
        "crp_fills_remaining": len(crp_fills),
        "ratio_fills_remaining": len(ratio_fills),
        "text_still_mentions_CRP": still_mentions_crp,
        "inflam_branches_executed": False,
        "never_drop_demote_executed": False,
        "verdict": (
            "可纳入对照条件 C：去掉 CRP 填数后仍保留 SMRN/NC 比值切点作为区分依据；"
            "执行层只走比值高侧补报，不走炎症、不降级。"
            if ratio_fills and not crp_fills and not still_mentions_crp
            else "需人工复核"
        ),
    }
    # 文本里可能仍有「近窗炎症」字样（未执行）；CRP 字样应已无
    if still_mentions_crp:
        adopt_assessment["verdict"] = "文本仍含 CRP，不采纳进条件 C"
    elif not ratio_fills:
        adopt_assessment["verdict"] = "去掉 CRP 后无比值填数，按医学意见不采纳"
    else:
        adopt_assessment["verdict"] = (
            "可纳入对照条件 C：无 CRP 填数/字样；保留比值切点；执行层不走炎症分支、不降级"
        )

    conds = {}
    logs = {}
    # A
    conds["A_no_notes"], logs["A_no_notes"] = run_condition(
        "A_no_notes", base, train_ids, td, notes_r13, notes_r14, False, False
    )
    # B
    conds["B_gate6_r13"], logs["B_gate6_r13"] = run_condition(
        "B_gate6_r13", base, train_ids, td, notes_r13, notes_r14, True, False
    )
    # C
    if "不采纳" in adopt_assessment["verdict"]:
        conds["C_gate6_plus_NA_r14"] = None
        logs["C_gate6_plus_NA_r14"] = {"skipped": True, "reason": adopt_assessment["verdict"]}
    else:
        conds["C_gate6_plus_NA_r14"], logs["C_gate6_plus_NA_r14"] = run_condition(
            "C_gate6_plus_NA_r14", base, train_ids, td, notes_r13, notes_r14, True, True
        )
    # 单笔记：仅 N-E / 仅 N-A-r14
    conds["B_only_NE"], logs["B_only_NE"] = run_condition(
        "B_only_NE", base, train_ids, td, notes_r13, notes_r14, True, False
    )
    # B_only_NE 与 B_gate6 在当前实现相同（R 为 noop）；保留命名便于交付
    if conds["C_gate6_plus_NA_r14"] is not None:
        # 仅 N-A
        out = {}
        log = {"condition": "C_only_NA_r14"}
        for sid in train_ids:
            pred = copy.deepcopy(base[sid])
            pred, d = apply_NA_mtbc(pred, sid, td, notes_r14["N-A-a332f78db8"], log)
            if d:
                log["n_cases_changed"] = log.get("n_cases_changed", 0) + 1
            out[sid] = pred
        log.setdefault("n_cases_changed", 0)
        conds["C_only_NA_r14"] = out
        logs["C_only_NA_r14"] = log

    metrics = {}
    packed = {}
    for k, preds in conds.items():
        if preds is None:
            continue
        metrics[k] = evaluate_preds(preds, gold, train_ids)
        packed[k] = pack_metrics(metrics[k])

    e1 = packed["A_no_notes"]
    summary = {
        "split": "train_oof_2fold",
        "n_train": len(train_ids),
        "api_calls": 0,
        "test_split_read": False,
        "gate_pass_6": GATE_PASS_6,
        "na_r14_assessment": adopt_assessment,
        "applicator_limits": {
            "N-R_*": "5 条轴 R 笔记无可用数值切点映射到 annotations，确定性层记 noop",
            "N-E_specimen": "依赖无菌/开放部位的规则跳过（cases.parquet 无标本类型）",
            "N-A_inflam": "炎症分支不执行（结核不按炎症；r14 已去 CRP）",
            "N-A_demote": "不对已报 MTBC 降级（never_drop）",
        },
        "logs": logs,
        "metrics_packed": packed,
        "delta_vs_A": {k: delta(e1, packed[k]) for k in packed if k != "A_no_notes"},
        "delta_vs_E1_same_as_vs_A": True,
        "llm_contrast_estimate": {
            "needed_for_causal_text_notes": True,
            "reason": "轴 R 与多数文字规则无法在确定性层改变预测；完整「给笔记/不给」需 CDA+LLM",
            "schemes_from_opt3": {
                "B_gate6_x30_x2": 360,
                "C_shared_baseline_gate6": 210,
                "D_shared_15": 105,
                "E_shared_10": 70,
            },
            "not_run": True,
        },
        "skeleton_paths": {"r13": str(args.skel_r13), "r14": str(args.skel_r14)},
    }

    args.outdir.mkdir(parents=True, exist_ok=True)
    safe_write(args.outdir / "summary.json", summary)
    for k, preds in conds.items():
        if preds is None:
            continue
        safe_write(args.outdir / f"preds_{k}.json", preds)
        # 不把完整 per-case metrics 写入以免过大；需要时可重算
    safe_write(args.outdir / "metrics_full.json", {k: metrics[k] for k in metrics})
    print(json.dumps({
        "api_calls": 0,
        "packed": packed,
        "delta_vs_A": summary["delta_vs_A"],
        "logs_short": {k: {kk: vv for kk, vv in logs[k].items() if kk != "NE_promote_examples" and kk != "NA_promote_examples"} for k in logs},
        "na_assessment": adopt_assessment,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
