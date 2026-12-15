"""第 11 条 r3：生成三个改用白名单守卫的新副本（新文件；原件与 r2 的 _guarded 副本都保留不改）。

相对原件的差异只有两处：删去 from __future__ import annotations；在模块文档字符串之后插入守卫行与一行注释。
守卫：import test_guard_v3_r3 as _guard; _guard.install(profile="v2_whitelist")
"""
import ast, difflib, hashlib, json
from pathlib import Path
CODE = Path(__file__).resolve().parent
OUT = CODE.parent / "results" / "item11_whitelist_r3"
PAIRS = [
    ("stats_skeleton_v3_r15_perfold.py", "stats_skeleton_v3_r15_perfold_guarded_r3.py"),
    ("fact_gate_v2.py", "fact_gate_v2_guarded_r3.py"),
    ("notes_contrast_oof_v2.py", "notes_contrast_oof_v2_guarded_r3.py"),
]
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
OUT.mkdir(parents=True, exist_ok=True)
mapping = []
for src_name, dst_name in PAIRS:
    src, dst = CODE / src_name, CODE / dst_name
    if dst.exists():
        raise SystemExit(f"[拒绝覆盖] {dst}")
    text = src.read_text(encoding="utf-8")
    tree = ast.parse(text)
    doc_end = tree.body[0].end_lineno
    fut = [n.lineno for n in tree.body if isinstance(n, ast.ImportFrom) and n.module == "__future__"]
    assert len(fut) == 1
    lines = text.split("\n")
    out = []
    for i, ln in enumerate(lines, 1):
        if i in fut:
            continue
        out.append(ln)
        if i == doc_end:
            out.append('import test_guard_v3_r3 as _guard; _guard.install(profile="v2_whitelist")')
            out.append(f"# r3 白名单守卫版：原件 {src_name} 与 r2 守卫版均保留不改；本文件相对原件只多这 2 行并删去 from __future__ import annotations。")
    dst.write_text("\n".join(out), encoding="utf-8")
    (OUT / f"{dst_name}.diff").write_text("".join(difflib.unified_diff(text.splitlines(True), dst.read_text(encoding="utf-8").splitlines(True), src_name, dst_name)), encoding="utf-8")
    mapping.append({"old": src_name, "old_sha256": sha(src), "new": dst_name, "new_sha256": sha(dst), "guard_line": doc_end + 1})
mp = OUT / "old_new_mapping_r3.json"
mp.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(mapping, ensure_ascii=False, indent=2))
