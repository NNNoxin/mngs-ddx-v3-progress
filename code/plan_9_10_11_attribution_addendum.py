"""第 9 条归因补充（新文件）：定植名单按漏斗原口径（med_r3）与冻结 r3f 两种名单分别计数；neither 组逐物种列出。
只读训练集漏斗产物；不读测试集；不调用大模型；不覆盖已有文件。"""
import argparse, json
from collections import Counter
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser(); ap.add_argument("--plandir", required=True); a = ap.parse_args()
d = ROOT / a.plandir
f = pd.read_csv(ROOT / "results/graded_p2_r3/funnel/rescue_funnel_items.tsv", sep="\t")
b = pd.read_csv(d / "item9_funnel_items_knowledge_flags.tsv", sep="\t")
assert len(f) == len(b) and (f.study_id.values == b.study_id.values).all() and (f.species.astype(str).values == b.species.astype(str).values).all()
b["colonizer_funnel_med_r3"] = (f.colonizer == True).values
rows = []
for g in ["A_missed_141", "B_e1_correct_P2only_257", "C_background_e1neg"]:
    x = b[b.group == g]
    rows.append({"group": g, "n": len(x),
                 "colonizer_funnel_med_r3": int(x.colonizer_funnel_med_r3.sum()),
                 "colonizer_r3f": int(x.colonizer_list.sum()),
                 "strong_pathogen_precheck": int(x.strong_pathogen_precheck.sum()),
                 "neither_strong_nor_colonizer_med_r3": int((~x.strong_pathogen_precheck & ~x.colonizer_funnel_med_r3).sum()),
                 "neither_strong_nor_colonizer_r3f": int((~x.strong_pathogen_precheck & ~x.colonizer_list).sum())})
t = pd.DataFrame(rows)
for p in ["item9_colonizer_two_lists.tsv", "item9_neither_by_species.tsv"]:
    if (d / p).exists(): raise SystemExit(f"拒绝覆盖 {p}")
t.to_csv(d / "item9_colonizer_two_lists.tsv", sep="\t", index=False)
nr = []
for g in ["A_missed_141", "B_e1_correct_P2only_257", "C_background_e1neg"]:
    x = b[(b.group == g) & ~b.strong_pathogen_precheck & ~b.colonizer_list]
    for s, n in Counter(x.species.astype(str)).most_common(20 if g == "C_background_e1neg" else None):
        y = x[x.species.astype(str) == s]
        nr.append({"group": g, "species": s, "n": n, "stratum": y.stratum.iloc[0],
                   "smrn_median": float(y.smrn.median()), "nc_median": float(y.nc.median()),
                   "study_ids": ",".join(sorted(y.study_id)) if g != "C_background_e1neg" else ""})
pd.DataFrame(nr).to_csv(d / "item9_neither_by_species.tsv", sep="\t", index=False)
print(t.to_string())
