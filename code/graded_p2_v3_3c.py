"""graded_p2_v3_3c：基于 graded_p2_v3_3.py 的新文件（原文件不动），配合 med_r3e。
r3c 改动：删去删除规则中的炎症条件（原第 55–56 行 cond_infl，及第 59 行 E2 记录）和补报中的炎症否决（原第 90 行）。
医学审核定稿：炎症既不当删除条件，也不当补报条件，只作描述；炎症字段仍写入分级记录，但不参与判定。
用途：只给第 2 条「不许比 E1 更差」保护用（never_drop 判定函数等）；第 6/7/8 条已按负结果结项，不重开，本文件不做折外评估。
以下为原 r3 说明：
第 6、7、8 条 r3（医学门控 + 零调参）。新文件，不覆盖 graded_p2_v3_2c.py。
- 读取冻结的医学规则（默认 config/medical_rules_med_r3b_final.json），所有门槛为固定值；
- 无坐标下降、无阈值网格：配置空间为空集，训练集折外只评一次；
- grade_case 硬执行：never_drop 类型/物种绝不删除；结核单独规则（>=1 条序列不删，NC>0 标疑似污染待复核，不用炎症）；
  常驻/试剂菌名单只禁止补报，不据此删除；补报仅限三类细菌层，标签 P2_待结合临床；
- 炎症只取 diff_hours 在 [-24,0]，PCT>=0.5 或三项至少两项；缺失=unknown；炎症为次要条件；
- 每折 4 类地板只作结果判定（不用于选型）；配对检验与 r2c 相同实现（McNemar、按病例 bootstrap）；
- 附录（不得据此改主结果）：min_smrn 3/10 敏感性、炎症 48h 窗口、med_r3 原「必须炎症支持」变体、去掉 never_drop 保护的反事实。
不调用大模型，不读测试集。"""
from __future__ import annotations
import argparse, copy, hashlib, json
from collections import Counter
from pathlib import Path

import paths_v3 as P
import eval_oof as EO
import medical_rules_r3 as M
from graded_p2_v3_2c import paired_tests, pack, safe_write

ROOT = Path(__file__).resolve().parents[1]
HIGH_RISK_TYPES = None


def is_never_drop(row, rules, flags):
    return (row["stratum"] in rules["never_drop_types"]
            or bool(flags.get(row["name"], {}).get("never_drop_species_cn")))


def is_colonizer(row, flags):
    return bool(flags.get(row["name"], {}).get("colonizer_or_reagent_cn"))


