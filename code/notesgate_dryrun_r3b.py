"""r3b 干跑：在训练集上拼提示词（不调用大模型），比较「v2 检索」与「门禁白名单检索 notes_v3」。

不打开、不搜索 DDx_v2_实验/results/ 与 raw_llm/：
  - 两折划分用 eval_oof.stratified_folds（seed=42，与 phase1 同一实现）从训练集金标准重建；
  - 折外 E1 分数：在折 1−k 上重新拟合 EvidenceModel，再对折 k 预测（与保存的折外预测同源）；
  - 笔记结构取本项目 results/skeleton_v2_final/notes_pool80_skeleton_v2.json（80 条，含 index/decision_rule），
    文字用折 1−k 的 r15 渲染结果覆盖，并去掉 support/status（与 r3 估算同一做法）。
输出 results/llm_ablation_estimate_r3b/：每例给到的笔记、分布、覆盖、被拒笔记出现次数、路由与 need_call 复核、断言反向测试。
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa: E402
import cda_infer_v3 as OLD  # noqa: E402
import cda_infer_v3_notesgate as NEW  # noqa: E402
import notes_v3 as N3  # noqa: E402
import llm_ablation_estimate_r2 as E2  # noqa: E402
import eval_oof as EO  # noqa: E402
from evidence import EvidenceModel  # noqa: E402

SKEL = P.RESULTS / "skeleton_v3_r15_perfold"
STRUCT = P.RESULTS / "skeleton_v2_final" / "notes_pool80_skeleton_v2.json"
SEED_NOGIVE = 20261216


def rendered_blob(k_eval):
    import stats_skeleton_v3_r14 as R14
    struct = json.loads(STRUCT.read_text(encoding="utf-8"))
    struct = struct["notes"] if isinstance(struct, dict) else struct
    R14.R14_LOG.clear()
    struct = R14.r14_strip_crp(copy.deepcopy(struct))
    orig = {n["note_id"]: n for n in struct}
    skel = {n["note_id"]: n for n in json.loads((SKEL / f"fold{1-k_eval}" / "notes_pool80_skeleton_v3.json").read_text(encoding="utf-8"))["notes"]}
    meta = json.loads((SKEL / f"fold{1-k_eval}" / "meta.json").read_text(encoding="utf-8"))
    assert meta["fit_fold"] == 1 - k_eval and meta["apply_fold"] == k_eval
    return {"notes": [E2.fold_note(orig[i], skel[i]["text_rendered_v3"]) for i in orig]}


def rebuild_folds(train_ids):
    gold = EO.load_gold(train_ids)
    pats = {s: EO.pattern_of_detail(gold[s]["P1"], gold[s]["P2"]) for s in train_ids}
    return EO.stratified_folds(train_ids, pats, n_folds=2, seed=42)


def dist(c):
    return {str(k): v for k, v in sorted(collections.Counter(c).items())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, required=True)
    a = ap.parse_args()
    if a.outdir.exists():
        raise SystemExit(f"拒绝覆盖 {a.outdir}")
    a.outdir.mkdir(parents=True)
    train_ids = EO.read_train_ids()
    folds = rebuild_folds(train_ids)
    wl = N3.WHITELIST
    gate = {r["note_id"]: r for r in json.loads(N3.GATE_PATH.read_text(encoding="utf-8"))["reports"]}
    rejected = {i for i, r in gate.items() if r.get("pass") is not True} | set(N3.MEDICAL_EXCLUDE)

    rows, fold_meta = [], {}
    for k in (0, 1):
        held = list(folds[k])
        dev = [s for s in train_ids if s not in set(held)]
        evf = EvidenceModel().fit(dev)
        base, _ = evf.predict_cases(held)
        blob = rendered_blob(k)
        s_old = OLD.CDASystemV3(evf, blob, client=None, use_notes=True)
        s_new = NEW.CDASystemV3(evf, blob, client=None, use_notes=True)
        s_none = NEW.CDASystemV3(evf, blob, client=None, use_notes=False)
        need_old = OLD.route_need(s_old, base, held)
        need_new = NEW.route_need(s_new, base, held)
        assert need_old == need_new
        nc_old = nc_new = 0
        for sid in need_old:
            ro = s_old.build_request(sid, base[sid])
            rn = s_new.build_request(sid, base[sid])
            rz = s_none.build_request(sid, base[sid])
            assert ro["need_call"] == rn["need_call"] == rz["need_call"]
            if not ro["need_call"]:
                continue
            nc_old += 1; nc_new += 1
            mo = s_old.messages(ro); mn = s_new.messages(rn); mz = s_none.messages(rz)
            N3.assert_notes_allowed(rn["note_ids"])
            rows.append({"sid": sid, "fold": k, "old_note_ids": ro["note_ids"], "new_note_ids": rn["note_ids"],
                         "n_old": len(ro["note_ids"]), "n_new": len(rn["note_ids"]),
                         "no_notes_arm_note_ids": rz["note_ids"]})
        fold_meta[k] = {"n_held": len(held), "routed": len(need_old), "need_call_old": nc_old, "need_call_new": nc_new,
                        "t_p1": evf.t_p1, "t_any": evf.t_any}

    # ---- 汇总 ----
    old_cov = collections.Counter(n for r in rows for n in r["old_note_ids"])
    new_cov = collections.Counter(n for r in rows for n in r["new_note_ids"])
    rejected_in_new = {n: c for n, c in new_cov.items() if n not in wl}
    rejected_in_old = {n: c for n, c in old_cov.items() if n in rejected}
    summary = {
        "api_calls": 0, "test_split_read": False, "v2_results_dir_opened": False,
        "folds_source": "eval_oof.stratified_folds(seed=42) 从训练集金标准重建",
        "e1_source": "折 1−k 重拟合 EvidenceModel 后对折 k 预测",
        "notes_struct_source": str(STRUCT.relative_to(P.V3_ROOT)),
        "whitelist_n": len(wl), "gate_sha256": N3.GATE_SHA256,
        "fold_meta": {str(k): v for k, v in fold_meta.items()},
        "need_call_total_old": sum(v["need_call_old"] for v in fold_meta.values()),
        "need_call_total_new": sum(v["need_call_new"] for v in fold_meta.values()),
        "n_cases_prompted": len(rows),
        "notes_per_case_old": {"mean": sum(r["n_old"] for r in rows) / len(rows), "dist": dist([r["n_old"] for r in rows])},
        "notes_per_case_new": {"mean": sum(r["n_new"] for r in rows) / len(rows), "dist": dist([r["n_new"] for r in rows])},
        "notes_per_case_new_by_fold": {str(k): dist([r["n_new"] for r in rows if r["fold"] == k]) for k in (0, 1)},
        "coverage_old": dict(old_cov.most_common()),
        "coverage_new": dict(new_cov.most_common()),
        "rejected_notes_occurrences_old": rejected_in_old,
        "rejected_notes_occurrences_new": rejected_in_new,
        "n_cases_changed_note_set": sum(1 for r in rows if r["old_note_ids"] != r["new_note_ids"]),
        "cases_with_zero_notes_new": sum(1 for r in rows if r["n_new"] == 0),
    }
    assert summary["rejected_notes_occurrences_new"] == {}, summary["rejected_notes_occurrences_new"]
    assert all(set(r["new_note_ids"]) <= wl for r in rows)

    # ---- 断言反向测试（合成） ----
    neg = []
    for bad in ("N-L-inflam_support", "N-R-d6731dcfaf"):
        try:
            N3.assert_notes_allowed(["N-E-case_neg_vs_pos", bad]); neg.append({"injected": bad, "raised": False})
        except N3.NoteGateViolation as e:
            neg.append({"injected": bad, "raised": True, "msg": str(e)})
    # 通过 messages() 路径注入
    try:
        fake = {"note_ids": ["N-L-inflam_support"], "tasks": {"available_note_ids": []}, "ctxt": "", "nt": ""}
        s_new.messages(fake); neg.append({"injected": "messages():N-L-inflam_support", "raised": False})
    except N3.NoteGateViolation:
        neg.append({"injected": "messages():N-L-inflam_support", "raised": True})
    # 白名单文件 sha 不符
    try:
        N3.load_whitelist(expect_sha="0" * 64); neg.append({"injected": "bad_gate_sha", "raised": False})
    except N3.NoteGateViolation:
        neg.append({"injected": "bad_gate_sha", "raised": True})
    summary["assertion_negative_tests"] = neg
    summary["assertion_negative_tests_all_raised"] = all(x["raised"] for x in neg)

    # ---- 不给臂：折 0 的 300 例固定种子排序 ----
    f0 = sorted(r["sid"] for r in rows if r["fold"] == 0)
    order = list(f0)
    random.Random(SEED_NOGIVE).shuffle(order)
    nogive = {"seed": SEED_NOGIVE, "fold": 0, "n": len(order),
              "rule": "折 0 全部需调模型病例按 sid 升序后，用 random.Random(seed).shuffle 得到顺序；额度够到第几例就按此顺序跑到第几例",
              "order": [{"rank": i + 1, "sid": s} for i, s in enumerate(order)]}

    (a.outdir / "per_case_notes.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (a.outdir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (a.outdir / "nogive_fold0_order.json").write_text(json.dumps(nogive, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("coverage_old",)}, ensure_ascii=False, indent=1))
    print("nogive n", nogive["n"], "seed", SEED_NOGIVE)


if __name__ == "__main__":
    main()
