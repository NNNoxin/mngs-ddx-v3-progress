"""第 5 条 r2：逐条笔记 LLM 消融的调用数估算（零调用、零请求、不读 key、不读测试集）。

设计（只估算，不执行）：
  臂「给 X」：该病例提示词里只放笔记 X（经 retrieve_notes_v2 检索到才会出现）；
  臂「不给」：提示词里「（无笔记）」。两臂同模型、同温度、同 max_tokens、同 v3 严格解析。
  受影响病例 = 需调模型（need_call：路由进入且 gray/B/ask_E/ask_R 任一非空，其余为 skipped_by_design 不调模型）
               且 笔记 X 被检索到（offered）。未被检索到的病例，两臂提示词逐字相同，无需调用。
  更严格口径 task_match：另要求该笔记所属轴的任务在任务JSON里确实被问到
     （轴 E→axis_E 非空；轴 R→axis_R 非空；轴 A/C→笔记单位与 axis_A 单位相交；轴 B→单位出现在 axis_B 配对里）。
  评估折 k 的笔记文字用在折 1-k 上拟合的 r15 fills 渲染（results/skeleton_v3_r15_perfold/fold{1-k}/），
  E1 基线分数用折 1-k 重拟合（与 E1 折外预测同源，refit 与保存值最大差见 summary）。
  渲染时去掉笔记头里的 support= / status= 等全训练集统计（只保留 note_id、轴、pair 与 fold 渲染的文字）。
"""
from __future__ import annotations

import argparse
import copy
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa: E402
import cda_infer_v3 as C3  # noqa: E402
import stats_skeleton_v2 as SK2  # noqa: E402
import stats_skeleton_v3_r14 as R14  # noqa: E402
from evidence import EvidenceModel  # noqa: E402  (v2 只读)
from notes_v2 import retrieve_notes_v2  # noqa: E402
from eval_oof import read_train_ids  # noqa: E402

GATE6 = ["N-E-case_neg_vs_pos", "N-R-17a358de0b", "N-R-a72db1c79c", "N-R-9d410cb0cc", "N-R-3db6dedd4b", "N-R-e34c464dd8"]
EXTRA = ["N-A-a332f78db8"]  # r14 去 CRP 版，单独一行（不在门禁 6 条内）
FOLDS = {0: P.PHASE1_E1_FOLD0, 1: P.PHASE1_E1_FOLD1}
SKEL = P.RESULTS / "skeleton_v3_r15_perfold"
BAD_MARKS = ("[待核对数字已删除]", "[训练集无法推导")


def set_field(note, field, text):
    import re
    if field == "decision_rule.text":
        note["decision_rule"]["text"] = text
    elif field == "llm_why":
        note["llm_why"] = text
    elif (m := re.fullmatch(r"shared_similarities\[(\d+)\]", field)):
        note["shared_similarities"][int(m.group(1))] = text
    elif (m := re.fullmatch(r"interaction_rules\[(\d+)\]\.(if|then)", field)):
        note["interaction_rules"][int(m.group(1))][m.group(2)] = text
    else:
        raise SystemExit(f"未知字段 {field}")


def fold_note(orig, rendered):
    n = copy.deepcopy(orig)
    for field, text in rendered.items():
        set_field(n, field, text)
    dr = n.setdefault("decision_rule", {})
    for k in ("support_n", "net_flips", "beneficial_flips", "harmful_flips"):
        dr[k] = None  # 全训练集统计不进提示词
    dr["status"] = "candidate"
    return n


def load_notes():
    pool = SK2._as_notes(json.loads(P.NOTES_POOL80.read_text(encoding="utf-8")))
    R14.R14_LOG.clear()
    pool = R14.r14_strip_crp(pool)
    d = {n["note_id"]: n for n in pool}
    for i in GATE6 + EXTRA:
        assert i in d, i
    return d


def task_match(note, tasks):
    ax = note.get("axis")
    units = set((note.get("index") or {}).get("ontology_unit_ids") or [])
    pair = note.get("differential_pair") or ""
    if ax == "E":
        return tasks.get("axis_E") is not None
    if ax == "R":
        return tasks.get("axis_R") is not None
    gray_units = {t["unit"] for t in tasks.get("axis_A") or []}
    b_units = {x["unit"] for t in tasks.get("axis_B") or [] for x in (t["A"], t["B"])}
    if ax in ("A", "C"):
        return bool(units & gray_units)
    if ax == "B":
        return bool((units | {u for u in b_units if u in pair}) & b_units)
    return False


