
import ast, difflib, hashlib, sys
from pathlib import Path
CODE = Path(__file__).resolve().parent
src = CODE / "eval_three_metrics_v3.py"
dst = CODE / "eval_three_metrics_v3_r2.py"
if dst.exists():
    raise SystemExit(f"[拒绝覆盖] {dst}")
HEAD = "\"\"\"第 10 条 r2：统一评估脚本（新文件；r1 的 eval_three_metrics_v3.py 原样保留不改）。\n\n相对 r1 的改动（监督员第 10 条待办 + 硬伤 2）：\n1. 先校验、校验通过再建输出目录：r1 在 L113-118 先 mkdir 再加载/校验预测，校验失败会留下空目录（r1 的 case1-4 留下 4 个空目录，不删、已记录）。\n   r2 把「预测加载、病例集合校验、全部指标与配对检验计算」都做完后才 mkdir 并写文件。\n2. 开头第一条可执行语句装守卫（test_guard_v3_r2，profile=strict）：开发阶段读终评产物、测试集划分、v2 结果/原始输出一律抛错。\n指标口径与计算代码与 r1 完全相同（对 r1 的逐行 diff 见 results/item10_unified_eval_r2/diff_vs_r1.diff）。\n\n---- 以下为 r1 原文档 ----\n"
text = src.read_text(encoding="utf-8")
tree = ast.parse(text)
doc = tree.body[0]
assert isinstance(doc.value.value, str)
fut = [n.lineno for n in tree.body if isinstance(n, ast.ImportFrom) and n.module == "__future__"]
assert len(fut) == 1
lines = text.split("\n")
# 1) 新文档字符串 = r2 说明 + r1 原文档
old_doc = doc.value.value
new_doc = '"""' + HEAD + old_doc.strip("\n") + '\n"""'
body = lines[doc.end_lineno:]
body = [l for i, l in enumerate(body, doc.end_lineno + 1) if i != fut[0]]
out = new_doc.split("\n") + ['import test_guard_v3_r2 as _guard; _guard.install(profile="strict")',
        "# r2 守卫版：原件 eval_three_metrics_v3.py 保留不改。"] + body
s = "\n".join(out)
# 2) mkdir 后移：删掉早期 mkdir，把「配对检验计算块」提前到写文件之前，再 mkdir
assert s.count("    outdir.mkdir(parents=True)\n") == 1
s = s.replace("    outdir.mkdir(parents=True)\n", "", 1)
a = s.index("    mc_rows = []\n")
b = s.index("    mc_hdr = [")
mc_block = s[a:b]
s = s[:a] + s[b:]
h = s.index('    hdr = ["system", "mode", "fold"')
s = s[:h] + mc_block + "    outdir.mkdir(parents=True)  # r2：全部校验与计算完成后才建输出目录\n" + s[h:]
compile(s, "x", "exec")
dst.write_text(s, encoding="utf-8")
(CODE.parent / "results" / "item10_unified_eval_r2_build").mkdir(parents=True, exist_ok=True)
d = "".join(difflib.unified_diff(text.splitlines(True), s.splitlines(True), "eval_three_metrics_v3.py", "eval_three_metrics_v3_r2.py"))
(CODE.parent / "results" / "item10_unified_eval_r2_build" / "diff_vs_r1.diff").write_text(d, encoding="utf-8")
print(hashlib.sha256(dst.read_bytes()).hexdigest(), len(s.split("\n")))
