"""第 2 条「不许比 E1 更差」保护 r3f 口径（新文件，不覆盖 r1/r2/r3）。

- 规则口径两套并列：med_r3（config/medical_rules.json，sha e7115b14…1c24）与 --rules-alt（默认 med_r3e）。
  --rules-alt 与 --rules-alt-sha 是参数：r3f 出来后换文件和 sha 直接重跑。
- A 层不读炎症 / IL-6；主口径关闭补报，只保留删除与保护；补报只在附录、只在开发折上统计。
- B 层只在训练集运行；--split test 或病例落在测试集时 raise。
- 不调用大模型，不读测试集。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import paths_v3 as P
import eval_oof as EO
import e1_guard_r3f_v2_core as C

ROOT = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", action="append", required=True, help="name=path；@E1 表示 E1 自身")
    ap.add_argument("--rules-alt", default="config/medical_rules_med_r3f.json")
    ap.add_argument("--rules-alt-sha", default=None, help="给定则校验 --rules-alt 的 sha256")
    ap.add_argument("--rules-alt-tag", default="med_r3f")
    ap.add_argument("--split", default="train", choices=["train", "test"])
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    out = Path(a.outdir)
    out = out if out.is_absolute() else ROOT / out
    if out.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out}")
    C.assert_train_only([], a.split, "本脚本（含 B 层与金标准审计）")

    train = EO.read_train_ids()
    C.assert_train_only(train, a.split)
    e1 = EO.merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    f0 = set(json.loads(Path(P.PHASE1_E1_FOLD0).read_text(encoding="utf-8")))
    folds = {"fold0": [s for s in train if s in f0], "fold1": [s for s in train if s not in f0]}
    gold, gold_of = C.gold_audit_fn(train)
    for f, ids in folds.items():
        fl = C.four_acc(e1, gold, ids)
        if (fl, len(ids)) != C.REGISTERED_FLOOR[f]:
            raise SystemExit(f"{f} E1 地板 {fl}/{len(ids)} 与登记 {C.REGISTERED_FLOOR[f]} 不符")
    tags = ["med_r3", a.rules_alt_tag]
    ctx = C.prepare_context(e1, train, {"med_r3": (C.MED_R3, C.MED_R3_SHA),
                                        a.rules_alt_tag: (a.rules_alt, a.rules_alt_sha)})
    report = {"item": "第 2 条 不许比 E1 更差 r3f", "code": "code/e1_floor_guard_v3_r3f_v2.py",
              "code_sha256": C.sha(Path(__file__)), "core_sha256": C.sha(Path(C.__file__)),
              "main_policy": "关闭补报，只保留删除与保护；A 层条件：不在 never_drop、非结核复合群、SMRN<NC；不读炎症",
              "rule_sets": {t: {k: v for k, v in ctx["rules"][t].items() if k != "is_nd"} for t in tags},
              "e1_floor": {f: f"{C.four_acc(e1, gold, ids)}/{len(ids)}" for f, ids in folds.items()},
              "e1_oof": C.brief(e1, gold, train), "api_calls": 0, "test_split_read": False,
              "candidates": {}}
    all_items = []
    rescue_checks = []
    for spec in a.candidate:
        name, path = spec.split("=", 1)
        if path == "@E1":
            pp, cand = P.PHASE1_E1_FOLD0, json.loads(json.dumps(e1, ensure_ascii=False))
        else:
            pp = Path(path) if Path(path).is_absolute() else ROOT / path
            cand = json.loads(pp.read_text(encoding="utf-8"))
        if set(cand) != set(train):
            raise SystemExit(f"{name}: 预测病例集合与训练集 1000 例不一致（{len(cand)}）")
        C.assert_train_only(list(cand), a.split)
        b_raw_ok, b_raw = C.layer_b(e1, cand, gold, folds, a.split)
        rep = {"source_preds": "@E1" if path == "@E1" else str(pp), "raw_oof": C.brief(cand, gold, train),
               "layerB_on_raw": {"decision": "通过" if b_raw_ok else "拒绝", "per_fold": b_raw}, "by_rule_set": {}}
        for t in tags:
            close = ctx["rules"][t]["close_rescue_main"]
            ga, trail = C.layer_a(e1, cand, train, ctx, t, close_rescue=close, gold_of=gold_of, source=f"规则候选:{name}")
            ok, per = C.layer_b(e1, ga, gold, folds, a.split)
            final = ga if ok else e1
            chk = C.rescue_zero_check(e1, ga, train, cand)
            chk.update({"candidate": name, "rule_set": t, "main_close_rescue": close,
                        "source": ctx["rules"][t]["close_rescue_source"]})
            if close and not chk["main_rescue_is_zero"]:
                raise AssertionError(f"主口径补报数不为 0：{chk}")
            rescue_checks.append(chk)
            # 附录：保留补报（敏感性），只在开发折上统计：held-out 折 h 的开发折 = 另一折
            gk, trail_k = C.layer_a(e1, cand, train, ctx, t, close_rescue=False, gold_of=gold_of, source=f"规则候选:{name}")
            appendix = {}
            for h in folds:
                dev = "fold1" if h == "fold0" else "fold0"
                appendix[f"dev_{dev}_for_heldout_{h}"] = {
                    "E1": C.brief(e1, gold, folds[dev]),
                    "A层_关闭补报": C.brief(ga, gold, folds[dev]),
                    "A层_保留补报_敏感性": C.brief(gk, gold, folds[dev])}
            d = out / name / t
            C.write_new(d / "decision_trail.tsv", C.tsv(trail))
            C.write_new(d / "preds_after_layerA_main.json", json.dumps(ga, ensure_ascii=False))
            C.write_new(d / "preds_guarded_final.json", json.dumps(final, ensure_ascii=False))
            items = [x for x in trail if x["layer"] == "A"]
            all_items.extend(items)
            rep["by_rule_set"][t] = {
                "main_close_rescue": close, "main_close_rescue_source": ctx["rules"][t]["close_rescue_source"],
                "layerA_main": C.a_counts(trail),
                "allowed_distribution": C.dist(trail, "允许删除"),
                "restored_distribution": C.dist(trail, "恢复为 E1 P2"),
                "after_layerA_main_oof": C.brief(ga, gold, train),
                "layerB_after_layerA": {"decision": "通过" if ok else "拒绝", "per_fold": per,
                                        "fold_floor_marks_after_layerA": C.fold_floor_marks(per)},
                "fold_floor_marks_raw": C.fold_floor_marks(b_raw),
                "fold_floor_marks_final": C.fold_floor_marks(C.layer_b(e1, final, gold, folds, a.split)[1]),
                "final_output": ("candidate+A层修正(关闭补报)" if close else "candidate+A层修正(保留补报)") if ok else "E1（回退）",
                "final_oof": C.brief(final, gold, train),
                "appendix_rescue_sensitivity_dev_folds_only": appendix}
        report["candidates"][name] = rep
    C.write_new(out / "items_allowed_and_restored.tsv", C.tsv(all_items))
    C.write_new(out / "rescue_main_zero_assertion.json", json.dumps(
        {"assertion": "主口径（rescue.enabled_main=false 或医学终审 R4）下，主口径输出中的补报条目数为 0",
         "all_pass": all((not c["main_close_rescue"]) or c["main_rescue_is_zero"] for c in rescue_checks),
         "checks": rescue_checks}, ensure_ascii=False, indent=1))
    C.write_new(out / "guard_report.json", json.dumps(report, ensure_ascii=False, indent=1))
    for n, r in report["candidates"].items():
        for t, v in r["by_rule_set"].items():
            print(n, t, r["raw_oof"]["e1_or_cand_4class_correct"], r["layerB_on_raw"]["decision"],
                  json.dumps(v["layerA_main"], ensure_ascii=False), v["after_layerA_main_oof"]["e1_or_cand_4class_correct"],
                  v["layerB_after_layerA"]["decision"], v["final_output"], v["final_oof"]["e1_or_cand_4class_correct"])


if __name__ == "__main__":
    main()