def analyze_fold(k, notes_orig, train_ids):
    held_preds = json.loads(FOLDS[k].read_text(encoding="utf-8"))
    held = list(held_preds)
    dev = [s for s in train_ids if s not in set(held)]
    evf = EvidenceModel().fit(dev)
    chk, _ = evf.predict_cases(held[:50])
    maxdiff = max(abs(chk[s]["scores"][kk]["p_p1"] - held_preds[s]["scores"][kk]["p_p1"]) for s in chk for kk in chk[s]["scores"])
    s3 = C3.CDASystemV3(evf, {"notes": []}, client=None, use_notes=False)
    need = C3.route_need(s3, held_preds, held)
    skel = {n["note_id"]: n for n in json.loads((SKEL / f"fold{1-k}" / "notes_pool80_skeleton_v3.json").read_text(encoding="utf-8"))["notes"]}
    meta = json.loads((SKEL / f"fold{1-k}" / "meta.json").read_text(encoding="utf-8"))
    assert meta["fit_fold"] == 1 - k and meta["apply_fold"] == k
    reqs = {}
    for sid in need:
        r = s3.build_request(sid, held_preds[sid])
        if r["need_call"]:
            reqs[sid] = r
    per = {}
    for nid in GATE6 + EXTRA:
        note = fold_note(notes_orig[nid], skel[nid]["text_rendered_v3"])
        marks = {f: [m for m in BAD_MARKS if m in t] for f, t in skel[nid]["text_rendered_v3"].items()
                 if f in ("decision_rule.text",) or f.startswith("shared_similarities[") and int(f[-2]) < 3
                 or f.startswith("interaction_rules[") and int(f[len("interaction_rules["):f.index("]")]) < 2}
        marks = {f: v for f, v in marks.items() if v}
        offered, matched = [], []
        for sid, r in reqs.items():
            keys = [t["unit"] for t in r["tasks"]["axis_A"]] + [x["unit"] for t in r["tasks"]["axis_B"] for x in (t["A"], t["B"])]
            ns = retrieve_notes_v2({"notes": [note]}, set(keys), top_k=8)
            if ns:
                offered.append(sid)
                if task_match(note, r["tasks"]):
                    matched.append(sid)
        per[nid] = {"axis": note.get("axis"), "offered": sorted(offered), "task_match": sorted(matched),
                    "residual_marks_in_prompt_fields": marks}
    return {"fold": k, "n_held": len(held), "routed": len(need), "need_call": len(reqs),
            "skipped_by_design_route": len(held) - len(need), "skipped_by_design_predict": len(need) - len(reqs),
            "refit_maxdiff_first50": maxdiff, "notes_fit_fold": 1 - k, "per_note": per}


