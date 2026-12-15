"""第 1 条真跑 / 第 5 条两臂（给 / 不给笔记）的唯一入口，r3e 版 = r3d_v2 + 真跑护栏 + 累计账本。

与 code/run_cda_v3_notesgate_entry_r3d_v2.py 的关系：r3d_v2 原样保留（不覆盖）。按折渲染、E1 按折拟合、白名单断言、FakeClient 等
未改动的逻辑直接 import 自 r3d_v2（只有一份渲染逻辑，不复制第二份）；本文件只重写 run_arm → run_arm_r3e 与 main，改动如下：

1. 真跑模式护栏（真跑 = 没有使用 --dry-run，或 client 不是 FakeClient，或测试开关 --test-fake-in-real-mode）：
   以下任一情况直接拒跑，打印 [GUARD_REFUSED] 原因到 stderr，退出码 3，且不创建输出目录、不写账本、不导入 llm_client：
   G1 没给 --budget-used-start；G2 该值不是合法非负整数（须匹配 ^[0-9]{1,6}$，拒绝负数/小数/字母/空串）；
   G3 值 > 3600（超过预算上限）或 >= 3320（已到停止线，无余量）；
   G4 budget 对象为空或不是 BudgetV3，或 budget.used 与起始值不一致、budget.limit 不等于停止线 3320；
   G5 起始值小于账本里已记录的最大累计用量（少报会让停止线实际晚于 3320）；
   G6 推理实现 sys3.budget 不是本入口构造的那个 budget（防止 L274 的 budget=None 静默关停止线）。
   两臂（give / nogive）共用同一个 guard_real_run，在任何分支之前调用。干跑不受影响：行为同 r3d_v2（--budget-used-start 仍须给出、按 int 解析）。
2. 累计账本：每次 client.chat 先追加一行到账本再转发（见 code/api_ledger_v3.py），运行结束（正常 / 停止线 / 异常）在 finally 写汇总 json。
   真跑默认账本 results/entry_r3e/api_ledger_v3.jsonl；干跑默认账本在各自 outdir 内，假调用不会污染真账本。
3. 真跑模式下 client 只经 LedgerClient 包装的 llm_client.LLMClient；本文件不读不打印 key。

本文件不调用大模型（本轮只用假 client 测试）。
"""
import sys; sys.dont_write_bytecode = True  # nobyte_r1：先置标志（不碰文件系统），再装守卫；任何 v2 模块都在 install() 之后才被 import
import test_guard_v3_r2 as _guard; _guard.install(profile="strict")
# r2 守卫版：原件 run_cda_v3_notesgate_entry_r3e.py 保留不改；本文件相对原件只多这 2 行并删去 from __future__ import annotations。

import argparse
import json
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_cda_v3_notesgate_entry_r3d_v2 as V2  # noqa: E402  复用未改动的渲染/折划分/FakeClient
import paths_v3 as P  # noqa: E402
import notes_v3 as N3  # noqa: E402
import budget_v3 as BV3  # noqa: E402
import eval_oof as EO  # noqa: E402
import api_ledger_v3 as AL  # noqa: E402

REAL_LEDGER_DEFAULT = P.RESULTS / "entry_r3e" / "api_ledger_v3.jsonl"
EXIT_GUARD = 3


class GuardRefused(SystemExit):
    def __init__(self, code_id: str, msg: str):
        self.code_id = code_id
        self.msg = msg
        super().__init__(EXIT_GUARD)


def refuse(code_id: str, msg: str):
    print(f"[GUARD_REFUSED] {code_id}: {msg}", file=sys.stderr)
    raise GuardRefused(code_id, msg)


# ---------------- 1. 真跑护栏 ----------------
def validate_start(raw) -> int:
    if raw is None:
        refuse("G1_MISSING_START", "真跑模式必须显式给出 --budget-used-start（当前累计 API 用量），不得缺省")
    if isinstance(raw, bool) or not isinstance(raw, (int, str)):
        refuse("G2_ILLEGAL_START", f"--budget-used-start 类型非法：{type(raw).__name__}")
    s = str(raw).strip()
    if not re.fullmatch(r"[0-9]{1,6}", s):
        refuse("G2_ILLEGAL_START", f"--budget-used-start={raw!r} 不是合法非负整数（只接受十进制数字串，如 2515）")
    v = int(s)
    if v > BV3.CALL_BUDGET:
        refuse("G3_START_OUT_OF_RANGE", f"--budget-used-start={v} 超过预算上限 {BV3.CALL_BUDGET}")
    if v >= BV3.STOP_LINE:
        refuse("G3_START_OUT_OF_RANGE", f"--budget-used-start={v} 已达停止线 {BV3.STOP_LINE}，没有可用余量")
    return v