def grade_case(sid, pred0, rows, infl, rules, flags, opts):
    """opts: min_smrn, require_support(bool), protect(bool: never_drop 保护开关，仅反事实用)。"""
    pred = copy.deepcopy(pred0)
    anns = list(pred.get("annotations") or [])
    by = {r["name"]: r for r in rows}
    p2 = [a for a in anns if a.get("label") == "P2"]
    top = max((float(a.get("p_any") or 0) for a in p2), default=0.0)
    ist = infl["status"]
    dr = rules["drop_rule"]
    new, grades = [], []
    for a in anns:
        row = by.get(a["species"])
        if a.get("label") == "P1" and row is not None and row["stratum"] == "mtbc" and row["nc"] > 0:
            grades.append(dict(base_rec(sid, row, infl), e1_label="P1", action="keep", grade="疑似污染待复核（结核，NC>0，仍不删）"))
        if a.get("label") != "P2" or row is None:
            new.append(a)
            continue
        reasons = []
        nd = is_never_drop(row, rules, flags)
        fungi_protected = row["stratum"] == "fungi" and "skin_fungi:" not in flags.get(row["name"], {}).get("colonizer_or_reagent_cn", "")
        cond_strong = len(p2) >= 2 and float(a.get("p_any") or 0) < top - 1e-12
        cond_ratio = row["smrn"] < row["nc"]
        # r3c：删除 drop_rule E2 炎症条件，炎症不参与删除判定
        would_drop_rule = cond_strong and cond_ratio
        if not cond_strong: reasons.append("E1:唯一或最强P2")
        if not cond_ratio: reasons.append("E3:SMRN>=NC")
        if fungi_protected: reasons.append("E4:非马拉色菌真菌")
        if nd: reasons.append("never_drop")
        drop = would_drop_rule and not fungi_protected and not nd if opts.get("protect", True) else would_drop_rule
        if row["stratum"] == "mtbc":
            grade = "疑似污染待复核（结核，NC>0，仍不删）" if row["nc"] > 0 else "结核：不删"
            drop = drop and not opts.get("protect", True)
        elif drop:
            grade = "background_待复核"
        else:
            grade = "保留（E1 P2）"
        grades.append(dict(base_rec(sid, row, infl), e1_label="P2", action="drop" if drop else "keep", grade=grade,
                           rule_would_drop_without_protection=bool(would_drop_rule),
                           protected_by=[r for r in reasons if r in ("never_drop",) or r.startswith("E4")] if would_drop_rule else [],
                           keep_reasons=reasons if not drop else []))
        if not drop:
            new.append(a)
    p1n = [a for a in anns if a.get("label") == "P1"]
    if not p1n and not p2:
        rs = rules["rescue"]
        srt = sorted(rows, key=lambda r: -r["p_any"])
        if srt:
            r = srt[0]
            checks = {
                "allowed_stratum": r["stratum"] in rs["allowed_strata"],
                "named_species": bool(r["name"].strip("-")) and "*" not in r["name"],
                "not_colonizer": not is_colonizer(r, flags),
                "not_never_drop": not is_never_drop(r, rules, flags),
                "ratio_ge_min": r["ratio"] >= rs["min_ratio"],
                "smrn_ge_min": r["smrn"] >= opts["min_smrn"],
                "nc_lt_smrn": r["nc"] < r["smrn"],
                # r3c：删除炎症否决补报；炎症只作描述
            }
            if all(checks.values()):
                new.append({"species": r["name"], "label": "P2", "grade": rs["label"],
                            "confidence": r["p_any"], "p_any": r["p_any"], "p_p1": r["p_p1"],
                            "smrn": r["smrn"], "nc": r["nc"], "type": r["type"],
                            "rationale": f"r3_rescue: rank1 ratio={r['ratio']:.2f} SMRN={r['smrn']:.0f} NC={r['nc']:.0f} 炎症={ist}"})
                grades.append(dict(base_rec(sid, r, infl), e1_label="none", action="add",
                                   grade=rs["label"],
                                   evidence_fields=checks))
            else:
                grades.append(dict(base_rec(sid, r, infl), e1_label="none", action="no_add",
                                   grade="未补报", failed_checks=[k for k, v in checks.items() if not v]))
    pred["annotations"] = new
    labels = [a.get("label") for a in new]
    pred["gate"] = "P1_positive" if "P1" in labels else ("P2_only" if "P2" in labels else "negative")
    return pred, grades


def base_rec(sid, row, infl):
    return {"study_id": sid, "species": row["name"], "stratum": row["stratum"], "smrn": row["smrn"],
            "nc": row["nc"], "ratio": round(row["ratio"], 3), "p_any": round(row["p_any"], 4),
            "inflam_status": infl["status"], "crp": infl["crp"], "pct": infl["pct"], "il6": infl["il6"]}


def build_rows(preds, ids, gram, canon):
    out = {}
    for sid in ids:
        rows, seen = [], set()
        for name, sc in (preds[sid].get("scores") or {}).items():
            if name in seen:
                continue
            seen.add(name)
            smrn, nc = float(sc.get("smrn") or 0), float(sc.get("nc") or 0)
            rows.append({"name": name, "type": sc.get("type"), "stratum": M.stratum_of(name, sc.get("type"), gram, canon),
                         "smrn": smrn, "nc": nc, "ratio": (smrn + 1) / (nc + 1),
                         "p_any": float(sc.get("p_any") or 0), "p_p1": float(sc.get("p_p1") or 0)})
        out[sid] = rows
    return out


