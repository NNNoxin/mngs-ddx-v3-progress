"""publish_v3e 的干跑验证：渲染到临时目录，证明 (a) 全程没有打开/列/stat DDx_v2_实验/ 下任何路径；
(b) build_site_v3e.py 与「原 build_site.py（只把 api_budget 和两个 v2 看板的读取替换成不碰 v2 的垫片）」逐字节一致；
(c) 与当前已发布的 site/public/ 逐文件对比，列出差异文件及原因（站点内容随新增文件/日志条目而变，结构不变）。

用法：python -B site/publish_dryrun_check_v3e.py <结果目录（新建）> <api_used> <api_cap>
只读 v3 目录与临时目录；不调用大模型。
"""
import difflib
import hashlib
import importlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

SITE = Path(__file__).resolve().parent
sys.path.insert(0, str(SITE))
OUTDIR = Path(sys.argv[1])
USED, CAP = int(sys.argv[2]), int(sys.argv[3])
if OUTDIR.exists():
    raise SystemExit(f"拒绝覆盖已有目录：{OUTDIR}")
OUTDIR.mkdir(parents=True)
FORBID = "DDx_v2_实验"
hits, n_open = [], [0]


def _p(x):
    try:
        return os.fsdecode(x) if isinstance(x, (str, bytes, os.PathLike)) else None
    except Exception:  # noqa: BLE001
        return None


def hook(event, args):
    if event in ("open", "os.listdir", "os.scandir", "os.chdir", "shutil.copyfile", "os.rename"):
        n_open[0] += event == "open"
        for a in args[:2]:
            p = _p(a)
            if p and FORBID in p:
                hits.append((event, p))


sys.addaudithook(hook)
_stat, _lstat = os.stat, os.lstat


def guard_stat(f):
    def g(path, *a, **k):
        p = _p(path)
        if p and FORBID in p:
            hits.append(("stat", p))
            raise PermissionError("blocked by dry-run guard")
        return f(path, *a, **k)
    return g


os.stat, os.lstat = guard_stat(_stat), guard_stat(_lstat)


def render_new(dst):
    sys.argv = ["build_site_v3e.py", "--pub-dir", str(dst), "--api-used", str(USED), "--api-cap", str(CAP)]
    import build_site_v3e as N
    importlib.reload(N)
    N.main()


class Shim:
    def __init__(self, disp, real):
        self.disp, self.real = disp, real
    def __str__(self): return self.disp
    def exists(self): return self.real.exists()
    def read_text(self, *a, **k): return self.real.read_text(*a, **k)


def render_orig_shimmed(dst):
    import build_site as B
    importlib.reload(B)
    B.PUB = dst
    B.api_budget = lambda: {"calls": USED, "budget": CAP, "remaining": CAP - USED}
    pubb = SITE / "public" / "boards"
    nb = []
    for name, src, label in B.BOARDS:
        if name in ("v2_compare.html", "v2_badcase.html"):
            nb.append((name, Shim(str(src), pubb / name), label))
        else:
            nb.append((name, src, label))
    B.BOARDS = nb
    B.main()


def files(root):
    return {str(p.relative_to(root)): p for p in sorted(root.rglob("*")) if p.is_file()}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


tmp = Path(tempfile.mkdtemp(prefix="mngs_v3e_dryrun_"))
for attempt in range(3):  # 两次渲染要落在同一分钟（页头含生成时间 %H:%M）
    a, b = tmp / f"new_{attempt}", tmp / f"orig_shim_{attempt}"
    render_new(a)
    render_orig_shimmed(b)
    fa, fb = files(a), files(b)
    same_set = sorted(fa) == sorted(fb)
    diff_ab = [k for k in fa if k in fb and sha(fa[k]) != sha(fb[k])]
    if not diff_ab and same_set:
        break
res = {"tmp_dir": str(tmp), "attempt": attempt, "n_files_new": len(fa), "n_files_orig_shim": len(fb), "same_file_set": same_set,
       "new_vs_orig_shim_differing": diff_ab, "new_vs_orig_shim_byte_identical": (not diff_ab and same_set),
       "forbidden_touch_hits": hits, "n_open_events": n_open[0]}
# (c) 与已发布副本对比
pub = SITE / "public"
fp = files(pub)
rows = {}
for k in sorted(set(fa) | set(fp)):
    if k not in fp: rows[k] = {"status": "only_in_new"}
    elif k not in fa: rows[k] = {"status": "only_in_published"}
    elif sha(fa[k]) == sha(fp[k]): rows[k] = {"status": "identical", "sha256": sha(fa[k])}
    else:
        ta = fp[k].read_text(encoding="utf-8", errors="replace").splitlines()
        tb = fa[k].read_text(encoding="utf-8", errors="replace").splitlines()
        d = [l for l in difflib.unified_diff(ta, tb, "published", "new", lineterm="", n=0) if not l.startswith(("---", "+++", "@@"))]
        rows[k] = {"status": "differs", "published_sha256": sha(fp[k]), "new_sha256": sha(fa[k]), "diff_lines": len(d),
                   "published_bytes": fp[k].stat().st_size, "new_bytes": fa[k].stat().st_size}
        (OUTDIR / (k.replace("/", "__") + ".diff.txt")).write_text("\n".join(d), encoding="utf-8")
res["vs_published"] = rows
res["structure_check"] = {
    "same_page_set_as_published": sorted(fa) == sorted(fp),
    "nav_and_headings_identical": {k: ([l for l in re.findall(r"<h[12]>.*?</h[12]>|<nav>.*?</nav>", fp[k].read_text(encoding="utf-8"), re.S)] ==
                                       [l for l in re.findall(r"<h[12]>.*?</h[12]>|<nav>.*?</nav>", fa[k].read_text(encoding="utf-8"), re.S)])
                                   for k in fa if k.endswith(".html") and k in fp and "/" not in k},
}
res["kpi_line_new"] = re.search(r'<div class="v">[^<]*</div><div class="l">大模型[^<]*', fa["index.html"].read_text(encoding="utf-8")).group(0)
res["kpi_line_published"] = re.search(r'<div class="v">[^<]*</div><div class="l">大模型[^<]*', fp["index.html"].read_text(encoding="utf-8")).group(0)
(OUTDIR / "dryrun_report.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({k: res[k] for k in ("new_vs_orig_shim_byte_identical", "forbidden_touch_hits", "n_open_events", "kpi_line_new", "kpi_line_published")}, ensure_ascii=False, indent=1))
print({k: v["status"] + (f" ({v['diff_lines']} 行)" if "diff_lines" in v else "") for k, v in rows.items()})
print(res["structure_check"])
sys.exit(0 if res["new_vs_orig_shim_byte_identical"] and not hits else 1)