def guard_real_run(budget, raw_start, ledger_path) -> int:
    """真跑前的全部检查；两臂共用；任何一项不过都拒跑（退出码 3）。返回通过校验的起始用量。"""
    v = validate_start(raw_start)
    if budget is None or not isinstance(budget, BV3.BudgetV3):
        refuse("G4_BUDGET_MISSING", f"budget 为 {budget!r}，停止线未启用；真跑禁止在无停止线时运行")
    if budget.used != v or budget.limit != BV3.STOP_LINE:
        refuse("G4_BUDGET_MISMATCH", f"budget.used={budget.used}/limit={budget.limit} 与起始值 {v}/停止线 {BV3.STOP_LINE} 不一致")
    m = AL.max_cum_used(ledger_path)
    if m is not None and v < m:
        refuse("G5_START_BELOW_LEDGER", f"--budget-used-start={v} 小于账本 {ledger_path} 已记录的累计用量 {m}（少报）")
    return v


def make_budget(used: int, inject_none: bool = False):
    return None if inject_none else BV3.BudgetV3(int(used))


# ---------------- 2–5. 运行一臂 ----------------
def run_arm_r3e(out_dir, arm: str, budget_used_start, client=None, threads: int = 4, nogive_n: int | None = None,
                folds_to_run=(0, 1), ledger_path=None, force_real: bool = False, inject_budget_none: bool = False) -> dict:
    """arm: 'give' | 'nogive'。真跑 = client 为 None / 不是 FakeClient / force_real。"""
    out_dir = Path(out_dir)
    if arm not in ("give", "nogive"):
        raise ValueError(arm)
    real_mode = force_real or client is None or not isinstance(client, V2.FakeClient)
    if inject_budget_none and not (force_real and isinstance(client, V2.FakeClient)):
        refuse("G0_TEST_HOOK", "budget=None 注入只允许在 --test-fake-in-real-mode 下使用")
    if real_mode:
        lp = Path(ledger_path) if ledger_path else REAL_LEDGER_DEFAULT
        if force_real and lp.resolve() == REAL_LEDGER_DEFAULT.resolve():
            refuse("G0_TEST_HOOK", "测试模式（假 client）禁止写真账本路径")
        # 先校验起始值，再构造 budget，再整体 guard（顺序：G1/G2/G3 → 构造 → G4/G5）
        v = validate_start(budget_used_start)
        budget = make_budget(v, inject_budget_none)
        guard_real_run(budget, budget_used_start, lp)
        start = v
    else:
        lp = Path(ledger_path) if ledger_path else out_dir / "api_ledger_dry.jsonl"
        if budget_used_start is None:
            raise SystemExit("必须显式给出 budget_used_start（当前累计 API 用量）")
        start = int(budget_used_start)
        budget = make_budget(start)

    impl = V2.load_impl()
    if out_dir.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out_dir}")
    out_dir.mkdir(parents=True)
    train_ids = EO.read_train_ids()
    folds = V2.rebuild_folds(train_ids)
    fold_of = {s: k for k in (0, 1) for s in folds[k]}
    if client is None:
        from llm_client import LLMClient  # 延迟导入：只有通过全部护栏的真跑才会走到这里
        client = LLMClient(run_tag=f"v3_{out_dir.name}_{arm}")
    run_id = f"r3e_{time.strftime('%Y%m%d_%H%M%S')}_{arm}_{out_dir.name}"
    led = AL.LedgerClient(client, lp, run_id, arm, start, fold_of)

    if arm == "give":
        plan = [(k, None) for k in folds_to_run]
    else:
        order = json.loads(V2.NOGIVE_ORDER.read_text(encoding="utf-8"))
        assert order["seed"] == 20261216 and order["fold"] == 0
        ids = [x["sid"] if isinstance(x, dict) else x for x in order["order"]]
        ids = ids[: nogive_n] if nogive_n else ids
        plan = [(0, ids)]

    summary = {"arm": arm, "impl": V2.IMPL_NAME, "entry": "run_cda_v3_notesgate_entry_r3e.py", "mode": "real" if real_mode else "dry",
               "budget_used_start": start, "stop_line": budget.limit, "folds": {}, "stopped": False,
               "api_client": type(client).__name__, "ledger_path": str(lp), "run_id": run_id}
    all_rows = []
    stop_written = False
    stop_events_n = 0
    ended_by = "completed"
    try:
        for k, subset in plan:
            pf = V2.prepare_fold(k, train_ids, folds)
            use_notes = arm == "give"
            sys3 = impl.CDASystemV3(pf["evidence"], pf["blob"], led, use_notes=use_notes,
                                    failure_log=out_dir / f"fold{k}" / "parse_failures.jsonl",
                                    budget=budget, fold_of=fold_of)
            if real_mode and sys3.budget is not budget:  # G6：推理实现必须带着本入口的 budget
                refuse("G6_IMPL_BUDGET_DETACHED", "推理实现的 budget 不是本入口构造的 budget，停止线会失效")
            routed = impl.route_need(sys3, pf["base"], pf["held"])
            if subset is None:
                case_ids = pf["held"]
                todo = [s for s in case_ids if s in set(routed)]
            else:
                assert set(subset) <= set(routed), "不给臂顺序中有未路由病例"
                case_ids = list(subset)
                todo = list(subset)
            preds = {sid: impl.skipped_route_pred(pf["base"][sid]) for sid in case_ids if sid not in set(todo)}
            pre = {}
            for sid in todo:
                req = sys3.build_request(sid, pf["base"][sid])
                nids = list(req["note_ids"]) + list(req["tasks"].get("available_note_ids") or [])
                N3.assert_notes_allowed(nids)
                if not use_notes:
                    assert not nids, (sid, nids)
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
            st = dict(Counter(p.get("llm_status") for p in preds.values()))
            for sid in todo:
                offered = ((preds[sid].get("trace") or {}).get("offered_note_ids"))
                all_rows.append({"sid": sid, "fold": k, "arm": arm, "note_ids": pre[sid]["note_ids"],
                                 "n_notes": len(pre[sid]["note_ids"]), "need_call": pre[sid]["need_call"],
                                 "llm_status": preds[sid].get("llm_status"), "offered_after_run": offered})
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
                        "budget_used_start": start, "budget_used_end_local_counter": budget.used,
                        "stop_line": budget.limit, "time": ev0.get("time") or time.strftime("%Y-%m-%d %H:%M:%S%z"),
                        "reason": "budget_stop_line", "n_not_run_budget": len(not_run), "pending_sids": sorted(not_run),
                        "all_stop_events": sys3.stop_events,
                        "note": "并发执行：stopped_at_sid 是第一个被停止线拒绝的请求所属病例；其后已在途的请求可能仍完成。"}
                (out_dir / "budget_stop.json").write_text(json.dumps(stop, ensure_ascii=False, indent=2), encoding="utf-8")
                stop_written = True
                summary["stopped"] = True
                ended_by = "stop_line"
            stop_events_n += len(sys3.stop_events)
            if stopped or not_run:
                break
    except BaseException as e:  # 异常退出也要写账本汇总
        ended_by = f"exception:{type(e).__name__}"
        raise
    finally:
        ls = AL.write_run_summary(lp.parent if lp.parent.exists() else out_dir, lp, run_id, arm, summary["mode"], start,
                                  budget.used, summary["stopped"], ended_by, stop_events_n, budget.limit)
        summary["ledger_summary"] = {k2: ls[k2] for k2 in ("n_chat_calls_in_ledger_this_run", "final_cum_used_from_ledger",
                                                          "budget_used_final_in_process", "ledger_equals_budget_counter", "ended_by")}
    summary["budget_used_end_local_counter"] = budget.used
    called = [r for r in all_rows if r["need_call"]]
    summary["per_case_rows"] = len(all_rows)
    summary["need_call_total"] = len(called)
    (out_dir / "per_case_notes.json").write_text(json.dumps(all_rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "run_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, required=True)
    ap.add_argument("--arm", choices=("give", "nogive"), required=True)
    ap.add_argument("--budget-used-start", default=None, help="当前累计 API 用量（非负整数）；真跑必须给，来源见 api_ledger_v3.py --print-next-start")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--nogive-n", type=int, default=None)
    ap.add_argument("--folds", default="0,1", help="仅 give 臂：要跑的折，如 0 或 0,1")
    ap.add_argument("--ledger", type=Path, default=None)
    ap.add_argument("--dry-run", action="store_true", help="用假 client，不调用大模型；不受真跑护栏约束")
    ap.add_argument("--fake-mode", choices=("ok", "bad"), default="ok")
    ap.add_argument("--test-fake-in-real-mode", action="store_true", help="仅测试：假 client + 真跑护栏")
    ap.add_argument("--test-inject-budget-none", action="store_true", help="仅测试：与上一开关合用，把 budget 置 None")
    a = ap.parse_args()
    folds_to_run = tuple(int(x) for x in a.folds.split(","))
    use_fake = a.dry_run or a.test_fake_in_real_mode
    if a.dry_run and a.test_fake_in_real_mode:
        ap.error("--dry-run 与 --test-fake-in-real-mode 不能同时给")
    client = V2.FakeClient(a.fake_mode) if use_fake else None
    start = a.budget_used_start
    if a.dry_run:  # 干跑：行为同 r3d_v2（必给、按 int 解析）
        if start is None:
            ap.error("the following arguments are required: --budget-used-start")
        try:
            start = int(start)
        except ValueError:
            ap.error(f"argument --budget-used-start: invalid int value: {start!r}")
    s = run_arm_r3e(a.outdir, a.arm, start, client=client, threads=a.threads, nogive_n=a.nogive_n,
                    folds_to_run=folds_to_run, ledger_path=a.ledger, force_real=a.test_fake_in_real_mode,
                    inject_budget_none=a.test_inject_budget_none)
    s["dry_run"] = a.dry_run
    s["fake_client_calls"] = getattr(client, "calls", None)
    print(json.dumps(s, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
