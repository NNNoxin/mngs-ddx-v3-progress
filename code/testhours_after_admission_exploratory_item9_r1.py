"""第 9 条 M1 替代口径（探索性，新文件）：入院后 >72 h 才检测（住院期间才送检），不是日龄、不是晚发型、不能叫 LOS。
按 config/testhours_after_admission_exploratory_item9_r1.json 冻结的主切点 72 h 运行。只读训练集；不调用大模型；不覆盖已有目录。"""
import argparse, hashlib, json, sys
from pathlib import Path
import pandas as pd
from scipy.stats import fisher_exact
sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_oof as E, paths_v3 as P, medical_rules_r3 as M
ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser(); ap.add_argument("--crit", default="config/testhours_after_admission_exploratory_item9_r1.json"); ap.add_argument("--outdir", required=True); a = ap.parse_args()
out = ROOT / a.outdir
if out.exists(): raise SystemExit(f"拒绝覆盖 {out}")
crit = json.loads((ROOT / a.crit).read_text(encoding="utf-8"))
cut = float(crit["primary_cutoff_hours"]); assert cut == 72.0
train = E.read_train_ids(); tset = set(train)
cases = pd.read_parquet(P.MNGS1200 / "cases.parquet")
cases = cases[cases.studyID.isin(tset)].set_index("studyID")
assert set(cases.index) == tset
cf = pd.DataFrame({"study_id": train, "TestHours": [cases.loc[s, "TestHours"] for s in train]})
cf["tested_after_admission_gt72h"] = [None if pd.isna(t) else bool(float(t) > cut) for t in cf.TestHours]
r3f = M.load_rules(ROOT / "config/medical_rules_med_r3f.json")
al = E.expand_aliases(); canon = lambda x: E.canonicalize(x, al)
fi = pd.read_csv(ROOT / "results/graded_p2_r3/funnel/rescue_funnel_items.tsv", sep="\t")
assert set(fi.study_id) <= tset
fi["species"] = fi.species.astype(str)
_, flags = M.build_alias_map(r3f, set(fi.species), canon)
skin_oral = ("skin_CoNS:", "skin_other:", "skin_fungi:", "oral_commensal:")
fi["colon_grp"] = [str(flags.get(s, {}).get("colonizer_or_reagent_cn", "")) for s in fi.species]
fi["skin_or_oral"] = [c.startswith(skin_oral) for c in fi.colon_grp]
cfx = cf.set_index("study_id")
fi["TestHours"] = [cfx.loc[s, "TestHours"] for s in fi.study_id]
fi["tested_after_admission_gt72h"] = [cfx.loc[s, "tested_after_admission_gt72h"] for s in fi.study_id]
out.mkdir(parents=True)
cf.to_csv(out / "train_case_testhours_gt72h.tsv", sep="\t", index=False)
x0 = fi[fi.skin_or_oral]
x0[["group", "study_id", "species", "colon_grp", "TestHours", "tested_after_admission_gt72h"]].to_csv(out / "funnel_skin_oral_items_testhours_gt72h.tsv", sep="\t", index=False)
GROUPS = ["A_missed_141", "B_e1_correct_P2only_257", "C_background_e1neg"]
tab = []
for g in GROUPS:
    x = x0[x0.group == g]; n = len(x); k = int((x.tested_after_admission_gt72h == True).sum())
    tab.append({"group": g, "skin_oral_items": n, "distinct_cases": int(x.study_id.nunique()), "tested_after_admission_gt72h": k,
                 "pct": round(100 * k / n, 1), "label": "探索性"})
def fp(g1, g2):
    t1 = [t for t in tab if t["group"] == g1][0]; t2 = [t for t in tab if t["group"] == g2][0]
    a1, n1, a2, n2 = t1["tested_after_admission_gt72h"], t1["skin_oral_items"], t2["tested_after_admission_gt72h"], t2["skin_oral_items"]
    _, p = fisher_exact([[a1, n1 - a1], [a2, n2 - a2]])
    return {"p1": t1["pct"], "p2": t2["pct"], "diff_pp": round(t1["pct"] - t2["pct"], 1), "fisher_p": float(p)}
tA = fp(GROUPS[0], GROUPS[2]); tB = fp(GROUPS[1], GROUPS[2])
ref = all(t["diff_pp"] >= 10 and t["fisher_p"] < 0.05 for t in (tA, tB))
pd.DataFrame(tab).to_csv(out / "funnel_groups_skin_oral_testhours_gt72h.tsv", sep="\t", index=False)
summ = {"status_label": "探索性", "not_predesigned_statement": crit["not_predesigned_statement"],
        "meaning": crit["meaning"], "crit_file": a.crit, "crit_sha256": hashlib.sha256((ROOT / a.crit).read_bytes()).hexdigest(),
        "primary_cutoff_hours": cut,
        "coverage": {"train_cases": len(cf), "cases_testhours_gt72": int((cf.tested_after_admission_gt72h == True).sum()),
                      "cases_testhours_missing": int(cf.tested_after_admission_gt72h.isna().sum())},
        "groups": tab, "A_vs_C": tA, "B_vs_C": tB, "descriptive_reference_met": bool(ref), "api_calls": 0, "test_split_read": False}
(out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(summ, ensure_ascii=False, indent=1))