def run(preds, ids, rows, infl, rules, flags, opts):
    out, grades = {}, []
    for sid in ids:
        p, g = grade_case(sid, preds[sid], rows[sid], infl[sid], rules, flags, opts)
        out[sid] = p
        grades.extend(g)
    return out, grades


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", default="config/medical_rules_med_r3b_final.json")
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    out = Path(a.outdir)
    out = out if out.is_absolute() else ROOT / out
    if out.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out}")
    rp = Path(a.rules) if Path(a.rules).is_absolute() else ROOT / a.rules
    rules_sha = hashlib.sha256(rp.read_bytes()).hexdigest()
    rules = M.load_rules(rp)
    train = EO.read_train_ids()
    gold = EO.load_gold(train)
    preds = EO.merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    al = EO.expand_aliases()
    canon = lambda x: EO.canonicalize(x, al)
    f0 = set(json.loads(Path(P.PHASE1_E1_FOLD0).read_text(encoding="utf-8")))
    folds = {0: [s for s in train if s in f0], 1: [s for s in train if s not in f0]}
    gram = M.load_gram()
    names = set(gram) | {n for p in preds.values() for n in (p.get("scores") or {})}
    data_names = {n for s in train for n in (preds[s].get("scores") or {})}
    amap, flags = M.build_alias_map(rules, names, canon)
    infl = M.load_inflammation(train, rules)
    rows = build_rows(preds, train, gram, canon)
    main_opts = {"min_smrn": rules["rescue"]["min_smrn_raw"], "require_support": False, "protect": True}
    new, grades = run(preds, train, rows, infl, rules, flags, main_opts)

    # ---- 主结果：只评一次
    before, after = pack(EO.evaluate_preds(preds, gold, train)), pack(EO.evaluate_preds(new, gold, train))
    per_fold = {}
    for f, ids in folds.items():
        b = EO.evaluate_preds({s: preds[s] for s in ids}, gold, ids)
        n = EO.evaluate_preds({s: new[s] for s in ids}, gold, ids)
        bf = int(b["strict"]["case_4class"]["accuracy"].split("/")[0])
        nf = int(n["strict"]["case_4class"]["accuracy"].split("/")[0])
        per_fold[f"fold{f}_heldout_file"] = {"n": len(ids), "E1": pack(b), "r3": pack(n),
                                             "floor_4class_E1": f"{bf}/{len(ids)}", "r3_4class": f"{nf}/{len(ids)}",
                                             "floor_met": nf >= bf}
    tests = paired_tests(preds, new, gold, train)
    gold_of = {}
    for s in train:
        g1 = {canon(x) for x in gold[s]["P1"]}; g2 = {canon(x) for x in gold[s]["P2"]}
        for r in rows[s]:
            gold_of[(s, r["name"])] = "P1" if canon(r["name"]) in g1 else "P2" if canon(r["name"]) in g2 else "bg"
    for g in grades:
        g["gold_audit"] = gold_of.get((g["study_id"], g["species"]), "bg")
    act = Counter(f"{g['action']}|{g['gold_audit']}" for g in grades if g["action"] in ("drop", "add"))
    by_st = Counter(f"{g['stratum']}|{g['action']}|{g['gold_audit']}" for g in grades if g["action"] in ("drop", "add"))
    adds = [g for g in grades if g["action"] == "add"]
    drops = [g for g in grades if g["action"] == "drop"]
    no_add = Counter(c for g in grades if g["action"] == "no_add" for c in g["failed_checks"])
    prot = [g for g in grades if g.get("rule_would_drop_without_protection") and g["action"] == "keep"]
    mtbc_flags = [g for g in grades if g["stratum"] == "mtbc"]

    # ---- 反事实：去掉 never_drop/E4 保护（只统计，不作方案）
    _, cg = run(preds, train, rows, infl, rules, flags, dict(main_opts, protect=False))
    for g in cg:
        g["gold_audit"] = gold_of.get((g["study_id"], g["species"]), "bg")
    cf_drop = [g for g in cg if g["action"] == "drop"]
    cf_extra = [g for g in cf_drop if not any(d["study_id"] == g["study_id"] and d["species"] == g["species"] for d in drops)]

    # ---- 附录敏感性（预先声明，不得据此改主结果）
    appendix = {}
    variants = {"min_smrn_3": dict(main_opts, min_smrn=3), "min_smrn_10": dict(main_opts, min_smrn=10),
                "med_r3_require_inflam_support": dict(main_opts, require_support=True)}
    for k, o in variants.items():
        vp, vg = run(preds, train, rows, infl, rules, flags, o)
        for g in vg:
            g["gold_audit"] = gold_of.get((g["study_id"], g["species"]), "bg")
        appendix[k] = {"strict": pack(EO.evaluate_preds(vp, gold, train))["strict"],
                       "actions": dict(Counter(f"{g['action']}|{g['gold_audit']}" for g in vg if g["action"] in ("drop", "add")))}
    infl48 = M.load_inflammation(train, rules, rules["inflam_sensitivity_window_hours"])
    vp, vg = run(preds, train, rows, infl48, rules, flags, main_opts)
    for g in vg:
        g["gold_audit"] = gold_of.get((g["study_id"], g["species"]), "bg")
    appendix["inflam_window_48h"] = {"strict": pack(EO.evaluate_preds(vp, gold, train))["strict"],
                                     "actions": dict(Counter(f"{g['action']}|{g['gold_audit']}" for g in vg if g["action"] in ("drop", "add")))}

    # ---- 别名映射表
    alias_out = {"rules_version": rules["version"], "lists": amap, "entries_not_in_train_data": {}}
    for top, d in amap.items():
        miss = [e for e, v in d.items() if not any(n in data_names for n in v["matched_data_names"])]
        alias_out["entries_not_in_train_data"][top] = {"n": len(miss), "of": len(d), "entries": miss}
    istat = Counter(v["status"] for v in infl.values())

    out.mkdir(parents=True)
    safe_write(out / "preds_oof.json", json.dumps(new, ensure_ascii=False))
    safe_write(out / "item_grades.json", json.dumps(grades, ensure_ascii=False, indent=1, default=str))
    safe_write(out / "medical_alias_map.json", json.dumps(alias_out, ensure_ascii=False, indent=1))
    summary = {
        "rules_file": str(rp.relative_to(ROOT)), "rules_version": rules["version"], "rules_sha256": rules_sha,
        "tuning": "无调参：配置空间为空集；训练集折外只评一次",
        "before_E1_train_oof": before, "after_r3_train_oof": after, "per_fold_floor_check": per_fold,
        "paired_tests_vs_E1": tests,
        "action_by_gold": dict(act), "action_by_stratum_gold": dict(by_st),
        "add_total": len(adds), "add_gold_P2": sum(g["gold_audit"] == "P2" for g in adds),
        "add_detail": adds, "drop_total": len(drops), "drop_detail": drops,
        "no_add_failed_checks_count": dict(no_add),
        "protection": {"kept_by_never_drop_or_E4_though_drop_rule_fired": len(prot),
                       "of_which_gold": dict(Counter(g["gold_audit"] for g in prot)), "detail": prot,
                       "counterfactual_without_protection_extra_drops": len(cf_extra),
                       "counterfactual_extra_drops_by_gold": dict(Counter(g["gold_audit"] for g in cf_extra)),
                       "counterfactual_extra_detail": cf_extra},
        "mtbc_items": mtbc_flags,
        "inflammation": {"window_hours": rules["inflam_window_hours"], "rule": rules["inflam_rule"],
                         "status_counts_train": dict(istat)},
        "appendix_sensitivity_not_for_selection": appendix,
        "api_calls": 0, "test_split_read": False,
    }
    safe_write(out / "summary.json", json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    print(json.dumps({"before": before["strict"], "after": after["strict"], "after_alias": after["alias"],
                      "per_fold": {k: (v["floor_4class_E1"], v["r3_4class"], v["floor_met"]) for k, v in per_fold.items()},
                      "actions": dict(act), "add": len(adds), "prot": len(prot), "cf_extra": dict(Counter(g["gold_audit"] for g in cf_extra)),
                      "infl": dict(istat), "tests": tests["strict"], "appendix": {k: (v["strict"]["case_4class"], v["strict"]["exact_report"], v["strict"]["P2_f1"]) for k, v in appendix.items()},
                      "alias_missing": {k: v["n"] for k, v in alias_out["entries_not_in_train_data"].items()}}, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
