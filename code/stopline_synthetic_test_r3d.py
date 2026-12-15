"""停止线 3320 接入主路径的合成测试（零调用：用假 client，不导入 llm_client，不读 key，不读测试集，不打开 v2 results/raw_llm）。

用训练集真实病例走 run_cda_v3_stop 全流程（路由、拼提示词、严格解析、判定），只把大模型换成假 client。
场景：
  S1 起始用量 2515，所有响应合法：应放行 805 次后停在 3320，写出 budget_stop.json。
  S2 起始用量 2515，所有响应非法（触发每例重试一次）：每次尝试都计数，仍停在 3320。
  S3 起始用量 3300，单线程：核对 stopped_at_sid 与顺序。
  S4 不接停止线的 budget=None 路径不受影响（notesgate 原逻辑）——不在此重复。
"""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cda_infer_v3_notesgate_stop as S  # noqa
import notesgate_dryrun_r3b as D  # noqa
import eval_oof as EO  # noqa
from evidence import EvidenceModel  # noqa


class FakeClient:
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


def scenario(name, outdir, start, mode, threads, train_ids, folds):
    held = list(folds[0]) + list(folds[1])
    fold_of = {s: k for k in (0, 1) for s in folds[k]}
    # E1 基线：每例用另一折拟合的模型打分（与折外一致）
    base = {}
    ev_by_fold = {}
    for k in (0, 1):
        dev = [s for s in train_ids if s not in set(folds[k])]
        ev = EvidenceModel().fit(dev)
        ev_by_fold[k] = ev
        p, _ = ev.predict_cases(list(folds[k]))
        base.update(p)
    blob = D.rendered_blob(0)  # 笔记内容不影响停止线；用折 1 渲染的版本
    fc = FakeClient(mode)
    od = outdir / name
    S.run_cda_v3_stop(od, ev_by_fold[0], blob, held, base, threads=threads, budget_used_start=start,
                      fold_of=fold_of, stage=name, client=fc)
    summ = json.loads((od / "status_summary.json").read_text(encoding="utf-8"))
    stop = json.loads((od / "budget_stop.json").read_text(encoding="utf-8")) if (od / "budget_stop.json").exists() else None
    return {"scenario": name, "start": start, "mode": mode, "threads": threads, "fake_client_calls": fc.calls,
            "summary": summ, "budget_stop": stop}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--outdir", type=Path, required=True); a = ap.parse_args()
    if a.outdir.exists(): raise SystemExit("拒绝覆盖")
    a.outdir.mkdir(parents=True)
    train_ids = EO.read_train_ids()
    folds = D.rebuild_folds(train_ids)
    res = []
    res.append(scenario("S1_start2515_ok_threads4", a.outdir, 2515, "ok", 4, train_ids, folds))
    res.append(scenario("S2_start2515_bad_retry_threads4", a.outdir, 2515, "bad", 4, train_ids, folds))
    res.append(scenario("S3_start3300_ok_threads1", a.outdir, 3300, "ok", 1, train_ids, folds))
    checks = []
    for r in res:
        st = r["budget_stop"]
        local_end = r["summary"]["budget_used_end_local_counter"]
        ok = (st is not None and local_end == 3320 and r["fake_client_calls"] == 3320 - r["start"]
              and st["budget_used_at_stop"] == 3320 and st["stopped_at_sid"] is not None
              and r["summary"]["status"].get("not_run_budget", 0) == st["n_not_run_budget"])
        checks.append({"scenario": r["scenario"], "pass": bool(ok), "local_counter_end": local_end,
                       "fake_client_calls": r["fake_client_calls"], "expected_calls": 3320 - r["start"],
                       "stopped_at_sid": st and st["stopped_at_sid"], "fold": st and st["fold"],
                       "n_not_run_budget": st and st["n_not_run_budget"], "status": r["summary"]["status"]})
    out = {"synthetic": True, "api_calls": 0, "checks": checks, "all_pass": all(c["pass"] for c in checks), "scenarios": res}
    (a.outdir / "stopline_synthetic_test.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "scenarios"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
