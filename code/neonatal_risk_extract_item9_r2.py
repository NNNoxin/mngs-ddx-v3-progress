"""r2（新文件）：更正「晚发型日龄」。cases.parquet 的 TestHours 按 mac_inputs2/README 第 9 行是「宏基因检测和入院时间的时间差」，不是日龄；r1 把它当作日龄是错的。
本版晚发型日龄一律记为「无法判定」（数据无日龄字段，文本无「日龄」），主指标 risk_positive 只用关键词命中。r1 产物保留。
第 9 条：用冻结的新生儿高危因素词表，在训练集主诉与入院诊断中抽取，比较漏斗三组中皮肤菌/口腔菌条目所在病例的阳性比例（新文件）。
只读训练集；不调用大模型；不覆盖已有目录。"""
import argparse, hashlib, json, random, sys
from collections import Counter
from pathlib import Path
import pandas as pd
from scipy.stats import fisher_exact
sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_oof as E, paths_v3 as P, medical_rules_r3 as M
ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser(); ap.add_argument("--kw", default="config/neonatal_risk_keywords_item9_r1.json"); ap.add_argument("--outdir", required=True); a = ap.parse_args()
out = ROOT / a.outdir
if out.exists(): raise SystemExit(f"拒绝覆盖 {out}")
kw = json.loads((ROOT / a.kw).read_text(encoding="utf-8"))
train = E.read_train_ids(); tset = set(train)
cases = pd.read_parquet(P.MNGS1200 / "cases.parquet")
cases = cases[cases.studyID.isin(tset)].set_index("studyID")
assert set(cases.index) == tset
neg_pre = kw["negation"]["prefixes"]; win = kw["negation"]["window_chars"]
cats = {k: v for k, v in kw["categories"].items() if v.get("keywords")}
rows = []
for sid in train:
    r = cases.loc[sid]
    texts = {f: ("" if pd.isna(r[f]) else str(r[f])) for f in kw["text_fields"]}
    rec = {"study_id": sid, "TestHours": r["TestHours"], "text_empty": all(not t.strip() for t in texts.values())}
    anyhit = False
    for c, v in cats.items():
        hits, negs = [], []
        for f, t in texts.items():
            for w in v["keywords"]:
                start = 0
                while True:
                    i = t.find(w, start)
                    if i < 0: break
                    pre = t[max(0, i - win):i]
                    negated = any(p in pre for p in neg_pre)
                    (negs if negated else hits).append(f"{f}:{w}")
                    start = i + len(w)
        rec[c] = bool(hits); rec[c + "_hits"] = ";".join(sorted(set(hits))); rec[c + "_negated"] = ";".join(sorted(set(negs)))
        anyhit = anyhit or bool(hits)
    th = r["TestHours"]
    late = None if pd.isna(th) else bool(float(th) > 72)
    rec["late_onset_age"] = late
    rec["any_keyword"] = anyhit
    rec["late_onset_age_r1_invalid"] = late
    late = None  # r2：TestHours 不是日龄，晚发型日龄无法判定
    rec["risk_positive"] = bool(anyhit)
    rows.append(rec)
cf = pd.DataFrame(rows)
out.mkdir(parents=True)
cf.to_csv(out / "train_case_risk_flags.tsv", sep="\t", index=False)
# 抽查 20 例：固定 seed，从训练集随机抽，不看抽取结果
rng = random.Random(20261216)
sample = sorted(rng.sample(sorted(train), 20))
cases.loc[sample, ["TestHours"] + kw["text_fields"]].reset_index().merge(cf, left_on="studyID", right_on="study_id").to_csv(
    out / "manual_check_20_cases.tsv", sep="\t", index=False)
# 三组皮肤菌/口腔菌条目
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
for col in list(cats) + ["late_onset_age", "late_onset_age_r1_invalid", "any_keyword", "risk_positive"]:
    fi[col] = [cfx.loc[s, col] for s in fi.study_id]
fi[fi.skin_or_oral][["group", "study_id", "species", "colon_grp"] + list(cats) + ["late_onset_age", "late_onset_age_r1_invalid", "any_keyword", "risk_positive"]].to_csv(
    out / "funnel_skin_oral_items_risk.tsv", sep="\t", index=False)
GROUPS = ["A_missed_141", "B_e1_correct_P2only_257", "C_background_e1neg"]
tab = []
for g in GROUPS:
    x = fi[(fi.group == g) & fi.skin_or_oral]; n = len(x)
    row = {"group": g, "skin_oral_items": n, "distinct_cases": int(x.study_id.nunique())}
    for col in ["risk_positive", "any_keyword", "late_onset_age_r1_invalid"] + list(cats):
        k = int((x[col] == True).sum())
        row[col] = k; row[col + "_pct"] = round(100 * k / n, 1) if n else None
    tab.append(row)
pd.DataFrame(tab).to_csv(out / "funnel_groups_skin_oral_risk_proportions.tsv", sep="\t", index=False)
def fp(g1, g2, col="risk_positive"):
    x1 = fi[(fi.group == g1) & fi.skin_or_oral]; x2 = fi[(fi.group == g2) & fi.skin_or_oral]
    a1 = int((x1[col] == True).sum()); a2 = int((x2[col] == True).sum())
    _, p = fisher_exact([[a1, len(x1) - a1], [a2, len(x2) - a2]])
    return {"p1": round(100 * a1 / len(x1), 1), "p2": round(100 * a2 / len(x2), 1), "diff_pp": round(100 * a1 / len(x1) - 100 * a2 / len(x2), 1), "fisher_p": float(p)}
tA = fp("A_missed_141", "C_background_e1neg"); tB = fp("B_e1_correct_P2only_257", "C_background_e1neg")
ok = all(t["diff_pp"] >= 10 and t["fisher_p"] < 0.05 for t in (tA, tB))
cov = {"train_cases": len(train), "cases_both_texts_empty": int(cf.text_empty.sum()),
       "cases_any_keyword": int(cf.any_keyword.sum()), "cases_late_onset_age": "无法判定（TestHours=检测与入院时间差，README L9）", "cases_testhours_gt_72_r1_invalid": int((cf.late_onset_age_r1_invalid == True).sum()),
       "cases_testhours_missing": int(cf.late_onset_age.isna().sum()), "cases_risk_positive": int(cf.risk_positive.sum()),
       "by_category_cases": {c: int(cf[c].sum()) for c in cats},
       "negated_mentions_cases": {c: int((cf[c + "_negated"] != "").sum()) for c in cats}}
summ = {"kw_file": a.kw, "kw_sha256": hashlib.sha256((ROOT / a.kw).read_bytes()).hexdigest(), "coverage": cov,
        "groups": tab, "A_vs_C": tA, "B_vs_C": tB, "criterion": kw["criterion_predeclared"]["primary"],
        "discriminative": bool(ok), "manual_check_sample": sample, "api_calls": 0, "test_split_read": False}
(out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(summ, ensure_ascii=False, indent=1))
