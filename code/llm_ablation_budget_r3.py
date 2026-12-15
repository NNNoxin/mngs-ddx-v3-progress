"""估算 r3：按监督员最新顺序算三档数字与 Coco 的备选 A/B/C。零调用、不读测试集。
输入：results/llm_ablation_estimate_r3/estimate_r3.json（每折 need_call）。
"""
import argparse, json
from pathlib import Path

USED, CAP, STOP, RESERVE = 2515, 3600, 3320, 280
REMAIN0 = CAP - USED  # 1085


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--est", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.out.exists():
        raise SystemExit("拒绝覆盖")
    s = json.loads(a.est.read_text(encoding="utf-8"))["summary"]
    f0, f1 = s["folds"]["0"]["need_call"], s["folds"]["1"]["need_call"]
    item1 = f0 + f1
    out = {"used_now": USED, "cap": CAP, "stop_line": STOP, "final_eval_reserve_worst": RESERVE,
           "remaining_now": REMAIN0, "fold0_need_call": f0, "fold1_need_call": f1, "item1_need_call": item1}
    tiers = {}
    for name, u1 in (("expected_646", item1), ("p95_upper_664", 664), ("worst_1292_capped_by_stop_line", 1292)):
        cum = USED + u1
        stopped = cum > STOP
        cum_eff = min(cum, STOP)
        left = STOP - cum_eff  # = 1085 - 第1条实际用量(受停止线截断) - 280
        tiers[name] = {"item1_calls": u1, "cum_after_item1_uncapped": cum, "item1_stopped_by_stop_line": stopped,
                       "cum_after_item1": cum_eff, "left_for_no_notes_arm": left,
                       "no_notes_pairs_fold0_max": f0, "no_notes_pairs_runnable": min(left, f0),
                       "no_notes_pairs_runnable_worst_retry": min(left // 2, f0)}
    out["tiers_main_plan_item1_first"] = tiers
    # 备选
    alt = {}
    # A：不给臂先跑 300，第 1 条跑到 3320 停
    a_none = f0
    cum_a = USED + a_none
    left_a = STOP - cum_a
    alt["A_no_notes_first_then_item1_until_3320"] = {
        "no_notes_calls": a_none, "cum_after_no_notes": cum_a,
        "item1_calls_allowed_before_3320": left_a, "item1_expected_needed": item1,
        "item1_cases_unfinished_expected": item1 - left_a,
        "item1_cases_done_expected_by_fold": {"fold0_done": min(left_a, f0), "fold1_done": max(0, left_a - f0)},
        "stop_position_note": f"第 1 条按折 0 → 折 1 顺序执行；期望下停在折 1 的第 {left_a - f0 + 1} 个需调模型病例（折 1 共 {f1} 个），具体 sid 取决于运行时病例顺序，须写入 budget_stop.json",
        "no_notes_worst_retry_calls": 2 * a_none, "item1_allowed_if_no_notes_worst": STOP - (USED + 2 * a_none),
    }
    # B：不给臂折 0 的 150 例 + 第 1 条全量 646
    b_none = 150
    b_tot = b_none + item1
    alt["B_no_notes_150_plus_item1_646"] = {
        "calls_expected": b_tot, "cum_after": USED + b_tot, "within_stop_line": USED + b_tot <= STOP,
        "margin_to_stop_line": STOP - (USED + b_tot),
        "worst_retry_calls": 2 * b_tot, "worst_cum": USED + 2 * b_tot, "worst_within_stop_line": USED + 2 * b_tot <= STOP,
        "note": "150 例为折 0 全部 300 例的一半；配对样本只有折 0 的一半",
    }
    # C：提高上限，监督员完整方案 646 + 300
    c_tot = item1 + f0
    alt["C_raise_cap_full_646_plus_300"] = {
        "calls_expected": c_tot, "cum_after": USED + c_tot,
        "cap_needed_expected_keep_reserve280": USED + c_tot + RESERVE,
        "worst_retry_calls": 2 * c_tot, "worst_cum": USED + 2 * c_tot,
        "cap_needed_worst_keep_reserve280": USED + 2 * c_tot + RESERVE,
        "current_cap": CAP,
    }
    out["alternatives"] = alt
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
