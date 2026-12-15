"""第 11 条 r2 补充：生成 v2 训练集折外文件白名单（新文件）。

只读 v3优化_交接/文件清单_sha256.txt（交接清单），从中取每个白名单文件的 sha256 与清单行号；**不打开、不列出、不搜索
DDx_v2_实验/results/ 与 raw_llm/ 下的任何文件**。
白名单成员 = 三个开发脚本（骨架 r15、事实门禁 v2、笔记对照 v2）及其依赖模块在代码里引用的 v2 results 文件（代码位置见交付）。
"""
import hashlib, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKLIST = Path("/workspace/mngs-takeover/v3优化_交接/文件清单_sha256.txt")
PREFIX = "./new-chat/outputs/coco接管_20261210/DDx_v2_实验/results/"
MEMBERS = [
    ("phase1/e1_preds_fold0.json", "E1 训练集折0折外预测", ["stats_skeleton_v3_r15_perfold.py L25", "notes_contrast_oof_v2.py L27", "notes_contrast_oof_v1.py L236", "graded_p2_v3_2d.py L482,L488"]),
    ("phase1/e1_preds_fold1.json", "E1 训练集折1折外预测", ["同上"]),
    ("phase1/errors.json", "E1 训练集 2 折折外错误记录", ["train_stats_skeleton.py L34,L116（被 r15 / fact_gate_v2 依赖）", "fact_gate_v2.py L32-33"]),
    ("phase2/notes_final.json", "笔记池 80 条", ["stats_skeleton_v3_r15_perfold.py L88", "fact_gate_v2.py L269", "stats_skeleton_v2.py L585", "train_stats_skeleton.py L340", "stats_skeleton_v3_r14.py L818"]),
    ("notes_for_test.json", "采纳 11 条笔记（交接文档 §1 描述为 notes_for_test.json=采纳 11 条笔记）", ["stats_skeleton_v3_r15_perfold.py L90", "fact_gate_v2.py L270", "stats_skeleton_v2.py L586", "train_stats_skeleton.py L341", "stats_skeleton_v3_r14.py L820"]),
]
cl = {}
for i, ln in enumerate(CHECKLIST.read_text(encoding="utf-8").split("\n"), 1):
    if "  " in ln:
        sha, p = ln.split("  ", 1)
        cl.setdefault(p.strip(), (sha.strip(), i))
files = []
for rel, role, refs in MEMBERS:
    sha, line = cl[PREFIX + rel]
    files.append({"rel_in_v2_results": rel, "role": role, "sha256": sha, "sha_source": f"v3优化_交接/文件清单_sha256.txt 第 {line} 行",
                  "opened": False, "referenced_by": refs})
blob = {
    "name": "v2_train_oof_whitelist_r3",
    "v2_results_root": "/workspace/mngs-takeover/new-chat/outputs/coco接管_20261210/DDx_v2_实验/results",
    "rule": "只允许按完整路径精确匹配白名单文件；DDx_v2_实验/results/ 与 raw_llm/ 下其余文件、目录（含列目录）一律拒绝；白名单文件读入后须核 sha256 与本表一致，不一致即拒绝",
    "checklist_file": str(CHECKLIST),
    "checklist_sha256": hashlib.sha256(CHECKLIST.read_bytes()).hexdigest(),
    "files": files,
    "notes": "notes_for_test.json 文件名含 test，但内容是训练集笔记采纳结果（交接文档 §1）；列入白名单的理由只是三个脚本按代码引用它。若监督员认为它不属于『训练集折外文件』可删去该项，届时相应脚本会因守卫被拒而不能运行。",
}
out = ROOT / "config" / "v2_train_oof_whitelist_r3.json"
if out.exists():
    raise SystemExit(f"[拒绝覆盖] {out}")
out.write_text(json.dumps(blob, ensure_ascii=False, indent=2), encoding="utf-8")
print(hashlib.sha256(out.read_bytes()).hexdigest())
for f in files:
    print(f["rel_in_v2_results"], f["sha256"], f["sha_source"])
