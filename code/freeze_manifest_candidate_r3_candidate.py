"""候选冻结清单 r3_candidate 生成器（新文件）。
状态：候选（端到端和真跑都未完成）。不是最终冻结；端到端跑完、真跑定方案后另出一份，那一份才算最终冻结、才能给终评用。
做法：以 results/item11_freeze_r2g/freeze_manifest_candidate_r2g_20261216_043708.json 为基础，
  1) 对 r2g 的 45 个 files 在 DDx_v3_优化 内重新计算 sha256 并比对；
  2) 追加 config/v2_train_oof_whitelist_r3c_role_按代码.json 与本生成器；
  3) 写入「终评只许用 r2，r1 作废」及 r2/r1 磁盘重算 sha；三个 _guarded_r3 与 r3c 的磁盘重算 sha；
  4) 保留终评命令三处占位符并标明带占位符不能用于终评；limitation_7 仍记为局限。
测试集划分/金标/训练划分/E1 phase1 的 sha 沿用 r2g 从交接清单取得的记录，不打开原文件；不读 DDx_v2_实验/results/ 与 raw_llm/。
"""
import datetime as dt, hashlib, json, os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
TZ = dt.timezone(dt.timedelta(hours=8))
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
SRC = ROOT / "results/item11_freeze_r2g/freeze_manifest_candidate_r2g_20261216_043708.json"
base = json.loads(SRC.read_text(encoding="utf-8"))
mism = [f["path"] for f in base["files"] if sha(ROOT / f["path"]) != f["sha256"]]
if mism:
    raise SystemExit(f"[中止] r2g 清单内文件 sha 已变化：{mism}")
STATUS = "候选（端到端和真跑都未完成）"
extra = [
    ("v2 白名单 role 说明 r3c（notes_for_test 按 run_ddx_v2.py 代码写明；监督员已裁定保留）", "config/v2_train_oof_whitelist_r3c_role_按代码.json"),
    ("候选清单 r3_candidate 生成器", "code/freeze_manifest_candidate_r3_candidate.py"),
]
files = [dict(f) for f in base["files"]]
have = {f["path"] for f in files}
for role, rel in extra:
    if rel in have:
        continue
    p = ROOT / rel
    b = p.read_bytes()
    files.append({"role": role, "path": rel, "sha256": hashlib.sha256(b).hexdigest(),
                  "lines": b.decode("utf-8").count("\n"), "bytes": len(b),
                  "mtime_asia_shanghai": dt.datetime.fromtimestamp(p.stat().st_mtime, TZ).strftime("%Y-%m-%d %H:%M:%S"), "opened": True})
G3 = ["code/stats_skeleton_v3_r15_perfold_guarded_r3.py", "code/fact_gate_v2_guarded_r3.py", "code/notes_contrast_oof_v2_guarded_r3.py"]
CMD = base["final_eval_command_verbatim"]
for ph in ("<最终冻结清单>", "<方案名>", "<测试集预测文件>"):
    assert ph in CMD, ph
blob = dict(base)
blob.update({
    "manifest": "item11_freeze_manifest_候选_端到端和真跑都未完成_r3_candidate",
    "generated_at_asia_shanghai": dt.datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"),
    "status": STATUS + "。不是最终冻结。三个 r3 副本的真实数据端到端跑与第 1 条/第 5 条真跑都未完成（等孙米子本人批准）；端到端跑完、真跑定下方案后另出一份，那一份才算最终冻结，只有那一份能给终评用。本清单不能用于终评。",
    "not_final_freeze": True,
    "usable_for_final_eval": False,
    "based_on": {"path": "results/item11_freeze_r2g/freeze_manifest_candidate_r2g_20261216_043708.json", "sha256": sha(SRC), "files_sha_rechecked": True, "n_files_in_base": len(base["files"]), "mismatch": mism},
    "final_eval_script_policy": {
        "statement": "终评只许用 r2，r1 作废。",
        "r2_path": "code/final_eval_test_once_v3_r2.py",
        "r2_sha256": sha(ROOT / "code/final_eval_test_once_v3_r2.py"),
        "r2_sha_source": "本生成器对磁盘文件重算",
        "r1_path": "code/final_eval_test_once_v3.py",
        "r1_sha256": sha(ROOT / "code/final_eval_test_once_v3.py"),
        "r1_sha_source": "本生成器对磁盘文件重算",
        "r1_handling": "作废；不删、不改",
        "statement_file": "说明_终评只认r2_r1停用_局限3_r1.md",
    },
    "guarded_r3_copies": [{"path": g, "sha256": sha(ROOT / g), "sha_source": "本生成器对磁盘文件重算",
                           "e2e_real_data_status": "未跑（等孙米子本人批准）"} for g in G3],
    "whitelist_role_r3c": {"path": "config/v2_train_oof_whitelist_r3c_role_按代码.json",
                           "sha256": sha(ROOT / "config/v2_train_oof_whitelist_r3c_role_按代码.json"),
                           "sha_source": "本生成器对磁盘文件重算",
                           "note": "role 说明文件；r3 守卫默认读的白名单仍是 config/v2_train_oof_whitelist_r3.json"},
    "final_eval_command_verbatim": CMD,
    "final_eval_command_placeholders": {
        "placeholders": ["<最终冻结清单>", "<方案名>", "<测试集预测文件>"],
        "status": "待填。真跑完、方案定下来后，填成具体路径并补上测试集预测文件的 sha，才算最终冻结；带占位符的清单不能用于终评。",
        "test_prediction_sha256": "待填"
    },
    "limitation_7": base["limitation_7"],
    "pending_not_frozen": list(base["pending_not_frozen"]) + [
        {"item": "三个 r3 副本真实数据端到端跑", "why": "监督员已放行，但须进入 DDx_v2_实验/results/，等孙米子本人批准；最终冻结的前置"},
        {"item": "填终评命令三处占位符并补测试集预测文件 sha", "why": "真跑完、方案定下来后才能填"}
    ],
    "llm_calls": 0,
    "n_files": len(files),
    "files": files,
})
outdir = ROOT / "results/item11_freeze_r3_candidate"
outdir.mkdir(parents=True, exist_ok=True)
out = outdir / f"freeze_manifest_候选_端到端和真跑都未完成_r3_candidate_{dt.datetime.now(TZ).strftime('%Y%m%d_%H%M%S')}.json"
fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
with os.fdopen(fd, "w", encoding="utf-8") as fh:
    fh.write(json.dumps(blob, ensure_ascii=False, indent=2))
print(json.dumps({"wrote": str(out), "sha256": sha(out), "n_files": len(files), "mismatch": mism}, ensure_ascii=False, indent=2))
