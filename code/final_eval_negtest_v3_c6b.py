"""第 11 条反向测试补测（新文件）：case_C6b —— 预测例数与测试集相同但混入训练集病例。

复用 final_eval_negtest_v3.py 造好的 sandbox；另造一份「训练集划分里含有该测试 ID」的假划分，
使集合相等校验通过、训练/测试交集校验被触发，证明「评的是测试集」这一条是逐项校验而非只看条数。
全部合成数据，不碰真实测试集。
"""
from __future__ import annotations

import hashlib, json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "item11_negtest_r1"
SBX = OUT / "sandbox"
FINAL = ROOT / "code" / "final_eval_test_once_v3.py"
BANNED = ROOT / "config" / "final_eval_banned_ops_item11_r1.json"
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731

train2 = SBX / "data" / "fake_split_train_overlap.tsv"
train2.write_text("studyID\nFAKE_TEST_000\n" + "\n".join(f"FAKE_TRAIN_{i:03d}" for i in range(20)) + "\n",
                  encoding="utf-8")
m = json.loads((SBX / "fake_manifest.json").read_text(encoding="utf-8"))
m["train_split"] = {"path": "data/fake_split_train_overlap.tsv", "sha256": sha(train2)}
mp2 = SBX / "fake_manifest_overlap.json"
mp2.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")

p = subprocess.run([sys.executable, "-B", str(FINAL), "--manifest", str(mp2), "--banned-ops", str(BANNED),
                    "--synthetic-root", str(SBX), "--system-entry", "FAKE=data/fake_preds_test.json",
                    "--confirm-final-eval", "--outdir", str(SBX / "out_c6b")],
                   capture_output=True, text=True)
res = {"case": "case_C6b", "禁用条/校验": "C6", "说明": "例数相同但混入训练集病例",
       "期望": "拒绝", "exit": p.returncode,
       "判定": "符合期望" if p.returncode != 0 else "不符合期望",
       "输出": (p.stderr or p.stdout).strip()[-300:]}
(OUT / "negtest_case_C6b.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(res, ensure_ascii=False, indent=2))