def tiers(fold_res, key, nsample=30, seed=42):
    """返回 {note: n}、共享不给臂数、三档调用数（精确，无失败；最坏 x2）。"""
    per = fold_res["per_note"]
    ids = {n: per[n][key] for n in per}
    gate = [n for n in GATE6]
    union_all = sorted(set().union(*[set(ids[n]) for n in gate + EXTRA]))
    union_gate = sorted(set().union(*[set(ids[n]) for n in gate]))
    rng = random.Random(seed)
    samp = {n: sorted(rng.sample(ids[n], min(nsample, len(ids[n])))) for n in per}
    su_gate = sorted(set().union(*[set(samp[n]) for n in gate]))
    su_all = sorted(set().union(*[set(samp[n]) for n in gate + EXTRA]))
    out = {
        "per_note_n": {n: len(ids[n]) for n in per},
        "union_gate6": len(union_gate), "union_gate6_plus_NA": len(union_all),
        "full": {
            "independent_gate6": sum(2 * len(ids[n]) for n in gate),
            "independent_gate6_plus_NA": sum(2 * len(ids[n]) for n in gate + EXTRA),
            "shared_nogive_gate6": sum(len(ids[n]) for n in gate) + len(union_gate),
            "shared_nogive_gate6_plus_NA": sum(len(ids[n]) for n in gate + EXTRA) + len(union_all),
        },
        "sample": {"n_per_note": nsample, "seed": seed,
                   "per_note_n": {n: len(samp[n]) for n in per},
                   "union_gate6": len(su_gate), "union_gate6_plus_NA": len(su_all),
                   "independent_gate6": sum(2 * len(samp[n]) for n in gate),
                   "independent_gate6_plus_NA": sum(2 * len(samp[n]) for n in gate + EXTRA),
                   "shared_nogive_gate6": sum(len(samp[n]) for n in gate) + len(su_gate),
                   "shared_nogive_gate6_plus_NA": sum(len(samp[n]) for n in gate + EXTRA) + len(su_all)},
    }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, required=True)
    args = ap.parse_args()
    if args.outdir.exists():
        raise SystemExit(f"拒绝覆盖 {args.outdir}")
    train_ids = read_train_ids()
    notes = load_notes()
    res = {k: analyze_fold(k, notes, train_ids) for k in (0, 1)}
    summary = {"api_calls": 0, "test_split_read": False, "folds": {}, "reuse_check": {}}
    for k, fr in res.items():
        summary["folds"][str(k)] = {
            "meta": {kk: vv for kk, vv in fr.items() if kk != "per_note"},
            "offered": tiers(fr, "offered"), "task_match": tiers(fr, "task_match"),
            "residual_marks": {n: v["residual_marks_in_prompt_fields"] for n, v in fr["per_note"].items()},
            "axis": {n: v["axis"] for n, v in fr["per_note"].items()},
        }
    for key in ("offered", "task_match"):
        both = {}
        for field in ("independent_gate6", "independent_gate6_plus_NA", "shared_nogive_gate6", "shared_nogive_gate6_plus_NA"):
            both[field] = sum(summary["folds"][str(k)][key]["full"][field] for k in (0, 1))
        summary[f"both_folds_{key}"] = both
    # 不给臂可否复用已有推理：逐项比对
    v2 = (P.V2_CODE / "cda_infer_v2.py").read_text(encoding="utf-8")
    v3 = (P.V3_ROOT / "code" / "cda_infer_v3.py").read_text(encoding="utf-8")
    runner = (P.V2_CODE / "run_ddx_v2.py").read_text(encoding="utf-8")
    summary["reuse_check"] = {
        "v2_system_prompt_equal_v3": C3.STRICT_SYS == (v2.split('PAIR_SYS = """')[1].split('"""')[0]),
        "v2_PAIR_SYS_present": 'PAIR_SYS = """' in v2,
        "v3_prompt_version": C3.PROMPT_VERSION,
        "v2_no_notes_run_case_source": "run_ddx_v2.py: run_cda_v2('A_no_notes', ..., case_ids=test_ids ...)" if "run_cda_v2('A_no_notes', ev, {'notes': []}, case_ids=test_ids" in runner else "UNKNOWN",
        "v2_phase2_run": "phase2_with_notes：160 例按金标挑出的最差病例，带笔记，E1 用全训练集拟合（非折外）",
        "v2_temperature": "LLMClient 默认 0.3，chat_json 不覆盖",
        "v3_temperature": "第 1 次 0.3 / max_tokens 3000；第 2 次 0.0 / 2000（cda_infer_v3._one_attempt）",
        "top_p": "v2、v3 都不传（服务端默认），无差异",
        "parse": "v2: chat_json(json_mode=True) + _try_json 截断修补 + 内部最多 4+1 次重请求；v3: json_mode=False + strict_parse，不修补",
        "conclusion": "不可复用：系统提示、用户提示模板、解析、E1 基线分数（全训练集拟合 vs 折外）、病例集合（A_no_notes 在测试集）均不同；"
                      "训练集上不存在 v3 提示词的无笔记推理。",
    }
    args.outdir.mkdir(parents=True)
    (args.outdir / "estimate.json").write_text(json.dumps({"summary": summary, "detail": {str(k): {n: {kk: vv for kk, vv in d.items()} for n, d in fr["per_note"].items()} for k, fr in res.items()}}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
