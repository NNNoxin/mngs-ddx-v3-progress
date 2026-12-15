"""第 2 条保护接入大模型层：cda_infer_v3 输出的后处理（新文件；不修改、不覆盖 cda_infer_v3.py）。

交接原文第 57 行：「E1 已报出的 P2，只有证据明确是背景菌时大模型才可删。」
用法一（事后接入，不改推理代码）：
  guarded = guard_llm_preds(llm_preds, e1_preds, rule_path, rule_sha)
  e1_preds 必须是大模型当时看到的 E1 基线。phase2 的 160 例用的是全训练集拟合的 E1（run_ddx_v2.py L139-141），
  不是折外 E1；本模块用 base_from_e1="scores" 从每例 scores 按 E1 阈值（t_p1=0.06，t_any=0.41）重建该基线。
用法二（将来真跑时）：run_cda_v3_with_guard(...) 先调用 cda_infer_v3.run_cda_v3，再对输出做 A 层后处理。
  本文件自身不调用大模型。
主口径关闭补报；A 层不读炎症。只做 A 层，不做 B 层（B 层只用于训练集冻结前筛选配置）。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import paths_v3 as P
import eval_oof as EO
import e1_guard_r3f_v2_core as C

ROOT = Path(__file__).resolve().parents[1]


def guard_llm_preds(llm_preds: dict, rule_sets: dict, e1_preds: dict | None = None,
                    base_from_e1: str = "scores", close_rescue=None, gold_of=None, source="大模型"):
    ids = list(llm_preds)
    if base_from_e1 == "scores":
        e1 = {s: C.base_from_scores(llm_preds[s]) for s in ids}
    else:
        if e1_preds is None:
            raise ValueError("base_from_e1='given' 时必须提供 e1_preds")
        e1 = e1_preds
    ctx = C.prepare_context(e1, ids, rule_sets)
    res = {}
    for tag in rule_sets:
        cl = ctx["rules"][tag]["close_rescue_main"] if close_rescue is None else close_rescue
        g, trail = C.layer_a(e1, llm_preds, ids, ctx, tag, close_rescue=cl, gold_of=gold_of, source=source)
        res[tag] = (g, trail)
    return e1, ctx, res


def run_cda_v3_with_guard(out_dir, evidence, notes_blob, case_ids, base_preds, rule_sets, threads=4):
    """真实推断入口的包装（会调用大模型，须先获批准）。推理后只做 A 层后处理，写到 out_dir/guarded_<tag>/。"""
    import cda_infer_v3 as C3
    C3.run_cda_v3(out_dir, evidence, notes_blob, case_ids, base_preds, threads=threads)
    out_dir = Path(out_dir)
    preds = json.loads((out_dir / "preds.json").read_text(encoding="utf-8"))
    _, _, res = guard_llm_preds(preds, rule_sets, e1_preds=base_preds, base_from_e1="given")
    for tag, (g, trail) in res.items():
        C.write_new(out_dir / f"guarded_{tag}" / "preds_guarded.json", json.dumps(g, ensure_ascii=False))
        C.write_new(out_dir / f"guarded_{tag}" / "decision_trail.tsv", C.tsv(trail))
    return out_dir


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm-preds", default=str(P.V2_RESULTS / "phase2_with_notes" / "preds_rep0.json"))
    ap.add_argument("--rules-alt", default="config/medical_rules_med_r3f.json")
    ap.add_argument("--rules-alt-sha", default=None)
    ap.add_argument("--rules-alt-tag", default="med_r3f")
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    out = Path(a.outdir)
    out = out if out.is_absolute() else ROOT / out
    if out.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out}")
    lp = Path(a.llm_preds) if Path(a.llm_preds).is_absolute() else ROOT / a.llm_preds
    llm = json.loads(lp.read_text(encoding="utf-8"))
    ids = list(llm)
    split = C.split_of_cases()
    train_ids = set(EO.read_train_ids())
    outside = [s for s in ids if s not in train_ids or split.get(s) != "train"]
    if outside:
        raise SystemExit(f"回放病例不全在训练集划分内：{len(outside)} 例，例如 {outside[0]}；测试集预测一律不读")
    is_train = True
    # 金标准审计列只在训练集病例上填写；测试集病例不读金标准
    gold_of = C.gold_audit_fn(ids)[1] if is_train else None
    tags = ["med_r3", a.rules_alt_tag]
    rule_sets = {"med_r3": (C.MED_R3, C.MED_R3_SHA), a.rules_alt_tag: (a.rules_alt, a.rules_alt_sha)}
    e1, ctx, res = guard_llm_preds(llm, rule_sets, gold_of=gold_of, source="大模型:v2/v3_replay_sub160")
    # 校验重建基线：skipped_by_design 的病例输出应等于 E1 基线
    sk = [s for s in ids if llm[s].get("llm_status") == "skipped_by_design"]
    chk = sum(C.labels_of(e1[s]) == C.labels_of(llm[s]) for s in sk)
    rep = {"item": "第 2 条 大模型层 A 层后处理回放", "code": "code/cda_infer_v3_guard_r3f_v2.py",
           "code_sha256": C.sha(Path(__file__)), "core_sha256": C.sha(Path(C.__file__)),
           "llm_preds": str(lp), "llm_preds_sha256": C.sha(lp), "n_cases": len(ids),
           "all_cases_train_split": is_train,
           "train_membership_assertion": {"passed": True, "n_ids": len(ids),
                                          "criterion": "每个 study_id 同时在 split_train.tsv 与 cases.parquet split=train 中"}, "gold_audit_filled": gold_of is not None,
           "base_e1": "由 scores 按 t_p1=0.06、t_any=0.41 重建（phase2 用全训练集拟合 E1，非折外）",
           "base_check_skipped_by_design_equal_base": f"{chk}/{len(sk)}",
           "subset_caveat": "160 例是 phase2 按金标挑出的 E1 最差病例，指标不代表训练集整体，只用于统计删除/恢复条目",
           "rule_sets": {t: {k: v for k, v in ctx["rules"][t].items() if k != "is_nd"} for t in tags},
           "api_calls": 0, "by_rule_set": {}}
    if is_train:
        gold = EO.load_gold(ids)
        rep["metrics_on_subset_reference_only"] = {"E1_base": C.brief(e1, gold, ids), "LLM_raw": C.brief(llm, gold, ids)}
    all_items = []
    rescue_checks = []
    for t in tags:
        g, trail = res[t]
        d = out / t
        C.write_new(d / "decision_trail.tsv", C.tsv(trail))
        C.write_new(d / "preds_guarded_layerA.json", json.dumps(g, ensure_ascii=False))
        all_items.extend(x for x in trail if x["layer"] == "A")
        chk = C.rescue_zero_check(e1, g, ids, llm)
        chk.update({"rule_set": t, "main_close_rescue": ctx["rules"][t]["close_rescue_main"]})
        if chk["main_close_rescue"] and not chk["main_rescue_is_zero"]:
            raise AssertionError(f"主口径补报数不为 0：{chk}")
        rescue_checks.append(chk)
        r = {"main_close_rescue": ctx["rules"][t]["close_rescue_main"], "main_close_rescue_source": ctx["rules"][t]["close_rescue_source"],
             "layerA_main": C.a_counts(trail), "allowed_distribution": C.dist(trail, "允许删除"),
             "restored_distribution": C.dist(trail, "恢复为 E1 P2")}
        if is_train:
            r["after_layerA_metrics_on_subset_reference_only"] = C.brief(g, gold, ids)
        rep["by_rule_set"][t] = r
    C.write_new(out / "items_allowed_and_restored.tsv", C.tsv(all_items))
    C.write_new(out / "rescue_main_zero_assertion.json", json.dumps(
        {"assertion": "主口径关闭补报时，主口径输出中的补报条目数为 0", "checks": rescue_checks,
         "all_pass": all((not c["main_close_rescue"]) or c["main_rescue_is_zero"] for c in rescue_checks)},
        ensure_ascii=False, indent=1))
    C.write_new(out / "llm_guard_report.json", json.dumps(rep, ensure_ascii=False, indent=1))
    print(json.dumps({t: v["layerA_main"] for t, v in rep["by_rule_set"].items()}, ensure_ascii=False, indent=1))
    print(rep["base_check_skipped_by_design_equal_base"])


if __name__ == "__main__":
    main()
