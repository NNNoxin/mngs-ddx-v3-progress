"""第 10 条现状补充（新文件）：用 eval_oof.evaluate_preds 统一重算第 2 条 r2 验收版（r3f_v2）的 A 层后输出，分折、strict/alias。
只读训练集；不调用大模型；不覆盖已有文件。"""
import argparse, hashlib, json, sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_oof as E, paths_v3 as P
ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser(); ap.add_argument("--plandir", required=True); a = ap.parse_args()
out = ROOT / a.plandir / "item10_unified_metrics_guard_r2_acceptance.tsv"
if out.exists(): raise SystemExit(f"拒绝覆盖 {out}")
tr = E.read_train_ids(); gold = E.load_gold(tr)
pat = {s: E.pattern_of_detail(gold[s]["P1"], gold[s]["P2"]) for s in tr}
folds = E.stratified_folds(tr, pat, n_folds=2, seed=42)
rows = []
for cand in ["r2c", "r3b2_prefreeze"]:
    for fn in ["preds_after_layerA_main.json", "preds_guarded_final.json"]:
        p = ROOT / f"results/e1_floor_guard_r3f_v2/{cand}/med_r3f/{fn}"
        pr = json.loads(p.read_text(encoding="utf-8")); assert set(pr) == set(tr)
        for mode in ("strict", "alias"):
            for fname, ids in (("all", tr), ("fold0", folds[0]), ("fold1", folds[1])):
                m = E.evaluate_preds(pr, gold, ids, modes=(mode,))[mode]; it = m["item"]
                rows.append({"system": f"{cand}/{fn}", "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "mode": mode, "fold": fname,
                             "n": m["n_cases"], "case_4class": m["case_4class"]["accuracy"], "exact": m["exact_report"]["accuracy"],
                             "P1_recall": it["P1_recall"], "P1_precision": it["P1_precision"], "P1_f1": round(it["P1_f1"], 4),
                             "P2_recall": it["P2_recall"], "P2_precision": it["P2_precision"], "P2_f1": round(it["P2_f1"], 4)})
pd.DataFrame(rows).to_csv(out, sep="\t", index=False)
print(pd.DataFrame(rows).drop(columns="sha256").to_string())
