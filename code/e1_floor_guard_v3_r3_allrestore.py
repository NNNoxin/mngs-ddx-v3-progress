"""第 2 条「不许比 E1 更差」保护 r3（新文件，不覆盖 r2 验收版）。

监督员打回理由：r2 放行删除的条目里金标 P2 占 30%-100%，SMRN<NC 在本数据上不能算「证据明确是背景菌」。
r3 主口径：A 层默认全部恢复——E1 报出的 P2 被候选（规则或大模型）删除时一律恢复；
只有医学审核给出带出处的「明确背景」规则后，才能在规则里开放删除。r2 的放行规则只作附录对照。
主口径关闭补报（读 rescue.enabled_main）。不调参数，金标准只用于事后报告与审计列，不做任何选择。
接 med_r3f 冻结版并校验 sha；B 层只在训练集运行。不调用大模型，不读测试集。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import paths_v3 as P
import eval_oof as EO
import e1_guard_r3_allrestore_core as C

ROOT = Path(__file__).resolve().parents[1]
R3F_SHA = "95387992d9c41a125339edf5b5f2509345b3e2e33a74e4461f43fc2fa3bb518f"
SPECIMEN_NOTE = "数据中无标本类型字段（cases/candidates/gold 均无此列）"


def fold_metrics(e1, preds, gold, folds):
    out = {}
    for f, ids in folds.items():
        b = C.brief(preds, gold, ids)
        fl = int(C.brief(e1, gold, ids)["e1_or_cand_4class_correct"].split("/")[0])
        c = int(b["e1_or_cand_4class_correct"].split("/")[0])
        out[f] = {"n": len(ids), "case_4class": b["e1_or_cand_4class_correct"], "exact": b["exact_report"],
                  "P2_f1": b["P2_f1"], "P1_f1": b["P1_f1"], "floor_min": C.FLOOR_MIN[f],
                  "mark": "标红：低于下限" if c < C.FLOOR_MIN[f] else "达标"}
        assert fl == C.FLOOR_MIN[f]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", action="append", default=None, help="name=path；@E1 表示 E1 自身")
    ap.add_argument("--llm-preds", default=str(P.V2_RESULTS / "phase2_with_notes" / "preds_rep0.json"))
    ap.add_argument("--rules-alt", default="config/medical_rules_med_r3f.json")
    ap.add_argument("--rules-alt-sha", default=R3F_SHA)
    ap.add_argument("--rules-alt-tag", default="med_r3f")
    ap.add_argument("--split", default="train", choices=["train", "test"])
    ap.add_argument("--synthetic-test-fixture", action="store_true",
                    help="反向测试：用合成假 ID 模拟测试集病例，不打开任何真实测试集文件")
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    out = Path(a.outdir)
    out = out if out.is_absolute() else ROOT / out
    if out.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out}")

    if a.synthetic_test_fixture:
        # 合成夹具：伪造的 study_id，不在 cases.parquet 中，也不读任何测试集文件
        fake = ["SYNTHETIC_TEST_CASE_0001", "SYNTHETIC_TEST_CASE_0002"]
        res = {}
        for label, ids, split_arg in (("synthetic_ids", fake, "train"), ("split_arg_test", [], "test")):
            try:
                C.layer_b({}, {}, {}, {"fold0": ids}, split_arg)
                res[label] = "未报错（失败）"
            except C.TestSplitGuardError as e:
                res[label] = f"按预期报错：{e}"
        C.write_new(out / "synthetic_negative_test.json", json.dumps(
            {"fixture": "合成假 ID，不读取真实测试集文件", "results": res,
             "all_raised": all(v.startswith("按预期") for v in res.values())}, ensure_ascii=False, indent=1))
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return

    C.assert_train_only([], a.split, "本脚本（含 B 层与金标准审计）")
    train = EO.read_train_ids()
    C.assert_train_only(train, a.split)
    e1 = EO.merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    f0 = set(json.loads(Path(P.PHASE1_E1_FOLD0).read_text(encoding="utf-8")))
    folds = {"fold0": [s for s in train if s in f0], "fold1": [s for s in train if s not in f0]}
    gold, gold_of = C.gold_audit_fn(train)
    tags = ["med_r3", a.rules_alt_tag]
    ctx = C.prepare_context(e1, train, {"med_r3": (C.MED_R3, C.MED_R3_SHA),
                                        a.rules_alt_tag: (a.rules_alt, a.rules_alt_sha)})
    cands = a.candidate or ["E1=@E1", "r2c=results/graded_p2_r2c/preds_oof.json",
                            "r3b2_prefreeze=results/graded_p2_r3/run/preds_oof.json"]
    report = {"item": "第 2 条 不许比 E1 更差 r3", "code": "code/e1_floor_guard_v3_r3_allrestore.py",
              "code_sha256": C.sha(Path(__file__)), "core_sha256": C.sha(Path(C.__file__)),
              "main_policy": "A 层默认全部恢复（E1 报出的 P2 一律不能删）；关闭补报；不读炎症；不调参数",
              "rule_sets": {t: {k: v for k, v in ctx["rules"][t].items() if k != "is_nd"} for t in tags},
              "e1_floor": {f: C.FLOOR_MIN[f] for f in folds}, "specimen_type": SPECIMEN_NOTE,
              "api_calls": 0, "test_split_read": False, "gold_used_for_selection": False,
              "rule_candidates": {}, "llm_replay": {}}
    rescue_checks, review_rows, appendix_rows = [], [], []

    def process(name, e1x, cand, ids, folds_x, gold_x, gold_of_x, source, subset_note=None):
        rep = {"n": len(ids), "raw": C.brief(cand, gold_x, ids), "raw_per_fold": fold_metrics(e1x, cand, gold_x, folds_x),
               "E1_reference": C.brief(e1x, gold_x, ids), "E1_reference_per_fold": fold_metrics(e1x, e1x, gold_x, folds_x),
               "by_rule_set": {}}
        if subset_note:
            rep["caveat"] = subset_note
        for t in tags:
            close = ctx["rules"][t]["close_rescue_main"]
            ga, trail = C.layer_a(e1x, cand, ids, ctx, t, close_rescue=close, gold_of=gold_of_x, source=source, restore_all=True)
            a_rows = [x for x in trail if x["layer"] == "A"]
            if any(x["decision"] != "恢复为 E1 P2" for x in a_rows):
                raise AssertionError(f"{name}/{t}: 主口径出现未恢复的 E1 P2 删除")
            chk = C.rescue_zero_check(e1x, ga, ids, cand)
            chk.update({"candidate": name, "rule_set": t, "main_close_rescue": close,
                        "source": ctx["rules"][t]["close_rescue_source"]})
            if close and not chk["main_rescue_is_zero"]:
                raise AssertionError(f"主口径补报数不为 0：{chk}")
            rescue_checks.append(chk)
            ok, per = C.layer_b(e1x, ga, gold_x, folds_x, a.split)
            final = ga if ok else e1x
            # 附录对照：r2 放行规则（never_drop / 非结核 / SMRN<NC），不作主口径
            gapp, trail_app = C.layer_a(e1x, cand, ids, ctx, t, close_rescue=close, gold_of=gold_of_x, source=source, restore_all=False)
            app_rows = [x for x in trail_app if x["layer"] == "A"]
            for x in app_rows:
                if x["decision"] == "允许删除" and x["gold_audit"] == "P2":
                    review_rows.append({"study_id": x["study_id"], "species": x["species"], "stratum": x["stratum"],
                                        "smrn": x["smrn"], "nc": x["nc"], "specimen_type": SPECIMEN_NOTE,
                                        "source": source, "rule_set": t, "gold_audit": x["gold_audit"]})
            appendix_rows.extend(app_rows)
            d = out / name / t
            C.write_new(d / "decision_trail_main_allrestore.tsv", C.tsv(trail))
            C.write_new(d / "decision_trail_appendix_r2rule.tsv", C.tsv(trail_app))
            C.write_new(d / "preds_main_allrestore.json", json.dumps(ga, ensure_ascii=False))
            C.write_new(d / "preds_guarded_final.json", json.dumps(final, ensure_ascii=False))
            rep["by_rule_set"][t] = {
                "main_close_rescue": close, "main_close_rescue_source": ctx["rules"][t]["close_rescue_source"],
                "A层全恢复": {"e1_p2_deleted_by_candidate": len(a_rows), "restored": len(a_rows),
                            "restored_by_gold_audit": dict(__import__("collections").Counter(x["gold_audit"] for x in a_rows)),
                            "rescue_closed_removed": sum(x["layer"] == "rescue_closed" for x in trail),
                            "e1_p1_changed_log_only": sum(x["layer"] == "A_log_only" for x in trail)},
                "after_allrestore": C.brief(ga, gold_x, ids),
                "after_allrestore_per_fold": fold_metrics(e1x, ga, gold_x, folds_x),
                "layerB_after_allrestore": "通过" if ok else "拒绝",
                "final_output": "candidate+A层全恢复(关闭补报)" if ok else "E1（回退）",
                "final": C.brief(final, gold_x, ids),
                "final_per_fold": fold_metrics(e1x, final, gold_x, folds_x),
                "appendix_r2_rule": {"allowed": sum(x["decision"] == "允许删除" for x in app_rows),
                                     "allowed_gold_P2": sum(x["decision"] == "允许删除" and x["gold_audit"] == "P2" for x in app_rows),
                                     "allowed_by_gold_audit": dict(__import__("collections").Counter(x["gold_audit"] for x in app_rows if x["decision"] == "允许删除")),
                                     "after_appendix_rule": C.brief(gapp, gold_x, ids),
                                     "after_appendix_rule_per_fold": fold_metrics(e1x, gapp, gold_x, folds_x)}}
        return rep

    for spec in cands:
        name, path = spec.split("=", 1)
        if path == "@E1":
            cand = json.loads(json.dumps(e1, ensure_ascii=False))
        else:
            pp = Path(path) if Path(path).is_absolute() else ROOT / path
            cand = json.loads(pp.read_text(encoding="utf-8"))
        if set(cand) != set(train):
            raise SystemExit(f"{name}: 预测病例集合与训练集 1000 例不一致（{len(cand)}）")
        C.assert_train_only(list(cand), a.split)
        report["rule_candidates"][name] = process(name, e1, cand, train, folds, gold, gold_of, f"规则候选:{name}")

    # ---- 大模型回放：只读训练集上的 v2 预测
    lp = Path(a.llm_preds) if Path(a.llm_preds).is_absolute() else ROOT / a.llm_preds
    llm = json.loads(lp.read_text(encoding="utf-8"))
    lids = list(llm)
    split = C.split_of_cases()
    tset = set(train)
    outside = [s for s in lids if s not in tset or split.get(s) != "train"]
    if outside:
        raise SystemExit(f"回放病例不全在训练集划分内：{len(outside)} 例；测试集预测一律不读")
    e1b = {s: C.base_from_scores(llm[s]) for s in lids}
    lfolds = {"fold0": [s for s in lids if s in f0], "fold1": [s for s in lids if s not in f0]}
    lgold, lgold_of = C.gold_audit_fn(lids)
    lctx = C.prepare_context(e1b, lids, {"med_r3": (C.MED_R3, C.MED_R3_SHA), a.rules_alt_tag: (a.rules_alt, a.rules_alt_sha)})
    ctx_save = ctx
    ctx = lctx
    # 子集的逐折下限不等于全折下限，逐折只报数字，标记按子集自身 E1 比较
    def sub_fold_metrics(e1x, preds, gold_x, folds_x):
        o = {}
        for f, ids in folds_x.items():
            if not ids:
                continue
            b, e = C.brief(preds, gold_x, ids), C.brief(e1x, gold_x, ids)
            o[f] = {"n": len(ids), "case_4class": b["e1_or_cand_4class_correct"], "exact": b["exact_report"],
                    "P2_f1": b["P2_f1"], "E1_same_subset_4class": e["e1_or_cand_4class_correct"],
                    "note": "子集逐折，不适用 309/303 全折下限"}
        return o
    global_fm = fold_metrics
    fold_metrics_holder = [sub_fold_metrics]
    saved = globals()["fold_metrics"]
    globals()["fold_metrics"] = sub_fold_metrics
    rep = process("llm_replay_v2_sub160", e1b, llm, lids, lfolds, lgold, lgold_of, "大模型:v2_phase2_with_notes_sub160",
                  subset_note="非严格折外，仅作参考：phase2 用全训练集拟合 E1；且 160 例按金标挑出的 E1 最差病例")
    globals()["fold_metrics"] = saved
    ctx = ctx_save
    rep.update({"llm_preds": str(lp.resolve()), "llm_preds_sha256": C.sha(lp),
                "train_membership_assertion": {"passed": True, "n_ids": len(lids)}})
    report["llm_replay"] = rep

    cols = ["study_id", "species", "stratum", "smrn", "nc", "specimen_type", "source", "rule_set", "gold_audit"]
    C.write_new(out / "review_allowed_gold_P2_r2rule.tsv", "\t".join(cols) + "\n" + "".join(
        "\t".join(str(r[c]) for c in cols) + "\n" for r in review_rows))
    C.write_new(out / "rescue_main_zero_assertion.json", json.dumps(
        {"assertion": "主口径下输出中的补报条目数为 0；A 层全恢复下不存在未恢复的 E1 P2 删除",
         "all_pass": all((not c["main_close_rescue"]) or c["main_rescue_is_zero"] for c in rescue_checks),
         "checks": rescue_checks}, ensure_ascii=False, indent=1))
    C.write_new(out / "guard_report.json", json.dumps(report, ensure_ascii=False, indent=1))
    print("review rows", len(review_rows))


if __name__ == "__main__":
    main()
