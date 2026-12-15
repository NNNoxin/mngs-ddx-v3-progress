"""nobyte_r1：ast 判定——模块文档字符串之后的前 4 条语句依次是 import sys / sys.dont_write_bytecode = True / import <守卫> as _guard / _guard.install(...)；
守卫模块本身：前 2 条语句是 import sys / sys.dont_write_bytecode = True，之前没有任何其它可执行语句。不运行任何被检脚本。"""
import ast, json, sys
from pathlib import Path
CODE = Path(__file__).resolve().parent
OUT = Path(sys.argv[1])
if OUT.exists():
    raise SystemExit(f"[拒绝覆盖] {OUT}")
FILES = {"run_cda_v3_notesgate_entry_r3e_guarded_nobyte_r1.py": "test_guard_v3_r2",
         "stats_skeleton_v3_r15_perfold_guarded_r3_nobyte_r1.py": "test_guard_v3_r3_nobyte_r1",
         "fact_gate_v2_guarded_r3_nobyte_r1.py": "test_guard_v3_r3_nobyte_r1",
         "notes_contrast_oof_v2_guarded_r3_nobyte_r1.py": "test_guard_v3_r3_nobyte_r1"}
def is_flag(n):
    return (isinstance(n, ast.Assign) and len(n.targets) == 1 and ast.unparse(n.targets[0]) == "sys.dont_write_bytecode"
            and isinstance(n.value, ast.Constant) and n.value.value is True)
res = []
for f, gmod in FILES.items():
    t = ast.parse((CODE / f).read_text(encoding="utf-8"))
    body = t.body[1:] if isinstance(t.body[0], ast.Expr) and isinstance(getattr(t.body[0], "value", None), ast.Constant) and isinstance(t.body[0].value.value, str) else t.body
    s = body[:4]
    ok = (isinstance(s[0], ast.Import) and s[0].names[0].name == "sys" and is_flag(s[1])
          and isinstance(s[2], ast.Import) and s[2].names[0].name == gmod and s[2].names[0].asname == "_guard"
          and isinstance(s[3], ast.Expr) and ast.unparse(s[3].value).startswith("_guard.install("))
    res.append({"file": f, "stmts_lineno": [n.lineno for n in s], "stmts": [ast.unparse(n)[:70] for n in s], "ok": ok})
g = "test_guard_v3_r3_nobyte_r1.py"
t = ast.parse((CODE / g).read_text(encoding="utf-8"))
body = t.body[1:]
res.append({"file": g, "stmts_lineno": [n.lineno for n in body[:2]], "stmts": [ast.unparse(n)[:70] for n in body[:2]],
            "ok": isinstance(body[0], ast.Import) and body[0].names[0].name == "sys" and is_flag(body[1])})
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps({"all_ok": all(r["ok"] for r in res), "rows": res}, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"all_ok": all(r["ok"] for r in res), "rows": res}, ensure_ascii=False, indent=1))
