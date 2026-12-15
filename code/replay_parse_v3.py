"""第 1 条离线重放：用 phase2_with_notes 已保存的原始响应验证 cda_infer_v3 的严格解析/状态分流。

不调用大模型（不实例化 LLMClient，不读 key）；不读测试集。
输出目录必须不存在（不覆盖）。
用法：venv-mngs/bin/python -B code/replay_parse_v3.py --outdir results/parse_v3_r1
"""
from __future__ import annotations

import argparse
import collections
import glob
import hashlib
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa: E402
import cda_infer_v3 as C3  # noqa: E402
import eval_oof as EO  # noqa: E402
from evidence import EvidenceModel  # noqa: E402  (v2 code, 只读)
import ast  # noqa: E402

def _load_v2_try_json():
    """从 v2 llm_client.py 源码里原样取出 _try_json/_repair_truncated_json（不导入 openai、不读 key）。"""
    src = (P.V2_CODE / "llm_client.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "LLMClient")
    fns = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ("_try_json", "_repair_truncated_json")]
    assert len(fns) == 2
    mod = ast.Module(body=[ast.ClassDef(name="V2Parser", bases=[], keywords=[], body=fns, decorator_list=[], type_params=[])], type_ignores=[])
    ast.fix_missing_locations(mod)
    ns = {"json": json}  # llm_client.py 模块级 import json；摘取的方法依赖它
    exec(compile(mod, "llm_client.py(v2 原样摘取)", "exec"), ns)
    return ns["V2Parser"]()

_V2P = None

PH2 = P.V2_RESULTS / "phase2_with_notes"
RAW = P.V2_RAW / "phase2_with_notes"


def old_try_json(txt):
    global _V2P
    if _V2P is None:
        _V2P = _load_v2_try_json()
    return _V2P._try_json(txt)


def task_json_from_request(content: str):
    m = re.search(r"任务JSON：(\{.*?\})\n只输出一个JSON", content, re.S)
    return json.loads(m.group(1)) if m else None


def ann_key(pred):
    return sorted((a["species"], a["label"], round(float(a.get("confidence") or 0), 9)) for a in pred.get("annotations") or [])


def old_status(pred, called):
    sm = str(pred.get("summary", ""))
    if called and "PARSE_FAIL" in sm:
        return "called_but_parse_failed"
    if called:
        return "called_ok"
    if "PARSE_FAIL" in sm:
        return "CDAv2_PARSE_FAIL(无调用)"
    return "E1(路由前跳过)"


