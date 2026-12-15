"""第 1 条真跑与第 5 条两臂（给笔记 / 不给笔记）的唯一入口，r3d 版。

为什么是新文件：按「不覆盖已有文件」规则，r3c 的守卫 code/run_cda_v3_notesgate.py 原样保留；本文件是它的扩写版，
之后真跑只允许用本文件。原 code/cda_infer_v3.py、code/cda_infer_v3_notesgate.py 均不改。

包含：
1. 按折渲染 rendered_blob_for_fold(k)：评折 k 用折 1−k 的 r15 渲染文字（skeleton_v3_r15_perfold/fold{1-k}），
   并去掉 support 统计与 status（decision_rule 的 support_n/net_flips/beneficial_flips/harmful_flips 置 None，status 置 candidate）。
   逻辑与 notesgate_dryrun_r3b.py L34–44 相同，搬入本入口；不 import 旧入口 cda_infer_v3。
2. E1 按折重拟合：评折 k 用折 1−k 的训练集病例拟合 EvidenceModel，再对折 k 预测。
   两折划分由训练集金标准用 eval_oof.stratified_folds(seed=42) 重建，不读 DDx_v2_实验/results/。
3. 门禁白名单断言：推理实现 cda_infer_v3_notesgate_stop（notesgate + 停止线）在检索后与拼消息时断言；
   本入口在运行前、运行后对每例 offered_note_ids 再断言一次。
4. 停止线 3320：走 budget_v3（不 import v2 的 budget）。每次请求尝试前 charge(1)；到线抛 BudgetStopLine，
   写 <outdir>/budget_stop.json（sid、折、已用次数、时间等）。budget_used_start 必须由调用方显式给出。
5. 「不给」臂：arm="nogive"，use_notes=False，病例取 r3b 固定顺序 results/llm_ablation_estimate_r3b/nogive_fold0_order.json
   （种子 20261216，折 0 的 300 例需调模型病例），可用 --nogive-n 只取前 N 例。
6. 干跑：--dry-run 用假 client（不联网、不导入 llm_client、不读 key），走与真跑完全相同的 run_arm()。

真跑会调用大模型，须经批准；本文件不读不打印 key。
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa: E402
import notes_v3 as N3  # noqa: E402
import budget_v3 as BV3  # noqa: E402
import eval_oof as EO  # noqa: E402
import stats_skeleton_v3_r14 as R14  # noqa: E402
from evidence import EvidenceModel  # noqa: E402

IMPL_NAME = "cda_infer_v3_notesgate_stop.py"
FORBIDDEN_LOADED = ("cda_infer_v3.py", "cda_infer_v3_notesgate.py")
SKEL = P.RESULTS / "skeleton_v3_r15_perfold"
STRUCT = P.RESULTS / "skeleton_v2_final" / "notes_pool80_skeleton_v2.json"
NOGIVE_ORDER = P.RESULTS / "llm_ablation_estimate_r3b" / "nogive_fold0_order.json"


class OldEntryRefused(RuntimeError):
    pass


def check_entry(module) -> None:
    name = Path(getattr(module, "__file__", "") or "").name
    if name != IMPL_NAME:
        raise OldEntryRefused(f"推理实现来自 {name!r}，只允许 {IMPL_NAME}")
    for m in list(sys.modules.values()):
        f = getattr(m, "__file__", None)
        if f and Path(f).name in FORBIDDEN_LOADED:
            raise OldEntryRefused(f"进程中已加载 {Path(f).name}，拒绝运行")


def load_impl():
    import cda_infer_v3_notesgate_stop as impl
    check_entry(impl)
    return impl


# ---------------- 1. 按折渲染 ----------------
def _set_field(note, field, text):
    if field == "decision_rule.text":
        note["decision_rule"]["text"] = text
    elif field == "llm_why":
        note["llm_why"] = text
    elif (m := re.fullmatch(r"shared_similarities\[(\d+)\]", field)):
        note["shared_similarities"][int(m.group(1))] = text
    elif (m := re.fullmatch(r"interaction_rules\[(\d+)\]\.(if|then)", field)):
        note["interaction_rules"][int(m.group(1))][m.group(2)] = text
    else:
        raise KeyError(f"未知渲染字段 {field}")


def _fold_note(orig, rendered):
    n = copy.deepcopy(orig)
    for field, text in rendered.items():
        _set_field(n, field, text)
    dr = n.setdefault("decision_rule", {})
    for k in ("support_n", "net_flips", "beneficial_flips", "harmful_flips"):
        dr[k] = None  # 全训练集统计不进提示词
    dr["status"] = "candidate"
    return n


def rendered_blob_for_fold(k_eval: int) -> dict:
    """评折 k 用折 1−k 的 r15 渲染。"""
    struct = json.loads(STRUCT.read_text(encoding="utf-8"))
    struct = struct["notes"] if isinstance(struct, dict) else struct
    R14.R14_LOG.clear()
    struct = R14.r14_strip_crp(copy.deepcopy(struct))
    orig = {n["note_id"]: n for n in struct}
    src = SKEL / f"fold{1 - k_eval}"
    skel = {n["note_id"]: n for n in json.loads((src / "notes_pool80_skeleton_v3.json").read_text(encoding="utf-8"))["notes"]}
    meta = json.loads((src / "meta.json").read_text(encoding="utf-8"))
    assert meta["fit_fold"] == 1 - k_eval and meta["apply_fold"] == k_eval, meta
    return {"notes": [_fold_note(orig[i], skel[i]["text_rendered_v3"]) for i in orig]}


# ---------------- 2. 折划分与按折 E1 ----------------
def rebuild_folds(train_ids):
    gold = EO.load_gold(train_ids)
    pats = {s: EO.pattern_of_detail(gold[s]["P1"], gold[s]["P2"]) for s in train_ids}
    return EO.stratified_folds(train_ids, pats, n_folds=2, seed=42)


def prepare_fold(k: int, train_ids, folds) -> dict:
    held = list(folds[k])
    dev = [s for s in train_ids if s not in set(held)]
    ev = EvidenceModel().fit(dev)          # E1 用折 1−k 拟合
    base, _ = ev.predict_cases(held)
    return {"fold": k, "held": held, "dev_n": len(dev), "evidence": ev, "base": base,
            "blob": rendered_blob_for_fold(k), "t_p1": ev.t_p1, "t_any": ev.t_any}


# ---------------- 3–5. 运行一臂 ----------------
def run_arm(out_dir, arm: str, budget_used_start: int, client=None, threads: int = 4,
            nogive_n: int | None = None, folds_to_run=(0, 1)) -> dict:
    """arm: 'give'（第 1 条，两折全部病例）或 'nogive'（第 5 条不给臂，折 0 固定顺序）。
    client=None 时才延迟导入 llm_client（真跑）；干跑传入假 client。"""
    impl = load_impl()
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out_dir}")
    if arm not in ("give", "nogive"):
        raise ValueError(arm)
    if budget_used_start is None:
        raise SystemExit("必须显式给出 budget_used_start（当前累计 API 用量）")
    out_dir.mkdir(parents=True)
    train_ids = EO.read_train_ids()
    folds = rebuild_folds(train_ids)
    fold_of = {s: k for k in (0, 1) for s in folds[k]}
    budget = BV3.BudgetV3(int(budget_used_start))
    if client is None:
        from llm_client import LLMClient  # 延迟导入：干跑不触发
        client = LLMClient(run_tag=f"v3_{out_dir.name}_{arm}")

    if arm == "give":
        plan = [(k, None) for k in folds_to_run]
    else:
        order = json.loads(NOGIVE_ORDER.read_text(encoding="utf-8"))
        assert order["seed"] == 20261216 and order["fold"] == 0
        ids = [x["sid"] if isinstance(x, dict) else x for x in order["order"]]; ids = ids[: nogive_n] if nogive_n else ids
        plan = [(0, ids)]

    summary = {"arm": arm, "impl": IMPL_NAME, "budget_used_start": int(budget_used_start),
               "stop_line": budget.limit, "folds": {}, "stopped": False, "api_client": type(client).__name__}
    all_rows = []
    stop_written = False
    for k, subset in plan:
        pf = prepare_fold(k, train_ids, folds)
        use_notes = arm == "give"
        sys3 = impl.CDASystemV3(pf["evidence"], pf["blob"], client, use_notes=use_notes,
                                failure_log=out_dir / f"fold{k}" / "parse_failures.jsonl",
                                budget=budget, fold_of=fold_of)
        routed = impl.route_need(sys3, pf["base"], pf["held"])
        if subset is None:
            case_ids = pf["held"]
            todo = [s for s in case_ids if s in set(routed)]
        else:
            assert set(subset) <= set(routed), "不给臂顺序中有未路由病例"
            case_ids = list(subset)
            todo = list(subset)
        preds = {sid: impl.skipped_route_pred(pf["base"][sid]) for sid in case_ids if sid not in set(todo)}
        # 运行前断言：每例提示词里的笔记都在白名单内（不给臂应为空）
        pre = {}
        for sid in todo:
            req = sys3.build_request(sid, pf["base"][sid])
            ids = list(req["note_ids"]) + list(req["tasks"].get("available_note_ids") or [])
            N3.assert_notes_allowed(ids)
            if not use_notes:
                assert not ids, (sid, ids)
            pre[sid] = {"note_ids": list(req["note_ids"]), "need_call": bool(req["need_call"])}
        stopped = False
        with ThreadPoolExecutor(max_workers=threads) as ex:
            futs = {ex.submit(sys3.predict_one, sid, pf["base"][sid]): sid for sid in todo}
            for fut in as_completed(futs):
                sid = futs[fut]
                try:
                    preds[sid] = fut.result()
                except Exception as e:  # noqa: BLE001
                    if e.__class__.__name__ in ("BudgetStopLine", "BudgetExhausted"):
                        stopped = True
                        continue
                    raise
        not_run = []
        for sid in todo:
            if sid not in preds:
                p = dict(pf["base"][sid])
                p.update({"llm_status": "not_run_budget", "fallback": "E1", "needs_review": True,
                          "prompt_version": impl.PROMPT_VERSION, "summary": "CDAv3_NOT_RUN_BUDGET"})
                preds[sid] = p
                not_run.append(sid)
        fd = out_dir / f"fold{k}"
        fd.mkdir(parents=True, exist_ok=True)
        (fd / "preds.json").write_text(json.dumps(preds, ensure_ascii=False), encoding="utf-8")
        (fd / "call_log.json").write_text(json.dumps(sys3.call_log, ensure_ascii=False), encoding="utf-8")
        from collections import Counter
        st = dict(Counter(p.get("llm_status") for p in preds.values()))
        # 每例笔记（运行前构造的提示词）
        for sid in todo:
            offered = ((preds[sid].get("trace") or {}).get("offered_note_ids"))
            all_rows.append({"sid": sid, "fold": k, "arm": arm, "note_ids": pre[sid]["note_ids"],
                             "n_notes": len(pre[sid]["note_ids"]), "need_call": pre[sid]["need_call"],
                             "llm_status": preds[sid].get("llm_status"),
                             "offered_after_run": offered})
            if offered is not None:
                N3.assert_notes_allowed(list(offered))
        summary["folds"][str(k)] = {"n_held": len(pf["held"]), "dev_n": pf["dev_n"], "routed": len(routed),
                                    "n_in_arm": len(case_ids), "todo": len(todo),
                                    "need_call": sum(1 for s in todo if pre[s]["need_call"]),
                                    "status": st, "notes_render_from": f"skeleton_v3_r15_perfold/fold{1 - k}",
                                    "t_p1": pf["t_p1"], "t_any": pf["t_any"]}
        if (stopped or not_run) and not stop_written:
            ev0 = sys3.stop_events[0] if sys3.stop_events else {}
            order_idx = {s: i for i, s in enumerate(todo)}
            stop = {"stage": f"{arm}_fold{k}", "arm": arm, "stopped_at_sid": ev0.get("sid"),
                    "fold": ev0.get("fold", k), "attempt_refused": ev0.get("attempt"),
                    "stopped_at_index_in_fold": order_idx.get(ev0.get("sid")),
                    "budget_used_at_stop": ev0.get("budget_used", budget.used),
                    "budget_used_start": int(budget_used_start), "budget_used_end_local_counter": budget.used,
                    "stop_line": budget.limit, "time": ev0.get("time") or time.strftime("%Y-%m-%d %H:%M:%S%z"),
                    "reason": "budget_stop_line",
                    "n_not_run_budget": len(not_run), "pending_sids": sorted(not_run),
                    "all_stop_events": sys3.stop_events,
                    "note": "并发执行：stopped_at_sid 是第一个被停止线拒绝的请求所属病例；其后已在途的请求可能仍完成。"}
            (out_dir / "budget_stop.json").write_text(json.dumps(stop, ensure_ascii=False, indent=2), encoding="utf-8")
            stop_written = True
            summary["stopped"] = True
        if stopped or not_run:
            break  # 到线后不再进入下一折
    summary["budget_used_end_local_counter"] = budget.used
    called = [r for r in all_rows if r["need_call"]]
    summary["per_case_rows"] = len(all_rows)
    summary["need_call_total"] = len(called)
    (out_dir / "per_case_notes.json").write_text(json.dumps(all_rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "run_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


# ---------------- 6. 干跑用假 client ----------------
class FakeClient:
    """离线假 client：按任务JSON生成合法（或非法）回答，不联网。"""

    def __init__(self, mode="ok"):
        self.mode = mode
        self.calls = 0

    def chat(self, messages, **kw):
        self.calls += 1
        if self.mode == "bad":
            return "not json"
        user = messages[-1]["content"]
        m = re.search(r"任务JSON：(.*?)\n严格按此结构输出", user, re.S)
        t = json.loads(m.group(1))
        ans = {"axis_A": [], "axis_C": [], "axis_B": [], "axis_E": None, "axis_R": None, "used_note_ids": []}
        for x in t["axis_A"]:
            ans["axis_A"].append({"unit": x["unit"], "winner": "background", "confidence": 0.5, "why_winner": "", "why_not_other": ""})
        for x in t["axis_C"]:
            ans["axis_C"].append({"unit": x["unit"], "winner": "P2", "confidence": 0.5, "why_winner": "", "why_not_other": ""})
        for x in t["axis_B"]:
            ans["axis_B"].append({"A": x["A"]["unit"], "B": x["B"]["unit"], "winner": "A", "confidence": 0.5, "why_winner": "", "why_not_other": ""})
        if t["axis_E"] is not None:
            ans["axis_E"] = {"winner": "negative", "confidence": 0.5, "why_winner": "", "why_not_other": ""}
        if t["axis_R"] is not None:
            ans["axis_R"] = {"winner": "negative", "confidence": 0.5}
        return json.dumps(ans, ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, required=True)
    ap.add_argument("--arm", choices=("give", "nogive"), required=True)
    ap.add_argument("--budget-used-start", type=int, required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--nogive-n", type=int, default=None)
    ap.add_argument("--dry-run", action="store_true", help="用假 client，不调用大模型")
    ap.add_argument("--fake-mode", choices=("ok", "bad"), default="ok")
    a = ap.parse_args()
    client = FakeClient(a.fake_mode) if a.dry_run else None
    s = run_arm(a.outdir, a.arm, a.budget_used_start, client=client, threads=a.threads, nogive_n=a.nogive_n)
    s["dry_run"] = a.dry_run
    s["fake_client_calls"] = getattr(client, "calls", None)
    print(json.dumps(s, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
