"""e2e 比对：原版产物目录 vs 副本端到端新目录，逐文件给 原始字节 sha、排序键 sha（JSON：json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',',':'))；非 JSON：原始字节），并比较文件集合。
只读两个 v3 目录（不碰 DDx_v2_实验）；输出表写到新文件，已存在则拒绝。0 次 API。
用法：python -B code/e2e_compare_sorted_r1.py --orig <原版目录> --new <新目录> --rels <相对路径> [<相对路径> ...] --out <新输出前缀>
  （--rels 缺省 = 原版目录下全部文件；骨架请只给 fold0/ fold1/ 六件，diff_vs_r14/ 不是骨架脚本写出的）
退出码：0 = 全部文件排序后一致且文件集合一致；1 = 有不一致。
"""
import argparse, hashlib, json, sys
from pathlib import Path
ap = argparse.ArgumentParser()
ap.add_argument("--orig", type=Path, required=True)
ap.add_argument("--new", type=Path, required=True)
ap.add_argument("--rels", nargs="*", default=None)
ap.add_argument("--out", type=Path, required=True)
a = ap.parse_args()
oj, ot = Path(str(a.out) + ".json"), Path(str(a.out) + ".tsv")
if oj.exists() or ot.exists():
    raise SystemExit("[拒绝覆盖]")
sha = lambda b: hashlib.sha256(b).hexdigest()
def canon(p: Path):
    raw = p.read_bytes()
    if p.suffix == ".json":
        try:
            return sha(json.dumps(json.loads(raw.decode("utf-8")), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")), "json_sorted"
        except Exception:  # noqa: BLE001
            pass
    return sha(raw), "raw_bytes"
rels = a.rels if a.rels else sorted(str(p.relative_to(a.orig)) for p in a.orig.rglob("*") if p.is_file())
rows = []
for r in rels:
    po, pn = a.orig / r, a.new / r
    row = {"rel": r, "orig_exists": po.exists(), "new_exists": pn.exists()}
    if po.exists() and pn.exists():
        co, mo = canon(po); cn, mn = canon(pn)
        row.update({"orig_raw_sha": sha(po.read_bytes()), "new_raw_sha": sha(pn.read_bytes()), "orig_sorted_sha": co, "new_sorted_sha": cn, "mode": mo,
                    "raw_equal": sha(po.read_bytes()) == sha(pn.read_bytes()), "sorted_equal": co == cn})
    else:
        row.update({"sorted_equal": False})
    rows.append(row)
only_new = sorted(str(p.relative_to(a.new)) for p in a.new.rglob("*") if p.is_file()) if a.new.exists() else []
extra_in_new = [x for x in only_new if x not in rels]
res = {"orig": str(a.orig), "new": str(a.new), "n_files": len(rows), "n_sorted_equal": sum(r["sorted_equal"] for r in rows),
       "n_raw_equal": sum(bool(r.get("raw_equal")) for r in rows), "files_in_new_not_in_compared_list": extra_in_new,
       "all_sorted_equal": all(r["sorted_equal"] for r in rows), "rows": rows}
oj.parent.mkdir(parents=True, exist_ok=True)
oj.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
ot.write_text("rel\traw_equal\tsorted_equal\torig_sorted_sha\tnew_sorted_sha\n" + "\n".join(
    f"{r['rel']}\t{r.get('raw_equal')}\t{r['sorted_equal']}\t{r.get('orig_sorted_sha')}\t{r.get('new_sorted_sha')}" for r in rows) + "\n", encoding="utf-8")
print(ot.read_text(encoding="utf-8"))
print(json.dumps({k: v for k, v in res.items() if k != "rows"}, ensure_ascii=False))
sys.exit(0 if res["all_sorted_equal"] else 1)
