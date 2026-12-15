"""候选冻结清单 r2g 生成器（新文件；r2 生成器 freeze_manifest_v3_r2.py 保留不改）。

做法：读取当前候选清单 results/item11_freeze_r2/freeze_manifest_r2f_20261216_042552.json，
  1) 逐个重新计算其中 files 的 sha256，与清单记录比对（只读 DDx_v3_优化 内文件）；
  2) 追加 r3 白名单相关文件（白名单、守卫 r3、三个 _guarded_r3 副本、反向测试产物）与本说明文件；
  3) 写入「终评只认 r2，r1 停用」与终评命令原文；
  4) 状态仍为候选：等监督员复跑通过后再出最终冻结清单 r3。
测试集划分/金标/训练划分/E1 phase1 的 sha 沿用 r2f 里从交接清单取得的记录，不打开原文件。
"""
import datetime as dt, hashlib, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
TZ = dt.timezone(dt.timedelta(hours=8))
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
SRC = ROOT / "results/item11_freeze_r2/freeze_manifest_r2f_20261216_042552.json"
base = json.loads(SRC.read_text(encoding="utf-8"))
mism = [f["path"] for f in base["files"] if sha(ROOT / f["path"]) != f["sha256"]]
if mism:
    raise SystemExit(f"[中止] r2f 清单内文件 sha 已变化：{mism}")
extra = [
    ("局限③独立说明", "说明_终评只认r2_r1停用_局限3_r1.md"),
    ("v2 训练集折外白名单 r3", "config/v2_train_oof_whitelist_r3.json"),
    ("v2 白名单 r3b（notes_for_test role 说明，待监督员裁定）", "config/v2_train_oof_whitelist_r3b_role说明.json"),
    ("开发守卫 r3（白名单）", "code/test_guard_v3_r3.py"),
    ("骨架 r15 白名单守卫副本", "code/stats_skeleton_v3_r15_perfold_guarded_r3.py"),
    ("事实门禁 v2 白名单守卫副本", "code/fact_gate_v2_guarded_r3.py"),
    ("笔记对照 v2 白名单守卫副本", "code/notes_contrast_oof_v2_guarded_r3.py"),
    ("白名单反向测试产物（64 项）", "results/item11_whitelist_r3/whitelist_negtest_r3b.json"),
    ("候选清单 r2g 生成器", "code/freeze_manifest_candidate_r2g.py"),
]
files = list(base["files"])
have = {f["path"] for f in files}
for role, rel in extra:
    if rel in have:
        continue
    p = ROOT / rel
    b = p.read_bytes()
    files.append({"role": role, "path": rel, "sha256": hashlib.sha256(b).hexdigest(),
                  "lines": b.decode("utf-8").count("\n"), "bytes": len(b),
                  "mtime_asia_shanghai": dt.datetime.fromtimestamp(p.stat().st_mtime, TZ).strftime("%Y-%m-%d %H:%M:%S"), "opened": True})
CMD = '/workspace/mngs-takeover/venv-mngs/bin/python -B code/final_eval_test_once_v3_r2.py --manifest <最终冻结清单> --banned-ops config/final_eval_banned_ops_item11_r2.json --system-entry "<方案名>=<测试集预测文件>" --confirm-final-eval'
blob = dict(base)
blob.update({
    "manifest": "item11_freeze_manifest_candidate_r2g",
    "generated_at_asia_shanghai": dt.datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"),
    "status": "候选冻结清单（r2g）：不是最终冻结。第 1 条真跑与第 5 条给/不给对照尚未完成；等监督员复跑通过后才出最终冻结清单 r3。",
    "based_on": {"path": "results/item11_freeze_r2/freeze_manifest_r2f_20261216_042552.json", "sha256": sha(SRC), "files_sha_rechecked": True, "mismatch": mism},
    "final_eval_script_policy": {
        "statement": "终评只认 code/final_eval_test_once_v3_r2.py，r1 停用。（终评只许用 r2，r1 作废）",
        "r2_sha256": sha(ROOT / "code/final_eval_test_once_v3_r2.py"),
        "r1_path": "code/final_eval_test_once_v3.py",
        "r1_sha256": sha(ROOT / "code/final_eval_test_once_v3.py"),
        "r1_handling": "不删、不改，仅停用",
        "statement_file": "说明_终评只认r2_r1停用_局限3_r1.md",
    },
    "final_eval_command_verbatim": CMD,
    "limitation_7": "v2 笔记生成脚本记为局限，不出守卫版；条件：v3 任何一步都不调用它，以后要调用先出守卫版。",
    "n_files": len(files),
    "files": files,
})
outdir = ROOT / "results/item11_freeze_r2g"
outdir.mkdir(parents=True, exist_ok=True)
out = outdir / f"freeze_manifest_candidate_r2g_{dt.datetime.now(TZ).strftime('%Y%m%d_%H%M%S')}.json"
if out.exists():
    raise SystemExit(f"[拒绝覆盖] {out}")
out.write_text(json.dumps(blob, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"wrote": str(out), "sha256": sha(out), "n_files": len(files), "mismatch": mism}, ensure_ascii=False, indent=2))
