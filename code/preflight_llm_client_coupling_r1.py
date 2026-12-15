"""preflight_r1：合成复现「真跑入口 + v2 llm_client」在 strict 守卫下的行为。全程合成沙盒，0 次 API，不联网，不读真 key，不碰真实 DDx_v2_实验/。
做法：把 v2 的 llm_client.py、budget.py **原文**（只读这两个文件，在 DDx_v2_实验/code/ 内）复制进沙盒的假 DDx_v2_实验/code/，
配假 paths.py（根指向沙盒）、桩 openai.py（只计数、不联网）、假 results/api_budget.json（calls=7）。
对照两种：A 装 strict 守卫（= 守卫版入口的真跑路径）；B 不装守卫（= 原件入口 r3e 的真跑路径）。
"""
import json, os, shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
V2CODE = ROOT.parent / "DDx_v2_实验" / "code"
SBX = ROOT / "negtest_sandbox_preflight_r1"
OUT = ROOT / "results" / "preflight_llm_client_coupling_r1"
if SBX.exists() or OUT.exists():
    raise SystemExit("[拒绝覆盖]")
v2 = SBX / "DDx_v2_实验"
(v2 / "code").mkdir(parents=True); (v2 / "results").mkdir(); (v2 / "raw_llm").mkdir(); OUT.mkdir(parents=True)
for f in ("llm_client.py", "budget.py"):
    shutil.copyfile(V2CODE / f, v2 / "code" / f)
(v2 / "code" / "paths.py").write_text(
    "from pathlib import Path\nROOT = Path(%r)\nKEYFILE = ROOT / 'FAKE_KEYFILE_NOT_USED'\nRAW_LLM = ROOT / 'raw_llm'\nSF_BASE = 'http://invalid.invalid/v1'\nSF_MODEL = 'fake'\nCALL_BUDGET = 3600\n" % str(v2), encoding="utf-8")
(v2 / "code" / "openai.py").write_text(
    "STUB_CALLS = 0\nclass RateLimitError(Exception): pass\nclass APIStatusError(Exception): status_code = None\n"
    "class _R:\n    class _C:\n        finish_reason='stop'\n        class message: content='{}'\n    choices=[_C()]\n    def model_dump(self): return {}\n"
    "class OpenAI:\n    def __init__(self, **k):\n        self.chat = self\n        self.completions = self\n"
    "    def create(self, **k):\n        global STUB_CALLS\n        STUB_CALLS += 1\n        return _R()\n", encoding="utf-8")
(v2 / "results" / "api_budget.json").write_text(json.dumps({"calls": 7, "budget": 3600}), encoding="utf-8")
GUARD = "import sys; sys.dont_write_bytecode = True; sys.path.insert(0, %r); sys.path.insert(0, %r)\n" % (str(v2 / "code"), str(ROOT / "code"))
body = r'''
import json, os
os.environ["SILICONFLOW_API_KEY"] = "FAKE-KEY-NOT-REAL"
import llm_client, budget, openai
res = {"budget_counter_after_import(v2 api_budget.json 里是 7)": budget.current()}
c = llm_client.LLMClient(run_tag="v3_preflight_probe")
res["raw_llm_subdir_created_by_LLMClient_init"] = os.path.isdir(%r)
try:
    c.chat([{"role": "user", "content": "x"}], meta={"sid": "S"})
    res["chat"] = "returned"
except BaseException as e:
    res["chat"] = type(e).__name__ + ": " + str(e)[:200]
res["stub_network_calls"] = openai.STUB_CALLS
res["api_budget_json_after"] = open(%r, "rb").read().decode() if False else None
print("RESULT=" + json.dumps(res, ensure_ascii=False))
''' % (str(v2 / "raw_llm" / "v3_preflight_probe"), str(v2 / "results" / "api_budget.json"))
out = {}
for tag, g in (("A_strict_guard", 'import test_guard_v3_r2 as _g; _g.install(profile="strict")\n'), ("B_no_guard", "")):
    p = subprocess.run([sys.executable, "-B", "-c", GUARD + g + body], capture_output=True, text=True, cwd=str(ROOT))
    line = next((l for l in p.stdout.splitlines() if l.startswith("RESULT=")), None)
    r = json.loads(line[7:]) if line else {"stdout": p.stdout[-300:], "stderr": p.stderr[-400:]}
    r["exit"] = p.returncode
    r["api_budget_json_text_after_run"] = (v2 / "results" / "api_budget.json").read_text(encoding="utf-8")
    r["raw_llm_files_after_run"] = sorted(str(x.relative_to(v2)) for x in (v2 / "raw_llm").rglob("*"))
    out[tag] = r
    # 重置沙盒状态，保证 B 不受 A 影响
    (v2 / "results" / "api_budget.json").write_text(json.dumps({"calls": 7, "budget": 3600}), encoding="utf-8")
    shutil.rmtree(v2 / "raw_llm" / "v3_preflight_probe", ignore_errors=True)
(OUT / "preflight_result.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=1))
