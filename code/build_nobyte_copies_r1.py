"""nobyte_r1：为守卫与调用守卫的脚本另存「禁写字节码」新版本。原件一律不动，目标已存在则拒绝。
每个新版本相对原件只有：① 在守卫 import 之前插入  import sys; sys.dont_write_bytecode = True ；② 调用方改 import 新守卫模块名（仅 r3 三个副本）。
先后：sys.dont_write_bytecode 只是改一个解释器标志、不碰任何文件，放在 install() 之前不会让守卫晚装；
而任何 v2 模块（ontology、paths 等）都在 install() 之后才会被 import，此时标志已置位，故不会往 v2 code/__pycache__ 写 .pyc。
"""
import difflib, hashlib, json
from pathlib import Path
CODE = Path(__file__).resolve().parent
OUT = CODE.parent / "results" / "nobyte_r1"
FLAG = "import sys; sys.dont_write_bytecode = True  # nobyte_r1：先置标志（不碰文件系统），再装守卫；任何 v2 模块都在 install() 之后才被 import\n"
jobs = [
  ("test_guard_v3_r3.py", "test_guard_v3_r3_nobyte_r1.py", "import builtins\n", FLAG + "import builtins\n"),
  ("run_cda_v3_notesgate_entry_r3e_guarded.py", "run_cda_v3_notesgate_entry_r3e_guarded_nobyte_r1.py",
   'import test_guard_v3_r2 as _guard; _guard.install(profile="strict")\n',
   FLAG + 'import test_guard_v3_r2 as _guard; _guard.install(profile="strict")\n'),
]
for a in ("stats_skeleton_v3_r15_perfold_guarded_r3", "fact_gate_v2_guarded_r3", "notes_contrast_oof_v2_guarded_r3"):
    old = 'import test_guard_v3_r3 as _guard; _guard.install(profile="v2_whitelist")\n'
    jobs.append((a + ".py", a + "_nobyte_r1.py", old, FLAG + 'import test_guard_v3_r3_nobyte_r1 as _guard; _guard.install(profile="v2_whitelist")\n'))
sha = lambda b: hashlib.sha256(b).hexdigest()
OUT.mkdir(parents=True, exist_ok=True)
rec = []
for src, dst, old, new in jobs:
    s, d = CODE / src, CODE / dst
    if d.exists():
        raise SystemExit(f"[拒绝覆盖] {d}")
    t = s.read_text(encoding="utf-8")
    assert t.count(old) == 1, (src, t.count(old))
    nt = t.replace(old, new)
    d.write_text(nt, encoding="utf-8")
    diff = "".join(difflib.unified_diff(t.splitlines(True), nt.splitlines(True), src, dst))
    (OUT / (dst + ".diff")).write_text(diff, encoding="utf-8")
    rec.append({"src": src, "src_sha256": sha(s.read_bytes()), "dst": dst, "dst_sha256": sha(d.read_bytes()), "diff_lines_changed": sum(1 for l in diff.splitlines() if l[:1] in "+-" and l[:3] not in ("+++", "---"))})
(OUT / "build_nobyte_copies_r1.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(rec, ensure_ascii=False, indent=1))
