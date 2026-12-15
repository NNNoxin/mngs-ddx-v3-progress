"""第 5 条 估算 r3：共用调用方案（第 1 条真跑 = 「给全部笔记」臂；另加折 0 的「不给」臂）。

零调用、不发请求、不读 key、不读测试集，不打开 DDx_v2_实验/results/ 下任何测试集产物。
读入的只有训练集产物：phase1/e1_preds_fold{0,1}.json（训练集折外 E1）、phase2/notes_final.json（笔记池 80 条）、
以及本项目 results/skeleton_v3_r15_perfold/。

做三件事：
 1) 复算每折需调模型病例数（need_call），并核对与第 1 条 646 一致；
 2) 构造两臂样例提示词（「给全部笔记」/「不给」），除笔记段外做逐字 diff，检查任务JSON 里 available_note_ids 是否导致两臂不同；
 3) 算调用数、累计与停止线（3320 = 3600 − 终评预留 280），输出执行顺序与停止记录字段草案。
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa: E402
import cda_infer_v3 as C3  # noqa: E402
import llm_ablation_estimate_r2 as E2  # noqa: E402  复用 fold_note（渲染到笔记对象、去 support/status）
import stats_skeleton_v2 as SK2  # noqa: E402
from evidence import EvidenceModel  # noqa: E402
from eval_oof import read_train_ids  # noqa: E402

FOLDS = {0: P.PHASE1_E1_FOLD0, 1: P.PHASE1_E1_FOLD1}
SKEL = P.RESULTS / "skeleton_v3_r15_perfold"
USED, CAP, STOP = 2515, 3600, 3320
FINAL_RESERVE = {"expected": 140, "worst": 280}
NOTE_HEAD = "相关对比笔记（引用 note_id）：\n"
TASK_HEAD = "\n\n任务JSON："


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def load_all_notes():
    pool = SK2._as_notes(json.loads(P.NOTES_POOL80.read_text(encoding="utf-8")))
    return {n["note_id"]: n for n in pool}


def fold_blob(notes_orig, k_eval):
    """评估折 k 的笔记：用折 1−k 的 r15 渲染，去掉 support/status。"""
    skel = {n["note_id"]: n for n in json.loads((SKEL / f"fold{1-k_eval}" / "notes_pool80_skeleton_v3.json").read_text(encoding="utf-8"))["notes"]}
    meta = json.loads((SKEL / f"fold{1-k_eval}" / "meta.json").read_text(encoding="utf-8"))
    assert meta["fit_fold"] == 1 - k_eval and meta["apply_fold"] == k_eval
    return {"notes": [E2.fold_note(notes_orig[i], skel[i]["text_rendered_v3"]) for i in notes_orig]}


def split_user(user: str):
    a = user.index(NOTE_HEAD) + len(NOTE_HEAD)
    b = user.index(TASK_HEAD, a)
    return user[:a], user[a:b], user[b:]


def mask_available(tail: str):
    """把任务JSON 中 available_note_ids 的值替换为占位符，返回 (掩码后文本, 原值)。"""
    key = '"available_note_ids": '
    i = tail.index(key) + len(key)
    j = tail.index("]", i) + 1
    return tail[:i] + "<MASKED>" + tail[j:], json.loads(tail[i:j])


def line_diff(a: str, b: str):
    import difflib
    return list(difflib.unified_diff(a.splitlines(), b.splitlines(), "give_all", "no_notes", lineterm="", n=0))


def analyze_fold(k, notes_orig, train_ids, outdir):
    held_preds = json.loads(FOLDS[k].read_text(encoding="utf-8"))
    held = list(held_preds)
    dev = [s for s in train_ids if s not in set(held)]
    evf = EvidenceModel().fit(dev)
    blob = fold_blob(notes_orig, k)
    give = C3.CDASystemV3(evf, blob, client=None, use_notes=True)
    none = C3.CDASystemV3(evf, {"notes": []}, client=None, use_notes=False)
    need = C3.route_need(give, held_preds, held)
    stats = {"fold": k, "n_held": len(held), "routed": len(need), "need_call": 0,
             "notes_fit_fold": 1 - k, "both_same_outside_notes_raw": 0, "diff_only_in_available_note_ids": 0,
             "diff_elsewhere": 0, "give_notes_count_hist": {}, "examples": []}
    per_case = []
    for sid in need:
        rg = give.build_request(sid, held_preds[sid])
        rn = none.build_request(sid, held_preds[sid])
        if not rg["need_call"]:
            assert not rn["need_call"]
            continue
        assert rn["need_call"]
        stats["need_call"] += 1
        mg, mn = give.messages(rg), none.messages(rn)
        sys_same = mg[0] == mn[0]
        pg, ng, tg = split_user(mg[1]["content"])
        pn, nn, tn = split_user(mn[1]["content"])
        raw_same = sys_same and pg == pn and tg == tn
        mg_tail, ids_g = mask_available(tg)
        mn_tail, ids_n = mask_available(tn)
        masked_same = sys_same and pg == pn and mg_tail == mn_tail
        stats["both_same_outside_notes_raw"] += int(raw_same)
        if masked_same and not raw_same:
            stats["diff_only_in_available_note_ids"] += 1
        if not masked_same:
            stats["diff_elsewhere"] += 1
        c = str(len(ids_g))
        stats["give_notes_count_hist"][c] = stats["give_notes_count_hist"].get(c, 0) + 1
        per_case.append({"sid": sid, "n_notes_given": len(ids_g), "raw_same": raw_same, "masked_same": masked_same})
        if len(stats["examples"]) < 2:
            d = line_diff(pg + "\n<<笔记段>>\n" + tg, pn + "\n<<笔记段>>\n" + tn)
            stats["examples"].append({
                "sid": sid, "system_same": sys_same,
                "give_all_notes_offered": ids_g, "no_notes_offered": ids_n,
                "give_notes_section_sha256": sha(ng), "no_notes_section": nn,
                "diff_outside_notes_raw": d,
                "masked_same_outside_notes": masked_same,
                "prompt_give_sha256": sha(json.dumps(mg, ensure_ascii=False)),
                "prompt_none_sha256": sha(json.dumps(mn, ensure_ascii=False)),
            })
            (outdir / f"sample_fold{k}_{sid}_give_all.txt").write_text(
                "SYSTEM:\n" + mg[0]["content"] + "\n\nUSER:\n" + mg[1]["content"], encoding="utf-8")
            (outdir / f"sample_fold{k}_{sid}_no_notes.txt").write_text(
                "SYSTEM:\n" + mn[0]["content"] + "\n\nUSER:\n" + mn[1]["content"], encoding="utf-8")
    stats["per_case"] = per_case
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, required=True)
    args = ap.parse_args()
    if args.outdir.exists():
        raise SystemExit(f"拒绝覆盖 {args.outdir}")
    args.outdir.mkdir(parents=True)
    train_ids = read_train_ids()
    notes = load_all_notes()
    folds = {k: analyze_fold(k, notes, train_ids, args.outdir) for k in (0, 1)}
    nc0, nc1 = folds[0]["need_call"], folds[1]["need_call"]
    give_all = nc0 + nc1
    none_f0 = nc0
    plan = {
        "step1_no_notes_fold0": none_f0,
        "step2_item1_give_all_fold0": nc0,
        "step3_item1_give_all_fold1": nc1,
        "expected_total": none_f0 + give_all,
        "worst_total_retry_once_each": 2 * (none_f0 + give_all),
    }
    def cum(x): return USED + x
    budget = {
        "used_now": USED, "cap": CAP, "stop_line": STOP, "final_eval_reserve": FINAL_RESERVE,
        "expected": {"calls": plan["expected_total"], "cum_after": cum(plan["expected_total"]),
                     "under_stop_line": cum(plan["expected_total"]) <= STOP,
                     "margin_to_stop_line": STOP - cum(plan["expected_total"]),
                     "under_cap": cum(plan["expected_total"]) <= CAP},
        "worst": {"calls": plan["worst_total_retry_once_each"], "cum_after": cum(plan["worst_total_retry_once_each"]),
                  "under_stop_line": cum(plan["worst_total_retry_once_each"]) <= STOP,
                  "under_cap": cum(plan["worst_total_retry_once_each"]) <= CAP},
        "worst_calls_that_fit_under_stop_line": STOP - USED,
        "sequential": [],
    }
    run = USED
    for name, n in (("step1_no_notes_fold0", none_f0), ("step2_item1_give_all_fold0", nc0), ("step3_item1_give_all_fold1", nc1)):
        exp_after = run + n
        worst_after = run + 2 * n
        budget["sequential"].append({"step": name, "expected_calls": n, "cum_expected_after": exp_after,
                                     "cum_worst_after_if_prev_expected": worst_after,
                                     "expected_within_stop_line": exp_after <= STOP,
                                     "worst_within_stop_line": worst_after <= STOP})
        run = exp_after
    stop_record_draft = {
        "fields": ["stage(step1_no_notes_fold0 / step2_item1_give_all_fold0 / step3_item1_give_all_fold1)",
                   "stopped_at_sid", "stopped_at_index_in_stage", "n_done_in_stage", "n_total_in_stage",
                   "budget_used_at_stop", "stop_line(=3320)", "reason(budget_stop_line / exhausted / completed)",
                   "pending_sids"],
        "file": "<outdir>/budget_stop.json（草案；未实现）",
    }
    summary = {"api_calls": 0, "test_split_read": False,
               "folds": {str(k): {kk: vv for kk, vv in v.items() if kk != "per_case"} for k, v in folds.items()},
               "plan": plan, "budget": budget, "stop_record_draft": stop_record_draft,
               "code_draft_changes": [
                   "DDx_v2_实验/code/budget.py L43：if _count + n > CALL_BUDGET: → if _count + n > min(CALL_BUDGET, STOP_LINE)（不改 v2 原件，改为 v3 侧包装 budget_v3.py）",
                   "code/cda_infer_v3.py L540：捕获 BudgetExhausted 时写 budget_stop.json（含 stopped_at_sid 等字段），并把未完成病例标 llm_status=not_run_budget",
               ]}
    (args.outdir / "estimate_r3.json").write_text(json.dumps({"summary": summary, "per_case": {str(k): v["per_case"] for k, v in folds.items()}}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
