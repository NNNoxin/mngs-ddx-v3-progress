"""第 9 条 M1（新文件）：列出 r1 中基于 TestHours 的日龄判定所产生、现已作废的字段和计数，并给新生儿词表抽取结果写更正说明。
只读已有抽取产物；不改动、不覆盖任何已有文件；不调用大模型；不读测试集。"""
import argparse, hashlib, json
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser(); ap.add_argument("--outdir", required=True); a = ap.parse_args()
out = ROOT / a.outdir
if out.exists(): raise SystemExit(f"拒绝覆盖 {out}")
STMT = "晚发型日龄无法判定；r1 中基于 TestHours 的日龄判定无效，相关计数不得引用"
DIRS = ["results/item9_neonatal_risk_r1", "results/item9_neonatal_risk_r1_repro", "results/item9_neonatal_risk_r2", "results/item9_neonatal_risk_r2_repro"]
rows = []
def add(d, f, field, scope, value, note=""):
    rows.append({"dir": d, "file": f, "field": field, "scope": scope, "invalid_value": value, "note": note})
for d in DIRS:
    r2 = "_r2" in d.split("/")[-1]
    p = ROOT / d
    s = json.loads((p / "summary.json").read_text(encoding="utf-8"))
    cov = s["coverage"]
    if "cases_late_onset_age" in cov and isinstance(cov["cases_late_onset_age"], int):
        add(d, "summary.json", "coverage.cases_late_onset_age", "训练集 1000 例", cov["cases_late_onset_age"])
    if "cases_testhours_gt_72_r1_invalid" in cov:
        add(d, "summary.json", "coverage.cases_testhours_gt_72_r1_invalid", "训练集 1000 例", cov["cases_testhours_gt_72_r1_invalid"], "r2 已标 invalid；字段名仍保留 TestHours>72 计数")
    add(d, "summary.json", "coverage.cases_risk_positive", "训练集 1000 例", cov["cases_risk_positive"],
        "r1：含晚发型日龄，作废" if not r2 else "r2：= any_keyword，未含日龄，不作废")
    for g in s["groups"]:
        for k in ("late_onset_age", "late_onset_age_pct", "late_onset_age_r1_invalid", "late_onset_age_r1_invalid_pct"):
            if k in g: add(d, "summary.json", f"groups[{g['group']}].{k}", g["group"], g[k])
        add(d, "summary.json", f"groups[{g['group']}].risk_positive / risk_positive_pct", g["group"], f"{g['risk_positive']} / {g['risk_positive_pct']}",
            "r1：含晚发型日龄，作废" if not r2 else "r2：只含关键词，不作废")
    for k in ("A_vs_C", "B_vs_C"):
        add(d, "summary.json", k, k, json.dumps(s[k], ensure_ascii=False), "r1：基于含日龄的 risk_positive，作废" if not r2 else "r2：基于关键词，不作废")
    add(d, "summary.json", "discriminative", "主判据", s["discriminative"], "r1：基于含日龄的 risk_positive，作废" if not r2 else "r2：基于关键词；结论表述按 M2 改为「不能检验」")
    gp = pd.read_csv(p / "funnel_groups_skin_oral_risk_proportions.tsv", sep="\t")
    for _, g in gp.iterrows():
        for k in gp.columns:
            if k.startswith("late_onset_age"):
                add(d, "funnel_groups_skin_oral_risk_proportions.tsv", k, g["group"], g[k])
        add(d, "funnel_groups_skin_oral_risk_proportions.tsv", "risk_positive / risk_positive_pct", g["group"], f"{g['risk_positive']} / {g['risk_positive_pct']}",
            "r1：含晚发型日龄，作废" if not r2 else "r2：只含关键词，不作废")
    cf = pd.read_csv(p / "train_case_risk_flags.tsv", sep="\t")
    add(d, "train_case_risk_flags.tsv", "late_onset_age", "逐例列，1000 行", f"True {int((cf.late_onset_age == True).sum())}")
    if "late_onset_age_r1_invalid" in cf:
        add(d, "train_case_risk_flags.tsv", "late_onset_age_r1_invalid", "逐例列，1000 行", f"True {int((cf.late_onset_age_r1_invalid == True).sum())}", "r2 复制的 r1 日龄判定")
    add(d, "train_case_risk_flags.tsv", "risk_positive", "逐例列，1000 行", f"True {int((cf.risk_positive == True).sum())}",
        "r1：= any_keyword 或 late_onset_age，作废" if not r2 else "r2：= any_keyword，不作废")
    fi = pd.read_csv(p / "funnel_skin_oral_items_risk.tsv", sep="\t")
    cnt = lambda col: "; ".join(f"{g} {int((x[col] == True).sum())}/{len(x)}" for g, x in sorted(fi.groupby("group")))
    add(d, "funnel_skin_oral_items_risk.tsv", "late_onset_age", "逐条目列", cnt("late_onset_age"))
    if "late_onset_age_r1_invalid" in fi:
        add(d, "funnel_skin_oral_items_risk.tsv", "late_onset_age_r1_invalid", "逐条目列", cnt("late_onset_age_r1_invalid"), "r2 复制的 r1 日龄判定")
    add(d, "funnel_skin_oral_items_risk.tsv", "risk_positive", "逐条目列", cnt("risk_positive"),
        "r1：含晚发型日龄，作废" if not r2 else "r2：只含关键词，不作废")
    mc = pd.read_csv(p / "manual_check_20_cases.tsv", sep="\t")
    add(d, "manual_check_20_cases.tsv", "late_onset_age", "抽查 20 例", f"True {int((mc.late_onset_age == True).sum())}")
    if "late_onset_age_r1_invalid" in mc:
        add(d, "manual_check_20_cases.tsv", "late_onset_age_r1_invalid", "抽查 20 例", f"True {int((mc.late_onset_age_r1_invalid == True).sum())}", "r2 复制的 r1 日龄判定")
    add(d, "manual_check_20_cases.tsv", "risk_positive", "抽查 20 例", f"True {int((mc.risk_positive == True).sum())}",
        "r1：含晚发型日龄，作废" if not r2 else "r2：只含关键词，不作废")
for fld, ln in (("categories.late_onset_age.method", 38), ("categories.late_onset_age.caveat", 40), ("case_positive_rule", 43)):
    add("config", "neonatal_risk_keywords_item9_r1.json", f"{fld}（第 {ln} 行）", "冻结词表", "把 TestHours 当日龄", "冻结文件不改；其中日龄判定无效")
add("交付", "交付_优化9_知识表r2_新生儿词表_NATURAL_HABITAT_r2.md", "第 5.1 节 r1 抽取一句", "交付 r2", "漏选 37.4%、已报对 41.0%、背景 41.7%", "含错误晚发型日龄，作废")
out.mkdir(parents=True)
t = pd.DataFrame(rows)
t.to_csv(out / "m1_invalidated_fields.tsv", sep="\t", index=False)
files = sorted({f"{d}/{f}" for d, f in zip(t.dir, t.file) if d.startswith("results")})
man = []
for rel in files:
    man.append({"file": rel, "sha256": hashlib.sha256((ROOT / rel).read_bytes()).hexdigest(), "statement": STMT,
                 "invalidated_fields": sorted(set(t[(t.dir + "/" + t.file) == rel].field))})
(out / "m1_correction_notice.json").write_text(json.dumps({"statement": STMT, "reason": "mac_inputs2/README 第 9 行：TestHours 为宏基因检测和入院时间的时间差（小时），不是日龄；数据无日龄字段", "files": man, "api_calls": 0}, ensure_ascii=False, indent=2), encoding="utf-8")
print(t.to_string())
