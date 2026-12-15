"""键顺序原因取证 + 排序后逐字节比较（新文件）。只读 v3 目录内的干跑产物；0 次 API。
用法：python -B code/keyorder_evidence_r3.py --outdir results/keyorder_evidence_r3
"""
import argparse, hashlib, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser(); ap.add_argument("--outdir", required=True); a = ap.parse_args()
out = ROOT / a.outdir
if out.exists(): raise SystemExit(f"[拒绝覆盖] {out}")
out.mkdir(parents=True)
E = ROOT / "results/entry_r3e_guarded_r2"; B = ROOT / "results/keyorder_probe_r3"
runs = {"earlier_orig": E/"dry_give_r3e", "earlier_guarded": E/"dry_give_r3e_guarded",
        "orig_t4_run1": B/"r3e_t4_run1", "orig_t4_run2": B/"r3e_t4_run2",
        "guarded_t4_run1": B/"r3e_guarded_t4_run1", "guarded_t4_run2": B/"r3e_guarded_t4_run2",
        "orig_t1": B/"r3e_t1", "guarded_t1": B/"r3e_guarded_t1"}
sha = lambda b: hashlib.sha256(b).hexdigest()
def canon(p):
    return json.dumps(json.load(open(p, encoding="utf-8")), sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
res = {"pairs_key_order": [], "sorted_compare": []}
names = list(runs)
for f in ("fold0", "fold1"):
    ks = {n: list(json.load(open(runs[n]/f/"preds.json", encoding="utf-8"))) for n in names}
    for i, x in enumerate(names):
        for y in names[i+1:]:
            res["pairs_key_order"].append({"fold": f, "a": x, "b": y, "key_order_equal": ks[x] == ks[y]})
    ref = canon(runs["earlier_orig"]/f/"preds.json")
    for n in names:
        c = canon(runs[n]/f/"preds.json")
        (out / f"sorted_{n}_{f}.json").write_bytes(c)
        res["sorted_compare"].append({"fold": f, "run": n, "sorted_sha256": sha(c), "raw_file_sha256": sha((runs[n]/f/"preds.json").read_bytes()),
                                      "sorted_equal_to_earlier_orig": c == ref})
# 不给臂（早先干跑）
for f in ("fold0",):
    x = canon(E/f"dry_nogive_r3e/{f}/preds.json"); y = canon(E/f"dry_nogive_r3e_guarded/{f}/preds.json")
    res["sorted_compare"].append({"fold": "nogive_" + f, "run": "earlier_nogive orig vs guarded", "sorted_sha256": sha(x), "sorted_sha256_guarded": sha(y), "sorted_equal": x == y,
                                  "key_order_equal": list(json.load(open(E/f"dry_nogive_r3e/{f}/preds.json"))) == list(json.load(open(E/f"dry_nogive_r3e_guarded/{f}/preds.json")))})
res["all_sorted_equal"] = all(r.get("sorted_equal_to_earlier_orig", r.get("sorted_equal")) for r in res["sorted_compare"])
(out / "keyorder_evidence_r3.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
print("all_sorted_equal:", res["all_sorted_equal"])
for r in res["sorted_compare"]: print(r)
for r in res["pairs_key_order"]:
    if r["key_order_equal"]: print("order equal:", r)
