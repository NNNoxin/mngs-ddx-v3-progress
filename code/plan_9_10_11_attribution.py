"""第 9/10/11 条开工计划的归因与现状核对（新文件）。
只读训练集：split_train.tsv、训练集金标、phase1 训练集折外 E1 预测、漏斗产物、cases.parquet 训练集行。
不读测试集；不打开 DDx_v2_实验/results/ 与 raw_llm/；不调用大模型；不覆盖已有目录。"""
from __future__ import annotations
import argparse, hashlib, json, sys
from collections import Counter
from pathlib import Path
import pandas as pd
import paths_v3 as P
import eval_oof as E
import medical_rules_r3 as M

ROOT = Path(__file__).resolve().parents[1]
FUNNEL_ITEMS = ROOT / "results/graded_p2_r3/funnel/rescue_funnel_items.tsv"
RULES = ROOT / "config/medical_rules_med_r3f.json"
GROUPS = ["A_missed_141", "B_e1_correct_P2only_257", "C_background_e1neg"]

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--outdir", required=True); a = ap.parse_args()
    out = ROOT / a.outdir
    if out.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out}")
    out.mkdir(parents=True)
    train = E.read_train_ids(); tset = set(train); gold = E.load_gold(train)
    preds = E.merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    assert set(preds) == tset, "E1 折外预测病例不全在训练集"
    al = E.expand_aliases(); canon = lambda x: E.canonicalize(x, al)
    rules = M.load_rules(RULES)
    gram = M.load_gram()

    # ---------- 第 9 条：E1 漏选的全部范围 ----------
    rows = []
    fp_rows = []
    for sid in train:
        g1 = {canon(x) for x in gold[sid]["P1"]}; g2 = {canon(x) for x in gold[sid]["P2"]}
        p1, p2 = E.pred_sets(preds[sid]); p1 = {canon(x) for x in p1}; p2 = {canon(x) for x in p2} - p1
        sc = {canon(n): s for n, s in (preds[sid].get("scores") or {}).items()}
        e1neg = not p1 and not p2
        gpat = E.four_class(g1, g2)
        for lab, gs in (("P1", g1), ("P2", g2)):
            for g in gs:
                st = "pred_P1" if g in p1 else ("pred_P2" if g in p2 else "not_reported")
                s = sc.get(g)
                rows.append({"study_id": sid, "gold_label": lab, "species": g, "e1_status": st,
                             "in_e1_scores": s is not None,
                             "smrn": (s or {}).get("smrn"), "nc": (s or {}).get("nc"),
                             "p_any": (s or {}).get("p_any"),
                             "stratum": M.stratum_of(g, (s or {}).get("type"), gram, canon) if s else "not_in_candidates",
                             "e1_case_negative": e1neg, "gold_4class": gpat,
                             "e1_4class": E.four_class(p1, p2)})
        for lab, ps in (("P1", p1), ("P2", p2)):
            for x in ps:
                if x not in g1 and x not in g2:
                    s = sc.get(x) or {}
                    fp_rows.append({"study_id": sid, "pred_label": lab, "species": x,
                                    "smrn": s.get("smrn"), "nc": s.get("nc"),
                                    "stratum": M.stratum_of(x, s.get("type"), gram, canon)})
    gi = pd.DataFrame(rows); fp = pd.DataFrame(fp_rows)
    names = set(gi.species) | set(fp.species)
    _, flags = M.build_alias_map(rules, names, canon)
    gi["colonizer_list"] = [bool(flags.get(x, {}).get("colonizer_or_reagent_cn")) for x in gi.species]
    gi["never_drop_species"] = [bool(flags.get(x, {}).get("never_drop_species_cn")) for x in gi.species]
    gi.to_csv(out / "e1_gold_items_all_train.tsv", sep="\t", index=False)
    fp["colonizer_list"] = [bool(flags.get(x, {}).get("colonizer_or_reagent_cn")) for x in fp.species]
    fp.to_csv(out / "e1_false_positive_items_train.tsv", sep="\t", index=False)
    miss = gi[gi.e1_status == "not_reported"]
    scope = {
        "gold_P2_total": int((gi.gold_label == "P2").sum()),
        "gold_P1_total": int((gi.gold_label == "P1").sum()),
        "P2_not_reported": int(((gi.gold_label == "P2") & (gi.e1_status == "not_reported")).sum()),
        "P2_reported_as_P1": int(((gi.gold_label == "P2") & (gi.e1_status == "pred_P1")).sum()),
        "P1_not_reported": int(((gi.gold_label == "P1") & (gi.e1_status == "not_reported")).sum()),
        "P1_reported_as_P2": int(((gi.gold_label == "P1") & (gi.e1_status == "pred_P2")).sum()),
    }
    mp2 = miss[miss.gold_label == "P2"]
    scope["P2_not_reported_by_gold_4class"] = dict(Counter(mp2.gold_4class))
    scope["P2_not_reported_by_e1_4class"] = dict(Counter(mp2.e1_4class))
    scope["P2_not_reported_in_e1_negative_cases"] = int(mp2.e1_case_negative.sum())
    scope["P2_not_reported_not_in_candidates"] = int((~mp2.in_e1_scores).sum())
    scope["P2_not_reported_colonizer_list"] = int(mp2.colonizer_list.sum())
    scope["P2_not_reported_by_stratum"] = dict(Counter(mp2.stratum))
    scope["P2_not_reported_smrn_le_nc_among_in_candidates"] = int((mp2[mp2.in_e1_scores].smrn.astype(float) <= mp2[mp2.in_e1_scores].nc.astype(float)).sum())
    scope["P2_not_reported_top_species"] = dict(Counter(mp2.species).most_common(15))
    mp1 = miss[miss.gold_label == "P1"]
    scope["P1_not_reported_top_species"] = dict(Counter(mp1.species).most_common(15))
    scope["P1_not_reported_not_in_candidates"] = int((~mp1.in_e1_scores).sum())
    scope["E1_false_positive_items"] = {k: int(v) for k, v in Counter(fp.pred_label).items()}
    scope["E1_false_positive_colonizer_list"] = {k: int(v) for k, v in fp.groupby("pred_label").colonizer_list.sum().items()}

    # ---------- 第 9 条：与 6/7/8 同一漏斗口径的三组 ----------
    fi = pd.read_csv(FUNNEL_ITEMS, sep="\t")
    assert set(fi.study_id) <= tset
    names2 = set(fi.species.astype(str))
    _, fl2 = M.build_alias_map(rules, names2, canon)
    fi["colonizer_list"] = [bool(fl2.get(str(x), {}).get("colonizer_or_reagent_cn")) for x in fi.species]
    fi["never_drop_species"] = [bool(fl2.get(str(x), {}).get("never_drop_species_cn")) for x in fi.species]
    fi["strong_pathogen_precheck"] = fi.never_drop_species | (fi.stratum == "mtbc")
    fi["parasite_type"] = fi.stratum == "parasite"
    fi["unnamed"] = fi.species.astype(str) == "-"
    tab = []
    for g in GROUPS:
        x = fi[fi.group == g]; n = len(x)
        row = {"group": g, "n": n,
               "strong_pathogen_precheck(never_drop种名单或MTBC)": int(x.strong_pathogen_precheck.sum()),
               "never_drop_species": int(x.never_drop_species.sum()),
               "mtbc": int((x.stratum == "mtbc").sum()),
               "parasite_type(never_drop类型,非强致病判定)": int(x.parasite_type.sum()),
               "colonizer_or_reagent_list": int(x.colonizer_list.sum()),
               "unnamed_dash": int(x.unnamed.sum()),
               "neither_strong_nor_colonizer": int((~x.strong_pathogen_precheck & ~x.colonizer_list).sum())}
        for k in list(row)[2:]:
            row[k + "_pct"] = round(100 * row[k] / n, 1)
        tab.append(row)
    pd.DataFrame(tab).to_csv(out / "item9_funnel_groups_knowledge_precheck.tsv", sep="\t", index=False)
    sp = []
    for g in GROUPS:
        x = fi[fi.group == g]
        for s, n in Counter(x.species.astype(str)).most_common():
            y = x[x.species.astype(str) == s]
            sp.append({"group": g, "species": s, "n": n, "stratum": y.stratum.iloc[0],
                       "colonizer_list": bool(y.colonizer_list.iloc[0]),
                       "strong_pathogen_precheck": bool(y.strong_pathogen_precheck.iloc[0]),
                       "study_ids": ",".join(sorted(y.study_id)) if g != "C_background_e1neg" else ""})
    pd.DataFrame(sp).to_csv(out / "item9_funnel_groups_by_species.tsv", sep="\t", index=False)
    # 预先写定的强致病判定只用冻结名单；完整的带出处知识表在落地阶段建，本表只是可行性预检
    fi[["group", "study_id", "species", "stratum", "smrn", "nc", "ratio", "colonizer_list",
        "never_drop_species", "strong_pathogen_precheck", "parasite_type"]].to_csv(
        out / "item9_funnel_items_knowledge_flags.tsv", sep="\t", index=False)

    # ---------- 标本类型来源核查（只看训练集行） ----------
    cases = pd.read_parquet(P.MNGS1200 / "cases.parquet")
    ctr = cases[cases.studyID.isin(tset)]
    labs = pd.read_parquet(P.MNGS1200 / "labs.parquet")
    cand = pd.read_parquet(P.CANDIDATES)
    kw = ["血培养", "脑脊液", "肺泡", "灌洗", "痰", "胸水", "腹水", "宏基因", "mNGS", "送检", "血液", "外周血", "静脉血", "标本"]
    spec = {
        "cases_columns": list(cases.columns), "labs_columns": list(labs.columns), "candidates_columns": list(cand.columns),
        "train_cases": int(len(ctr)),
        "structured_specimen_field_present": any("标本" in c or "sample" in c.lower() or "样本类型" in c for c in list(cases.columns) + list(labs.columns) + list(cand.columns)),
        "train_text_keyword_hits": {c: {w: int(ctr[c].fillna("").str.contains(w, regex=False).sum()) for w in kw} for c in ("主诉", "入院诊断-病程录")},
        "v2_prompt_code": {
            "DDx_v2_实验/code/cda_infer_v2.py:39-44": "case_text_v2 只写 主诉 与 入院诊断，没有标本字段",
            "DDx_v2_实验/code/notes_v2.py:184,232,279,314,355,384": "index.sample_type 硬编码为 'blood_mngs'，不是逐例字段",
            "DDx_v3_优化/code/cda_infer_v3.py:66-67": "同样只写 主诉 与 入院诊断"},
        "dataset_level_specimen": {
            "mac_inputs2/README:1": "2024年度，1200例血液宏基因检测样本",
            "mac_inputs2/kg_output/KG_Introduction.md:107,181": "本项目样本统一为新生儿血液"},
        "conclusion": "没有逐例标本类型字段；数据说明写明全部为血液（新生儿血液）样本。文本里的脑脊液/痰等是临床事件描述，不是 mNGS 标本类型，不能据此抽取逐例标本类型。因此不存在可按标本分层的逐例差异，依赖部位的条目不需要抽取。"
    }

    # ---------- 第 10 条：统一口径重算 E1 / r2c / r3b2 ----------
    pat = {s: E.pattern_of_detail(gold[s]["P1"], gold[s]["P2"]) for s in train}
    folds = E.stratified_folds(train, pat, n_folds=2, seed=42)
    systems = {
        "E1": None,
        "r2c_raw": "results/graded_p2_r2c/preds_oof.json",
        "r3b2_raw": "results/graded_p2_r3/run/preds_oof.json",
        "r2c_guard_r3c_main": "results/e1_floor_guard_r3c_allrestore/r2c/med_r3f/preds_main_allrestore.json",
        "r3b2_guard_r3c_main": "results/e1_floor_guard_r3c_allrestore/r3b2_prefreeze/med_r3f/preds_main_allrestore.json",
    }
    t10 = []; src10 = {}
    for name, p in systems.items():
        pr = preds if p is None else json.loads((ROOT / p).read_text(encoding="utf-8"))
        src10[name] = {"file": p or "phase1/e1_preds_fold{0,1}.json", "sha256": None if p is None else sha(ROOT / p), "n": len(pr)}
        assert set(pr) == tset, name
        for mode in ("strict", "alias"):
            for fname, ids in (("all", train), ("fold0", folds[0]), ("fold1", folds[1])):
                m = E.evaluate_preds(pr, gold, ids, modes=(mode,))[mode]
                it = m["item"]
                t10.append({"system": name, "mode": mode, "fold": fname, "n": m["n_cases"],
                             "case_4class": m["case_4class"]["accuracy"], "exact": m["exact_report"]["accuracy"],
                             "P1_recall": it["P1_recall"], "P1_precision": it["P1_precision"], "P1_f1": round(it["P1_f1"], 4),
                             "P2_recall": it["P2_recall"], "P2_precision": it["P2_precision"], "P2_f1": round(it["P2_f1"], 4),
                             "macro_f1_4class": round(m["case_4class"]["macro_f1_4class"], 4)})
    pd.DataFrame(t10).to_csv(out / "item10_unified_metrics_existing.tsv", sep="\t", index=False)

    summ = {"api_calls": 0, "test_split_read": False, "v2_results_or_raw_llm_opened": False,
            "inputs_sha256": {"funnel_items": sha(FUNNEL_ITEMS), "rules_med_r3f": sha(RULES),
                              "e1_fold0": sha(P.PHASE1_E1_FOLD0), "e1_fold1": sha(P.PHASE1_E1_FOLD1)},
            "item9_e1_miss_scope": scope, "item9_funnel_groups_precheck": tab,
            "specimen": spec, "item10_sources": src10, "item10_metrics": t10}
    (out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"scope": scope, "precheck": tab, "specimen_struct": spec["structured_specimen_field_present"], "kw": spec["train_text_keyword_hits"]}, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