FAULTS = {
    "truncated": lambda good: good[: max(10, len(good) // 2)],
    "prose_wrapped": lambda good: "以下是结果：\n" + good + "\n以上。",
    "missing_key_axis_R": lambda good: json.dumps({k: v for k, v in json.loads(good).items() if k != "axis_R"}, ensure_ascii=False),
    "array_top_level": lambda good: "[" + good + "]",
    "axis_A_not_array": lambda good: json.dumps({**json.loads(good), "axis_A": "real"}, ensure_ascii=False),
    "empty": lambda good: "",
}


class ScriptedClient:
    """模拟客户端：按脚本返回文本，用于验证在线路径的重试与失败记录，不联网。"""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def chat(self, messages, **kw):
        self.calls.append({"system_head": messages[0]["content"][:20], "meta": kw.get("meta"),
                           "temperature": kw.get("temperature"), "max_tokens": kw.get("max_tokens"),
                           "has_retry_reason": messages[1]["content"].startswith("上一次失败原因")})
        return self.script.pop(0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()
    out = Path(args.outdir)
    if not out.is_absolute():
        out = P.V3_ROOT / out
    if out.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out}")
    out.mkdir(parents=True)

    preds_v2 = json.loads((PH2 / "preds_rep0.json").read_text(encoding="utf-8"))
    sids = list(preds_v2)
    raw_by_sid = collections.defaultdict(list)
    for f in sorted(glob.glob(str(RAW / "*.json"))):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        raw_by_sid[(d.get("meta") or {}).get("sid")].append({"file": Path(f).name, **d})
    calls = [json.loads(l) for l in (RAW / "llm_calls.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    called = {c["meta"]["sid"] for c in calls}

    train_ids = EO.read_train_ids()
    assert set(sids) <= set(train_ids), "phase2 病例必须全部来自训练集"
    ev = EvidenceModel().fit(train_ids)  # phase2 当时用的就是全训练集 E1（run_ddx_v2.phase2_flips L139-141）
    notes_blob = json.loads(P.NOTES_ENRICHED.read_text(encoding="utf-8"))
    sys3 = C3.CDASystemV3(ev, notes_blob, client=None, failure_log=out / "parse_failures.jsonl")
    need = set(C3.route_need(sys3, preds_v2, sids))

    rows, preds_v3 = [], {}
    for sid in sids:
        old = preds_v2[sid]
        o_status = old_status(old, sid in called)
        if sid not in need:
            p3 = C3.skipped_route_pred(old)
            rows.append({"sid": sid, "old_status": o_status, "new_status": "skipped_by_design", "skip_stage": "route",
                         "need_call": False, "in_call_log": sid in called, "pred_equal": True, "task_equal": None})
            preds_v3[sid] = p3
            continue
        req = sys3.build_request(sid, old)
        raws = raw_by_sid.get(sid) or []
        raw1 = raws[0]["response_content"] if raws else None
        rec_task = task_json_from_request(raws[0]["request_messages"][1]["content"]) if raws else None
        task_equal = (rec_task == json.loads(json.dumps(req["tasks"], ensure_ascii=False))) if raws else None
        old_parse_ok = bool(raws) and old_try_json(raw1) is not None
        status, clean, detail = sys3.resolve(req, raw1=raw1, raw2=None, offline=True)
        p3 = sys3.finalize(req, status, clean, detail)
        preds_v3[sid] = p3
        eq = ann_key(p3) == ann_key(old) and p3["gate"] == old["gate"]
        rows.append({"sid": sid, "old_status": o_status, "new_status": status,
                     "skip_stage": (detail or {}).get("skip_stage"), "need_call": req["need_call"],
                     "in_call_log": sid in called, "n_raw_files": len(raws), "old_parse_ok": old_parse_ok,
                     "new_hard_errors": None if status != "parse_fail" else "see parse_failures.jsonl",
                     "schema_warnings": (detail or {}).get("schema_warnings"),
                     "fence_stripped": (detail or {}).get("fence_stripped"),
                     "task_equal": task_equal, "pred_equal": eq,
                     "n_gray": len(req["gray"]), "n_B": len(req["pairs_b"]), "ask_E": req["ask_E"], "ask_R": req["ask_R"]})

    cnt = collections.Counter
    called_rows = [r for r in rows if r["in_call_log"]]
    pf_rows = [r for r in rows if r["old_status"] == "CDAv2_PARSE_FAIL(无调用)"]
    warn_counter = cnt()
    for r in rows:
        for w in r.get("schema_warnings") or []:
            warn_counter[re.sub(r"\[\d+\]", "[i]", w.split(":")[0] + ":" + (w.split(":")[1] if ":" in w else ""))] += 1
    replay = {
        "n_cases": len(rows),
        "old_status_counts": dict(cnt(r["old_status"] for r in rows)),
        "new_status_counts": dict(cnt(r["new_status"] for r in rows)),
        "old_x_new": dict(cnt(f"{r['old_status']} -> {r['new_status']}/{r.get('skip_stage') or '-'}" for r in rows)),
        "called_n": len(called_rows),
        "called_raw_files_total": sum(r.get("n_raw_files", 0) for r in called_rows),
        "called_old_parse_ok": sum(r["old_parse_ok"] for r in called_rows),
        "called_new_called_ok": sum(r["new_status"] == "called_ok" for r in called_rows),
        "regression_old_ok_new_fail": sum(r["old_parse_ok"] and r["new_status"] != "called_ok" for r in called_rows),
        "fence_stripped_n": sum(bool(r.get("fence_stripped")) for r in called_rows),
        "cases_with_schema_warnings": sum(bool(r.get("schema_warnings")) for r in called_rows),
        "schema_warning_types": dict(warn_counter),
        "task_json_equal_to_recorded": sum(r["task_equal"] is True for r in called_rows),
        "old_PF_n": len(pf_rows),
        "old_PF_need_call_false": sum(r["need_call"] is False for r in pf_rows),
        "old_PF_now_skipped_by_design": sum(r["new_status"] == "skipped_by_design" for r in pf_rows),
        "old_PF_in_call_log": sum(r["in_call_log"] for r in pf_rows),
        "pred_equal_all": sum(r["pred_equal"] for r in rows),
        "pred_diff_sids": [r["sid"] for r in rows if not r["pred_equal"]],
        "evidence_thresholds": {"t_p1": ev.t_p1, "t_any": ev.t_any},
    }

    # ---------- 故障注入：离线 + 模拟客户端，验证重试一次与失败单独记录 ----------
    fault_dir = out / "fault_injection"
    fault_dir.mkdir()
    demo_sid = next(r["sid"] for r in rows if r["new_status"] == "called_ok" and not r.get("schema_warnings"))
    demo_req = sys3.build_request(demo_sid, preds_v2[demo_sid])
    good = raw_by_sid[demo_sid][0]["response_content"]
    fi_rows = []
    for name, fn in FAULTS.items():
        bad = fn(good)
        for second in ("good", "bad"):
            sc = ScriptedClient([bad, good if second == "good" else bad])
            s3 = C3.CDASystemV3(ev, notes_blob, client=sc, failure_log=fault_dir / "parse_failures_SYNTHETIC.jsonl")
            st, clean, det = s3.resolve(demo_req, offline=False)
            p = s3.finalize(demo_req, st, clean, det)
            fi_rows.append({"fault": name, "second_attempt": second, "status": st, "n_attempts": det.get("n_attempts"),
                            "requests_made": len(sc.calls), "retry_used_RETRY_SYS": [c["system_head"] for c in sc.calls],
                            "retry_carried_reason": [c["has_retry_reason"] for c in sc.calls],
                            "summary": p["summary"], "fallback": p["fallback"], "needs_review": p["needs_review"],
                            "old_v2_try_json_would_parse": old_try_json(bad) is not None})
    fail_lines = (fault_dir / "parse_failures_SYNTHETIC.jsonl").read_text(encoding="utf-8").splitlines()
    fault = {"demo_sid": demo_sid, "note": "合成故障，仅用于验证流程；不是真实模型输出", "rows": fi_rows,
             "failure_log_lines": len(fail_lines),
             "failure_log_fields": sorted(json.loads(fail_lines[0]).keys()) if fail_lines else []}

    # ---------- 训练集折外三套口径（严格+别名） ----------
    gold = EO.load_gold(train_ids)
    e1_oof = EO.merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    hyb_old = dict(e1_oof); hyb_old.update({s: preds_v2[s] for s in sids})
    hyb_new = dict(e1_oof); hyb_new.update({s: preds_v3[s] for s in sids})
    sub = sids
    metrics = {
        "E1_oof_1000": EO.evaluate_preds(e1_oof, gold, train_ids),
        "hybrid_v2status_1000": EO.evaluate_preds(hyb_old, gold, train_ids),
        "hybrid_v3status_1000": EO.evaluate_preds(hyb_new, gold, train_ids),
        "E1_oof_sub160": EO.evaluate_preds(e1_oof, gold, sub),
        "v2_sub160": EO.evaluate_preds(preds_v2, gold, sub),
        "v3_sub160": EO.evaluate_preds(preds_v3, gold, sub),
    }

    def brief(m):
        return {mode: {"4class": m[mode]["case_4class"]["accuracy"], "exact": m[mode]["exact_report"]["accuracy"],
                       "P1_recall": m[mode]["item"]["P1_recall"], "P1_precision": m[mode]["item"]["P1_precision"],
                       "P1_F1": round(m[mode]["item"]["P1_f1"], 4),
                       "P2_recall": m[mode]["item"]["P2_recall"], "P2_precision": m[mode]["item"]["P2_precision"],
                       "P2_F1": round(m[mode]["item"]["P2_f1"], 4)} for mode in ("strict", "alias")}
    metrics_brief = {k: brief(v) for k, v in metrics.items()}

    # ---------- 未来调用次数估算（训练集 1000 例、按折外 E1 路由；不发请求） ----------
    folds_files = [P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1]
    est = {"per_fold": []}
    total_route, total_call = 0, 0
    for fi, fpath in enumerate(folds_files):
        held_preds = json.loads(fpath.read_text(encoding="utf-8"))
        held = list(held_preds)
        dev = [s for s in train_ids if s not in set(held)]
        evf = EvidenceModel().fit(dev)
        chk, _ = evf.predict_cases(held[:50])
        maxdiff = max(abs(chk[s]["scores"][k]["p_p1"] - held_preds[s]["scores"][k]["p_p1"])
                      for s in chk for k in chk[s]["scores"])
        s3 = C3.CDASystemV3(evf, notes_blob, client=None)
        nd = C3.route_need(s3, held_preds, held)
        ncall = sum(1 for s in nd if s3.build_request(s, held_preds[s])["need_call"])
        est["per_fold"].append({"fold_file": fpath.name, "n_held": len(held), "t_p1": evf.t_p1, "t_any": evf.t_any,
                                "refit_score_maxdiff_first50": maxdiff, "routed": len(nd), "need_call": ncall})
        total_route += len(nd); total_call += ncall
    n_ok = replay["called_new_called_ok"]; n_called = replay["called_n"]
    p_upper = 3 / n_called if n_called else None  # 0 失败时的 95% 上界（三分之一法则）
    est.update({
        "routed_total": total_route, "need_call_total": total_call,
        "formula": "调用数 = N_call × (1 + p_fail)；N_call=路由进入且 gray/B/ask_E/ask_R 任一非空的病例数；p_fail=首轮严格解析失败率；最坏 2×N_call",
        "p_fail_observed": f"{n_called - n_ok}/{n_called}", "p_fail_95upper_rule_of_3": p_upper,
        "expected_calls_p0": total_call, "expected_calls_p_upper": math.ceil(total_call * (1 + (p_upper or 0))),
        "worst_case_calls": 2 * total_call,
        "budget": {"used": 2515, "cap": 3600, "remaining": 1085},
        "note": "llm_client.chat 每次 chat() 记 1 次预算；其内部 5xx/429 传输重试不额外计数（实际 HTTP 请求可能多于计数）。",
    })

    def dump(name, obj):
        p = out / name
        if p.exists():
            raise SystemExit(f"拒绝覆盖：{p}")
        p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")

    dump("replay_cases.json", rows)
    dump("replay_summary.json", replay)
    dump("preds_v3_replay_sub160.json", preds_v3)
    dump("fault_injection/fault_injection_summary.json", fault)
    dump("metrics_train_oof.json", {"brief": metrics_brief, "full": metrics,
                                    "caveat": "phase2_with_notes 的 160 例是按金标挑出的最差病例，且当时 E1 用全训练集拟合（非折外）；"
                                              "hybrid 只在这 160 例上替换，其余 840 例为 E1 折外。"})
    dump("call_estimate.json", est)
    if not (out / "parse_failures.jsonl").exists():
        (out / "parse_failures.jsonl").write_text("", encoding="utf-8")
    meta = {"api_calls": 0, "test_split_read": False, "code_sha256": {
        n: hashlib.sha256((P.V3_ROOT / "code" / n).read_bytes()).hexdigest()
        for n in ("cda_infer_v3.py", "replay_parse_v3.py")}}
    dump("run_meta.json", meta)
    print(json.dumps({"replay": {k: v for k, v in replay.items() if k != "pred_diff_sids"},
                      "pred_diff_n": len(replay["pred_diff_sids"]),
                      "fault": [(r["fault"], r["second_attempt"], r["status"], r["requests_made"], r["old_v2_try_json_would_parse"]) for r in fi_rows],
                      "fail_log_lines": fault["failure_log_lines"],
                      "metrics": metrics_brief, "estimate": {k: v for k, v in est.items() if k != "budget"}},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
