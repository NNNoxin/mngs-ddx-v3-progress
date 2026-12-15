"""入口守卫自检（不调用大模型、不读 key、不读测试集）。"""
import argparse, json, sys, types
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_cda_v3_notesgate as G  # noqa: E402

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--outdir", type=Path, required=True); a = ap.parse_args()
    if a.outdir.exists(): raise SystemExit("拒绝覆盖")
    res = {"api_calls": 0, "tests": []}
    impl = G.load_entry()
    res["tests"].append({"name": "新入口可加载且通过守卫", "pass": Path(impl.__file__).name == G.ENTRY_NAME, "impl_file": Path(impl.__file__).name})
    fake_old = types.ModuleType("fake_old"); fake_old.__file__ = "/x/code/cda_infer_v3.py"
    try:
        G.check_entry(fake_old); ok = False
    except G.OldEntryRefused: ok = True
    res["tests"].append({"name": "推理实现来自旧入口 cda_infer_v3.py 时拒绝", "pass": ok})
    import cda_infer_v3  # noqa: F401  模拟旧入口被加载
    try:
        G.load_entry(); ok2 = False
    except G.OldEntryRefused: ok2 = True
    res["tests"].append({"name": "进程中已加载旧入口时拒绝", "pass": ok2})
    res["llm_client_imported"] = "llm_client" in sys.modules
    res["all_pass"] = all(t["pass"] for t in res["tests"]) and not res["llm_client_imported"]
    a.outdir.mkdir(parents=True)
    (a.outdir / "entry_guard_selftest.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
