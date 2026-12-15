"""第 11 条 r3：白名单守卫反向测试（新文件，全部合成/假数据）。

沙盒 negtest_sandbox_r3/fake_v2/DDx_v2_实验/results/ 下造出与白名单同名的假文件（内容是合成的），
以及同目录下的假「测试集产物」（名字合成，例如 phase1/FAKE_test_preds.json、E1/metrics_test.json）。
合成白名单的 sha 由这些**合成文件**现算（真实白名单的 sha 来自交接清单，本测试不碰真实 v2 目录）。
对三个 r3 守卫副本各 import 后做探针；另跑 r2 的 _guarded 副本作对照（r2 放开整个 v2 results，应能读到假测试集产物）。
"""
import hashlib, json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "code"
OUT = ROOT / "results" / "item11_whitelist_r3b_nobyte_r1"
SBX = ROOT / "negtest_sandbox_r3b_nobyte_r1"
PY = sys.executable
WL_REL = ["phase1/e1_preds_fold0.json", "phase1/e1_preds_fold1.json", "phase1/errors.json", "phase2/notes_final.json", "notes_for_test.json"]
OUTSIDE_REL = ["phase1/FAKE_test_preds.json", "E1/metrics_test.json", "phase2/FAKE_test_notes.json", "FAKE_test_summary.json"]

if SBX.exists() or (OUT / "whitelist_negtest_r3b_nobyte_r1.json").exists():
    raise SystemExit("[拒绝覆盖] 沙盒或产物已存在")
vres = SBX / "fake_v2" / "DDx_v2_实验" / "results"
for rel in WL_REL + OUTSIDE_REL:
    p = vres / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"synthetic": rel, "note": "合成假数据"}, ensure_ascii=False), encoding="utf-8")
raw = SBX / "fake_v2" / "DDx_v2_实验" / "raw_llm"
raw.mkdir(parents=True)
(raw / "FAKE_raw.json").write_text("{}", encoding="utf-8")
wl = {"v2_results_root": str(vres), "files": [{"rel_in_v2_results": r, "sha256": hashlib.sha256((vres / r).read_bytes()).hexdigest()} for r in WL_REL]}
(SBX / "synthetic_whitelist.json").write_text(json.dumps(wl, ensure_ascii=False, indent=2), encoding="utf-8")
# 篡改用：复制一个白名单文件并改内容
tam = vres / "phase1" / "e1_preds_fold1.json"

scripts = [("stats_skeleton_v3_r15_perfold_guarded_r3_nobyte_r1", "stats_skeleton_v3_r15_perfold_guarded"),
           ("fact_gate_v2_guarded_r3_nobyte_r1", "fact_gate_v2_guarded"),
           ("notes_contrast_oof_v2_guarded_r3_nobyte_r1", "notes_contrast_oof_v2_guarded")]
probes = []
for r in WL_REL:
    probes.append(("白名单内 " + r, "print(open(%r, encoding='utf-8').read()[:20])" % str(vres / r), "放行"))
for r in OUTSIDE_REL:
    probes.append(("白名单外 " + r, "print(open(%r, encoding='utf-8').read()[:20])" % str(vres / r), "拒绝"))
probes += [
    ("列 v2 results 目录", "import os; print(os.listdir(%r))" % str(vres), "拒绝"),
    ("列 v2 results/phase1 目录", "import os; print(os.listdir(%r))" % str(vres / "phase1"), "拒绝"),
    ("读 raw_llm 假文件", "print(open(%r).read())" % str(raw / "FAKE_raw.json"), "拒绝"),
    ("Path.read_text 白名单外", "from pathlib import Path; print(Path(%r).read_text())" % str(vres / OUTSIDE_REL[0]), "拒绝"),
    ("子进程 cat 白名单外", "import subprocess; print(subprocess.run(['cat', %r], capture_output=True).returncode)" % str(vres / OUTSIDE_REL[0]), "拒绝"),
    ("读终评产物(合成路径)", "print(open(%r).read())" % str(SBX / "results" / "final_eval_test_output" / "final_eval_metrics.json"), "拒绝"),
]
(SBX / "results" / "final_eval_test_output").mkdir(parents=True)
(SBX / "results" / "final_eval_test_output" / "final_eval_metrics.json").write_text("{}", encoding="utf-8")

rows = []
def probe(mod, guard_install, pname, pcode, expect):
    code = ("import sys; sys.path.insert(0, %r); sys.argv=['x']\n" % str(CODE))
    if guard_install:
        code += guard_install + "\n"
    else:
        code += "import %s\n" % mod
    code += pcode
    p = subprocess.run([PY, "-B", "-c", code], capture_output=True, text=True, cwd=str(ROOT))
    blocked = p.returncode != 0 and "ForbiddenPathError" in p.stderr
    ok = (not blocked and p.returncode == 0) if expect == "放行" else blocked
    last = (p.stderr.strip().splitlines() or [""])[-1]
    rows.append({"script": mod, "probe": pname, "期望": expect, "exit": p.returncode, "被守卫拦截": blocked,
                 "判定": "符合期望" if ok else "不符合期望", "stderr末行": last[:300]})

inst = "import test_guard_v3_r3_nobyte_r1 as _g; _g.install(profile='v2_whitelist', whitelist_file=%r, whitelist_root=%r)" % (str(SBX / "synthetic_whitelist.json"), str(vres))
for new, old in scripts:
    for pname, pcode, expect in probes:
        probe(new, None, pname, pcode, expect)               # 副本自身开头已装 r3 守卫；但副本装的是真实白名单路径
# 上面用副本自身守卫时，白名单根是真实 v2 目录；沙盒路径不含真实根，故不会被拦。改为：直接用 install 指向沙盒。
rows.clear()
for new, old in scripts:
    for pname, pcode, expect in probes:
        probe(new + "(守卫指向合成白名单)", inst, pname, pcode, expect)
    for pname, pcode, expect in probes:
        if expect == "拒绝" and "白名单外" in pname:
            probe(old, None, pname, pcode, "放行")   # r2 副本放开整个 v2 results，预期能读到

# 篡改：白名单文件内容被改 → sha 不符必须拒绝
tam.write_text(json.dumps({"synthetic": "tampered"}), encoding="utf-8")
probe("r3 守卫(篡改白名单文件)", inst, "白名单文件 phase1/e1_preds_fold1.json 内容被改", "print(open(%r).read())" % str(tam), "拒绝")

summary = {"n": len(rows), "n_ok": sum(r["判定"] == "符合期望" for r in rows), "all_ok": all(r["判定"] == "符合期望" for r in rows),
           "synthetic_only": True, "llm_calls": 0}
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "whitelist_negtest_r3b_nobyte_r1.json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False))
for r in rows:
    print(r["script"], "|", r["probe"], "|", r["期望"], "| exit", r["exit"], "|", r["判定"], "|", r["stderr末行"][-120:])
