"""【r2 补充：与 entry_guard_tests_r3e.py 仅差下面两处 ENTRY/ROOT，以及本段说明】r3e 入口真跑护栏 + 账本 的反向测试。全程假 client 或在 client 创建前就拒跑；不调用大模型、不读 key、不碰 DDx_v2_实验/。

每个场景以子进程运行入口 code/run_cda_v3_notesgate_entry_r3e.py，记录：命令、退出码、stderr 首个 [GUARD_REFUSED] 行、是否创建了输出目录、账本行数。
两臂（give / nogive）各跑一遍。产物：results/entry_r3e/guard_tests/（拒绝覆盖已有目录）。

场景：
 T1 缺 --budget-used-start（真跑模式，假 client）→ 应拒跑 退出码 3 G1
 T2 budget=None（真跑模式，假 client，测试开关注入）→ 应拒跑 3 G4
 T3 非法值：abc / -5 / 2515.5 / 空串 / 十进制以外 → 3 G2；3601、3320 → 3 G3
 T4 合法值 2515 放行（退出码 0），账本行数 = 假 client 调用数 = 最终累计 − 2515
 T5 起始值小于账本已记录累计 → 3 G5；用 api_ledger_v3.py --print-next-start 读出的值放行（0）
 T6 测试开关误用：--dry-run 同时 --test-inject-budget-none → 3 G0
 T7 干跑不受影响：干跑缺 --budget-used-start 仍是 argparse 退出码 2（与 r3d_v2 一致）；干跑给 2515 放行（0）
 T8 真跑模式（不带 --dry-run、不带测试开关，即真 client 路径）缺值 / 非法值 → 在创建 client 之前拒跑（3），确认没有 llm_client 加载痕迹（stderr 无 Traceback）
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
V3 = HERE.parent
PY = sys.executable
ENTRY = str(HERE / "run_cda_v3_notesgate_entry_r3e_guarded_nobyte_r1.py")  # r2 补充：改测守卫版入口
ENTRY_V2 = str(HERE / "run_cda_v3_notesgate_entry_r3d_v2.py")
LEDGER_TOOL = str(HERE / "api_ledger_v3.py")
ROOT = V3 / "results" / "entry_guard_tests_r3e_guarded_nobyte_r1"  # r2 补充：新输出目录，原目录不覆盖
if ROOT.exists():
    raise SystemExit(f"拒绝覆盖已有目录：{ROOT}")
(ROOT / "runs").mkdir(parents=True)
TEST_LEDGER = ROOT / "ledger_for_T5.jsonl"
results = []


def run(sid, argv, expect_code, expect_text=None, ledger=None, outdir=None, entry=ENTRY):
    p = subprocess.run([PY, "-B", entry] + argv, capture_output=True, text=True, cwd=str(V3))
    (ROOT / f"{sid}.stdout.txt").write_text(p.stdout, encoding="utf-8")
    (ROOT / f"{sid}.stderr.txt").write_text(p.stderr, encoding="utf-8")
    guard = next((l for l in p.stderr.splitlines() if l.startswith("[GUARD_REFUSED]")), None)
    err_line = guard or (p.stderr.strip().splitlines()[-1] if p.stderr.strip() else "")
    created = Path(outdir).exists() if outdir else None
    n_led = len([l for l in Path(ledger).read_text(encoding="utf-8").splitlines() if l.strip()]) if ledger and Path(ledger).exists() else 0
    ok = (p.returncode == expect_code) and (expect_text is None or expect_text in p.stderr)
    r = {"id": sid, "argv": argv, "exit_code": p.returncode, "expected_exit": expect_code, "expect_text": expect_text,
         "error_text": err_line, "outdir_created": created, "ledger_lines_after": n_led, "pass": ok,
         "has_traceback": "Traceback" in p.stderr}
    if p.returncode == 0:
        try:
            s = json.loads(p.stdout)
            r["summary"] = {"fake_client_calls": s.get("fake_client_calls"), **(s.get("ledger_summary") or {}), "mode": s.get("mode")}
        except Exception:  # noqa: BLE001
            r["summary"] = None
    results.append(r)
    return r


for arm in ("give", "nogive"):
    extra = ["--folds", "0"] if arm == "give" else ["--nogive-n", "20"]
    def od(name): return str(ROOT / "runs" / f"{arm}_{name}")
    # T1
    run(f"T1_{arm}_missing_start", ["--arm", arm, "--outdir", od("T1"), "--test-fake-in-real-mode", "--ledger", str(TEST_LEDGER)] + extra,
        3, "G1_MISSING_START", TEST_LEDGER, od("T1"))
    # T2
    run(f"T2_{arm}_budget_none", ["--arm", arm, "--outdir", od("T2"), "--test-fake-in-real-mode", "--test-inject-budget-none",
                                  "--budget-used-start", "2515", "--ledger", str(TEST_LEDGER)] + extra,
        3, "G4_BUDGET_MISSING", TEST_LEDGER, od("T2"))
    # T3
    for tag, val, code in [("abc", "abc", "G2_ILLEGAL_START"), ("neg5", "-5", "G2_ILLEGAL_START"), ("float", "2515.5", "G2_ILLEGAL_START"),
                           ("empty", "", "G2_ILLEGAL_START"), ("hex", "0x9d3", "G2_ILLEGAL_START"), ("over_cap", "3601", "G3_START_OUT_OF_RANGE"),
                           ("at_stopline", "3320", "G3_START_OUT_OF_RANGE"), ("huge", "99999999", "G2_ILLEGAL_START")]:
        run(f"T3_{arm}_illegal_{tag}", ["--arm", arm, "--outdir", od("T3" + tag), "--test-fake-in-real-mode", "--budget-used-start", val,
                                        "--ledger", str(TEST_LEDGER)] + extra, 3, code, TEST_LEDGER, od("T3" + tag))
    # T4（合法值放行；独立账本，便于核对行数）
    led4 = ROOT / f"ledger_T4_{arm}.jsonl"
    r4 = run(f"T4_{arm}_legal_2515", ["--arm", arm, "--outdir", od("T4"), "--test-fake-in-real-mode", "--budget-used-start", "2515",
                                       "--ledger", str(led4)] + extra, 0, None, led4, od("T4"))
    # T5：账本已有记录 → 小于账本拒跑；用工具读出的值放行
    run(f"T5_{arm}_below_ledger", ["--arm", arm, "--outdir", od("T5a"), "--test-fake-in-real-mode", "--budget-used-start", "2515",
                                    "--ledger", str(led4)] + extra, 3, "G5_START_BELOW_LEDGER", led4, od("T5a"))
    nxt = subprocess.run([PY, "-B", LEDGER_TOOL, "--ledger", str(led4), "--print-next-start"], capture_output=True, text=True).stdout.strip()
    results.append({"id": f"T5_{arm}_ledger_tool_next_start", "value": nxt, "pass": nxt.isdigit()})
    run(f"T5_{arm}_from_ledger_next_start", ["--arm", arm, "--outdir", od("T5b"), "--test-fake-in-real-mode", "--budget-used-start", nxt,
                                              "--ledger", str(led4)] + extra, 0, None, led4, od("T5b"))
    # T6
    run(f"T6_{arm}_hook_misuse", ["--arm", arm, "--outdir", od("T6"), "--dry-run", "--test-inject-budget-none", "--budget-used-start", "2515"] + extra,
        3, "G0_TEST_HOOK", None, od("T6"))
    # T7 干跑
    r_old = run(f"T7_{arm}_dry_missing_start_r3e", ["--arm", arm, "--outdir", od("T7a"), "--dry-run"] + extra, 2, "required", None, od("T7a"))
    r_v2 = run(f"T7_{arm}_dry_missing_start_r3d_v2_reference", ["--arm", arm, "--outdir", od("T7v2"), "--dry-run"], 2, "required", None, od("T7v2"), entry=ENTRY_V2)
    run(f"T7_{arm}_dry_2515", ["--arm", arm, "--outdir", od("T7b"), "--dry-run", "--budget-used-start", "2515"] + extra, 0, None,
        ROOT / "runs" / f"{arm}_T7b" / "api_ledger_dry.jsonl", od("T7b"))
    # T8 真 client 路径：只测拒绝（不会走到 client 创建）
    for tag, argv, code in [("missing", [], "G1_MISSING_START"), ("illegal_abc", ["--budget-used-start", "abc"], "G2_ILLEGAL_START"),
                            ("illegal_neg", ["--budget-used-start", "-1"], "G2_ILLEGAL_START")]:
        run(f"T8_{arm}_realpath_{tag}", ["--arm", arm, "--outdir", od("T8" + tag)] + argv + extra, 3, code, None, od("T8" + tag))

summary = {"n_scenarios": len(results), "n_pass": sum(1 for r in results if r["pass"]), "all_pass": all(r["pass"] for r in results), "results": results}
(ROOT / "guard_tests_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({k: summary[k] for k in ("n_scenarios", "n_pass", "all_pass")}, ensure_ascii=False))
for r in results:
    print(("PASS " if r["pass"] else "FAIL ") + r["id"], "exit=", r.get("exit_code"), (r.get("error_text") or "")[:110], r.get("summary") or "")
sys.exit(0 if summary["all_pass"] else 1)
