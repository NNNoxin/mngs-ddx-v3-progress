"""第 11 条 r2：证明 install() 是各守卫脚本模块文档字符串之后的第一条可执行语句（ast 判定；grep 证据另见交付文）。"""
import ast, json, sys
from pathlib import Path
CODE = Path(__file__).resolve().parent
FILES = ["eval_three_metrics_v3_r2.py", "run_cda_v3_notesgate_entry_r3e_guarded.py", "stats_skeleton_v3_r15_perfold_guarded.py",
         "fact_gate_v2_guarded.py", "notes_contrast_oof_v2_guarded.py"]
res = []
ok_all = True
for f in FILES:
    t = ast.parse((CODE / f).read_text(encoding="utf-8"))
    body = list(t.body)
    has_doc = isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str)
    rest = body[1:] if has_doc else body
    s0, s1 = rest[0], rest[1]
    c0 = isinstance(s0, ast.Import) and s0.names[0].name == "test_guard_v3_r2" and s0.names[0].asname == "_guard"
    c1 = isinstance(s1, ast.Expr) and isinstance(s1.value, ast.Call) and isinstance(s1.value.func, ast.Attribute) and s1.value.func.attr == "install" and s1.value.func.value.id == "_guard"
    fut = any(isinstance(n, ast.ImportFrom) and n.module == "__future__" for n in body)
    ok = bool(has_doc and c0 and c1 and not fut)
    ok_all &= ok
    res.append({"file": f, "docstring_first": has_doc, "stmt1_import_guard": c0, "stmt2_install_call": c1, "install_line": s1.lineno,
                "profile": ast.unparse(s1.value.args[0] if s1.value.args else s1.value.keywords[0].value), "has_future_import": fut, "PASS": ok})
print(json.dumps({"all_pass": ok_all, "files": res}, ensure_ascii=False, indent=2))
sys.exit(0 if ok_all else 1)
