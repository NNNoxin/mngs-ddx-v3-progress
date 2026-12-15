"""第 9 条：用知识表 r2（含马拉色菌逐种裁定）给漏斗三组和 E1 漏选金标条目打 A/B/C/D 标注（新文件）。
只作标注；只读训练集；不调用大模型；不覆盖已有目录。"""
import argparse, hashlib, json, sys
from collections import Counter
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_oof as E, paths_v3 as P, medical_rules_r3 as M
ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser(); ap.add_argument("--kb", default="config/pathogen_knowledge_item9_r2.json"); ap.add_argument("--outdir", required=True); a = ap.parse_args()
out = ROOT / a.outdir
if out.exists(): raise SystemExit(f"拒绝覆盖 {out}")
kb = json.loads((ROOT / a.kb).read_text(encoding="utf-8"))
r3f = M.load_rules(ROOT / "config/medical_rules_med_r3f.json")
al = E.expand_aliases(); canon = lambda x: E.canonicalize(x, al)
train = E.read_train_ids(); tset = set(train)
fi = pd.read_csv(ROOT / "results/graded_p2_r3/funnel/rescue_funnel_items.tsv", sep="\t")
gi = pd.read_csv(ROOT / "results/plan_9_10_11/e1_gold_items_all_train.tsv", sep="\t")
assert set(fi.study_id) <= tset and set(gi.study_id) <= tset
names = set(fi.species.astype(str)) | set(gi.species.astype(str))
_, flags = M.build_alias_map(r3f, names, canon)
A_entries = kb["A"]["never_drop_species_cn"]
C_over = {o["name"]: o for o in kb.get("C_species_overrides", [])}
def level(name, stratum):
    name = str(name)
    if any(M.match_entry(name, e, canon) for e in A_entries) or stratum == "mtbc" or name in P.MTBC_CN_MEMBERS or canon(name) == P.MTBC_CN:
        return "A", "never_drop种名单或MTBC"
    for it in kb["B"]["items"]:
        m = it["match"]
        if m == "exact" and (name == it["name"] or canon(name) == canon(it["name"])):
            return "B", it["name"]
        if m.startswith("list:") and str(flags.get(name, {}).get("colonizer_or_reagent_cn", "")).startswith("skin_CoNS:"):
            return "B", "凝固酶阴性葡萄球菌"
        if m.startswith("genus_suffix:"):
            suf = m.split(":", 1)[1]
            if (name.endswith(suf) and name != suf) or name == suf + "*":
                return "B", it["name"]
    if name in C_over:
        return "C", "马拉色菌逐种裁定:" + name
    c = flags.get(name, {}).get("colonizer_or_reagent_cn")
    if c:
        return "C", c
    return "D", ""
GROUPS = ["A_missed_141", "B_e1_correct_P2only_257", "C_background_e1neg"]
fi["species"] = fi.species.astype(str)
lv = [level(s, st) for s, st in zip(fi.species, fi.stratum)]
fi["kb_level"] = [x[0] for x in lv]; fi["kb_match"] = [x[1] for x in lv]
out.mkdir(parents=True)
fi[["group", "study_id", "species", "stratum", "smrn", "nc", "ratio", "kb_level", "kb_match"]].to_csv(out / "funnel_items_kb_level.tsv", sep="\t", index=False)
tab = []
for g in GROUPS:
    x = fi[fi.group == g]; n = len(x); c = Counter(x.kb_level)
    row = {"group": g, "n": n}
    for L in "ABCD":
        row[L] = int(c.get(L, 0)); row[L + "_pct"] = round(100 * c.get(L, 0) / n, 1)
    row["A_or_B"] = row["A"] + row["B"]; row["A_or_B_pct"] = round(100 * row["A_or_B"] / n, 1)
    tab.append(row)
pd.DataFrame(tab).to_csv(out / "funnel_groups_kb_levels.tsv", sep="\t", index=False)
sp = []
for g in GROUPS:
    x = fi[fi.group == g]
    for (s, L, mm), n in sorted(Counter(zip(x.species, x.kb_level, x.kb_match)).items(), key=lambda kv: (-kv[1], kv[0])):
        y = x[x.species == s]
        sp.append({"group": g, "species": s, "kb_level": L, "kb_match": mm, "n": n,
                   "smrn_median": float(y.smrn.median()) if y.smrn.notna().any() else None,
                   "nc_median": float(y.nc.median()) if y.nc.notna().any() else None,
                   "smrn_lt_nc": int((y.smrn < y.nc).sum())})
pd.DataFrame(sp).to_csv(out / "funnel_groups_kb_by_species.tsv", sep="\t", index=False)
gi["species"] = gi.species.astype(str)
lv2 = [level(s, st) for s, st in zip(gi.species, gi.stratum)]
gi["kb_level"] = [x[0] for x in lv2]; gi["kb_match"] = [x[1] for x in lv2]
miss = gi[gi.e1_status == "not_reported"].sort_values(["study_id", "gold_label", "species"])
miss.to_csv(out / "e1_missed_gold_items_kb_level.tsv", sep="\t", index=False)
mtab = {}
for lab in ("P1", "P2"):
    x = miss[miss.gold_label == lab]; c = Counter(x.kb_level)
    mtab[f"gold_{lab}_not_reported"] = {"n": len(x), **{L: int(c.get(L, 0)) for L in "ABCD"}}
mal = {s: {g: int(((fi.group == g) & (fi.species == s)).sum()) for g in GROUPS} for s in ["球形马拉色菌", "限制性马拉色菌", "糠枇马拉色菌", "厚皮马拉色菌", "合轴马拉色菌", "马拉色菌属", "日本马拉色菌"]}
summ = {"kb": a.kb, "kb_sha256": hashlib.sha256((ROOT / a.kb).read_bytes()).hexdigest(), "funnel_groups": tab,
        "e1_missed_gold": mtab, "malassezia_counts_by_group": mal, "api_calls": 0, "test_split_read": False, "usage": kb["usage"]}
(out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(summ, ensure_ascii=False, indent=1))
