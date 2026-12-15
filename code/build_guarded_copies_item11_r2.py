"""第 11 条 r2：生成「带守卫的新版本」（新文件；绝不覆盖/修改原文件）。

对每个 (原文件 -> 新文件, profile)：
  1) 用 ast 找到模块文档字符串的结束行；
  2) 删除 from __future__ import annotations（Python 3.13 下无需，且它必须是第一条语句，会与「守卫是第一条可执行语句」冲突）；
  3) 在文档字符串之后插入 2 行：一行 import 守卫并 install，一行注释说明新旧对应；
  4) 其余逐字符不变。目标文件已存在则拒绝。
输出 diff（原 -> 新）与对应表 json。
"""
import ast
import difflib
import hashlib
import json
import sys
from pathlib import Path

CODE = Path(__file__).resolve().parent
OUT = CODE.parent / "results" / "item11_guarded_r2"

PAIRS = [
    ("run_cda_v3_notesgate_entry_r3e.py", "run_cda_v3_notesgate_entry_r3e_guarded.py", "strict", "第 1 条真跑入口（给/不给两臂）"),
    ("stats_skeleton_v3_r15_perfold.py", "stats_skeleton_v3_r15_perfold_guarded.py", "final_and_test", "骨架生成（按折拟合；本脚本要读 v2 训练集折外文件，故用 final_and_test）"),
    ("fact_gate_v2.py", "fact_gate_v2_guarded.py", "final_and_test", "笔记采纳前事实门禁（读 v2 phase1 训练集错误统计，故用 final_and_test）"),
    ("notes_contrast_oof_v2.py", "notes_contrast_oof_v2_guarded.py", "final_and_test", "笔记折外对照（读 v2 phase1 训练集折外预测，故用 final_and_test）"),
]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def make(src_name, dst_name, profile, role):
    src, dst = CODE / src_name, CODE / dst_name
    if dst.exists():
        raise SystemExit(f"[拒绝覆盖] {dst}")
    text = src.read_text(encoding="utf-8")
    tree = ast.parse(text)
    b0 = tree.body[0]
    assert isinstance(b0, ast.Expr) and isinstance(getattr(b0, "value", None), ast.Constant) and isinstance(b0.value.value, str), "无模块文档字符串"
    doc_end = b0.end_lineno
    lines = text.split("\n")
    fut = [n.lineno for n in tree.body if isinstance(n, ast.ImportFrom) and n.module == "__future__"]
    assert len(fut) == 1 and all(l > doc_end for l in fut), (src_name, fut)
    out = []
    for i, ln in enumerate(lines, 1):
        if i in fut:
            continue
        out.append(ln)
        if i == doc_end:
            out.append(f'import test_guard_v3_r2 as _guard; _guard.install(profile="{profile}")')
            out.append(f"# r2 守卫版：原件 {src_name} 保留不改；本文件相对原件只多这 2 行并删去 from __future__ import annotations。")
    dst.write_text("\n".join(out), encoding="utf-8")
    d = "".join(difflib.unified_diff(lines_keep(text), lines_keep(dst.read_text(encoding="utf-8")), src_name, dst_name))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{dst_name}.diff").write_text(d, encoding="utf-8")
    return {"role": role, "old": src_name, "old_sha256": sha(src), "new": dst_name, "new_sha256": sha(dst),
            "profile": profile, "guard_line_in_new_file": doc_end + 1, "removed_future_import_line_in_old": fut[0]}


def lines_keep(t):
    return t.splitlines(keepends=True)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    mapping = [make(*p) for p in PAIRS]
    mp = OUT / "old_new_mapping.json"
    if mp.exists():
        raise SystemExit(f"[拒绝覆盖] {mp}")
    mp.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(mapping, ensure_ascii=False, indent=2))
