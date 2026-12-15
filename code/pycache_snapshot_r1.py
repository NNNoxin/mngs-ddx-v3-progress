"""v2 code/__pycache__ 快照：只读 DDx_v2_实验/code/__pycache__（不在禁区），记录 文件名/大小/mtime_ns/sha256。不碰 results/、raw_llm/。
用法：python -B code/pycache_snapshot_r1.py snap <输出.tsv>   |   python -B code/pycache_snapshot_r1.py compare <前.tsv> <后.tsv> <输出.json>
"""
import hashlib, json, os, sys
from pathlib import Path
CODE = Path(__file__).resolve().parent
PYC = CODE.parent.parent / "DDx_v2_实验" / "code" / "__pycache__"
assert PYC.name == "__pycache__" and PYC.parent.name == "code"
def snap(out):
    out = Path(out)
    if out.exists():
        raise SystemExit(f"[拒绝覆盖] {out}")
    rows = []
    for name in sorted(os.listdir(PYC)):
        p = PYC / name
        st = p.stat()
        rows.append((name, st.st_size, st.st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest()))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join("\t".join(map(str, r)) for r in rows) + "\n", encoding="utf-8")
    print(len(rows), "files ->", out)
def load(p):
    return {l.split("\t")[0]: tuple(l.split("\t")[1:]) for l in Path(p).read_text(encoding="utf-8").splitlines() if l}
def compare(a, b, out):
    out = Path(out)
    if out.exists():
        raise SystemExit(f"[拒绝覆盖] {out}")
    A, B = load(a), load(b)
    res = {"n_before": len(A), "n_after": len(B), "added": sorted(set(B) - set(A)), "removed": sorted(set(A) - set(B)),
           "changed_size_or_mtime_or_sha": sorted(k for k in A if k in B and A[k] != B[k]),
           "mtime_changed": sorted(k for k in A if k in B and A[k][1] != B[k][1]),
           "sha_changed": sorted(k for k in A if k in B and A[k][2] != B[k][2])}
    res["identical"] = not (res["added"] or res["removed"] or res["changed_size_or_mtime_or_sha"])
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))
if sys.argv[1] == "snap": snap(sys.argv[2])
else: compare(sys.argv[2], sys.argv[3], sys.argv[4])
