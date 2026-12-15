"""训练集折外逐例归因 r13：E1 把金标准 P2_only 判成阴性的病例（炎症取数改为检测前近窗）。

r13 相对 case_root_train_oof.py 的改动：
1. 炎症读数只取检测前近窗 -W<=diff_hours<=0（主口径 W=24，敏感性 W=48，另给「检测前不限窗」），
   取窗内最接近检测时刻的一次；检测后（diff_hours>0）读数不得使用；窗口内无读数=未知，不当作「未升高」。
2. 旧标签「近窗CRP与PCT均未升高或缺失」拆成「均未升高（至少一项读数正常）」和「均无读数（未知）」。
3. 增加医学阈值口径（medical_rules.json 的 inflam_thresholds / inflam_rule）与实验室自带 ↑ 标记两套对照。
4. 增加单位与量级核对（unit_check）和旧 |diff| 口径对照（legacy）。

只用 split_train.tsv、一声金标准、候选表、物种类型表、labs.parquet、
E1 折外预测 phase1/e1_preds_fold{0,1}.json 和 errors.json。
不读取 split_test.tsv。不调用大模型。不覆盖已有文件。
"""
from __future__ import annotations

import argparse
import collections
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P
import eval_oof as EO

import pandas as pd

LABS = P.MNGS1200 / "labs.parquet"
MED_RULES = P.V3 / "config" / "medical_rules.json" if hasattr(P, "V3") else Path(__file__).resolve().parent.parent / "config" / "medical_rules.json"
INFL_ITEMS = (("C反应蛋白", "CRP"), ("降钙素原测定(快速法)", "PCT"), ("白细胞介素-6检测(快速法)", "IL6"), ("中性粒细胞百分率", "NEUT_PCT"), ("白细胞", "WBC"))
MTBC = set(P.MTBC_CN) | set(P.MTBC_CN_MEMBERS)


def four(p1, p2):
    return EO.four_class(set(p1), set(p2))


def med(xs):
    xs = [x for x in xs if x is not None]
    return None if not xs else round(float(statistics.median(xs)), 3)


def lab_num(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip()
    if s.startswith("<") or s.startswith("＜"):
        try:
            return float(s[1:]) / 2
        except ValueError:
            return None
    if s.startswith(">") or s.startswith("＞"):
        try:
            return float(s[1:])
        except ValueError:
            return None
    try:
        return float(s)
    except ValueError:
        return None


def load_med_rules():
    d = json.loads(MED_RULES.read_text(encoding="utf-8"))
    return d.get("inflam_thresholds", {}), d.get("inflam_rule")


def med_support(lb, thr=None):
    """医学阈值口径（medical_rules.json）：PCT>=0.5 单项即支持；否则 CRP>10、PCT>=0.25、IL-6>7 三项中至少两项。
    返回「支持」「不支持」「未知」。缺读数时：只有在剩余缺失项也不可能凑够时才判「不支持」，否则「未知」。"""
    thr = thr or MED_THR
    crp = (lb.get("CRP") or {}).get("num")
    pct = (lb.get("PCT") or {}).get("num")
    il6 = (lb.get("IL6") or {}).get("num")
    vals = [crp, pct, il6]
    avail = sum(v is not None for v in vals)
    if avail == 0:
        return "未知"
    if pct is not None and pct >= thr["pct_ng_mL_single"]:
        return "支持"
    sat = int(crp is not None and crp > thr["crp_mg_L"]) + int(pct is not None and pct >= thr["pct_ng_mL_pair"]) + int(il6 is not None and il6 > thr["il6_pg_mL"])
    if sat >= 2:
        return "支持"
    missing = 3 - avail
    if pct is None or sat + missing >= 2:
        return "未知"
    return "不支持"


def status_class(lb):
    crp = (lb.get("CRP") or {}).get("status")
    pct = (lb.get("PCT") or {}).get("status")
    if crp == "↑" or pct == "↑":
        return "CRP或PCT标记↑"
    if crp is None and pct is None:
        return "CRP与PCT均无读数(未知)"
    return "CRP与PCT均未↑(至少一项正常)"


MED_THR: dict = {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, required=True)
    ap.add_argument("--window-hours", type=float, default=24.0, help="主口径：检测前近窗上限（小时），敏感性固定另报 48h 与不限窗")
    args = ap.parse_args()
    WIN = float(args.window_hours)
    out = args.outdir
    MED_THR.update(load_med_rules()[0])
    out.mkdir(parents=True, exist_ok=False)

    train_ids = EO.read_train_ids()
    gold = EO.load_gold(train_ids)
    preds = EO.merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    errors = json.loads((P.V2_RESULTS / "phase1" / "errors.json").read_text(encoding="utf-8"))
    e_err = {(r["sid"], r["gold_pat"], r["pred_pat"]) for r in errors if r["axis"] == "E"}

    cand = pd.read_parquet(P.CANDIDATES)
    cand = cand[cand["study_id"].isin(set(train_ids))].copy()
    sp = pd.read_csv(P.SPECIES, sep="\t")
    type_by_cn = dict(zip(sp["Chinese"].astype(str), sp["Type"].astype(str)))

    labs = pd.read_parquet(LABS)
    labs = labs[labs["study_id"].isin(set(train_ids))]
    labs_by_sid = {k: g for k, g in labs.groupby("study_id")}

    def cand_rows(sid):
        sub = cand[cand["study_id"] == sid]
        # 同一中文名可能重复，取最大 SMRN
        best = {}
        for _, r in sub.iterrows():
            name = str(r["Chinese"])
            smrn = float(r["SMRN"]) if pd.notna(r["SMRN"]) else None
            nc = float(r["NC_SMRN"]) if pd.notna(r["NC_SMRN"]) else None
            prev = best.get(name)
            if prev is None or (smrn or 0) > (prev["smrn"] or 0):
                typ = type_by_cn.get(name, "")
                if name in MTBC or "结核" in name:
                    typ = "mtbc"
                best[name] = {
                    "name": name,
                    "smrn": smrn,
                    "nc": nc,
                    "ratio": None if smrn is None or nc is None else round((smrn + 1) / (nc + 1), 3),
                    "gram": None if pd.isna(r["Gram"]) else str(r["Gram"]),
                    "type": typ,
                    "cov": None if pd.isna(r["Cov_rate"]) else str(r["Cov_rate"]),
                }
        return best

    def near_labs(sid, win="main"):
        """win: "main"=检测前 [-WIN,0]；数字=检测前 [-x,0]；None=检测前不限窗；"legacy"=旧口径 |diff_hours| 最小。"""
        sub = labs_by_sid.get(sid)
        outl = {}
        if sub is None:
            return outl
        for item, key in INFL_ITEMS:
            rows = sub[sub["item"] == item]
            if rows.empty:
                continue
            if win == "legacy":
                rows = rows.assign(ad=rows["diff_hours"].abs()).sort_values("ad")
            else:
                cap = WIN if win == "main" else win
                rows = rows[rows["diff_hours"] <= 0]
                if cap is not None:
                    rows = rows[rows["diff_hours"] >= -float(cap)]
                if rows.empty:
                    continue  # 窗口内无读数 = 未知
                rows = rows.sort_values("diff_hours", ascending=False)
            r = rows.iloc[0]
            outl[key] = {
                "value": None if pd.isna(r["value"]) else str(r["value"]),
                "num": lab_num(r["value"]),
                "status": None if pd.isna(r["status"]) else str(r["status"]),
                "diff_hours": None if pd.isna(r["diff_hours"]) else round(float(r["diff_hours"]), 2),
            }
        return outl

    cases = []
    for sid in train_ids:
        g1, g2 = gold[sid]["P1"], gold[sid]["P2"]
        gp = four(g1, g2)
        pr = preds.get(sid) or {}
        pp1, pp2 = EO.pred_sets(pr)
        pp = four(pp1, pp2)
        if gp != "P2_only":
            continue
        rows = cand_rows(sid)
        gold_items = []
        for name in sorted(g2):
            hit = rows.get(name)
            gold_items.append({
                "name": name,
                "in_candidates": hit is not None,
                "smrn": None if hit is None else hit["smrn"],
                "nc": None if hit is None else hit["nc"],
                "ratio": None if hit is None else hit["ratio"],
                "type": None if hit is None else hit["type"],
                "gram": None if hit is None else hit["gram"],
                "e1_reported": name in pp2 or name in pp1,
            })
        detected = list(rows.values())
        max_smrn = max((d["smrn"] or 0) for d in detected) if detected else 0
        gold_smrn = [x["smrn"] for x in gold_items if x["smrn"] is not None]
        cases.append({
            "sid": sid,
            "gold_pat": gp,
            "e1_pat": pp,
            "e1_gate": pr.get("gate"),
            "gold_p2": sorted(g2),
            "e1_p1": sorted(pp1),
            "e1_p2": sorted(pp2),
            "n_gold_p2": len(g2),
            "gold_items": gold_items,
            "n_candidates": len(detected),
            "case_max_smrn": max_smrn,
            "gold_p2_max_smrn": max(gold_smrn) if gold_smrn else None,
            "gold_missing_from_candidates": [x["name"] for x in gold_items if not x["in_candidates"]],
            "labs": near_labs(sid),
            "in_errors_axis_E": (sid, "P2_only", "negative") in e_err,
        })

    miss = [c for c in cases if c["e1_pat"] == "negative"]
    hit = [c for c in cases if c["e1_pat"] == "P2_only"]
    other = [c for c in cases if c["e1_pat"] not in ("negative", "P2_only")]

    def item_stats(group):
        items = [it for c in group for it in c["gold_items"]]
        return {
            "n_cases": len(group),
            "n_gold_p2_items": len(items),
            "n_gold_missing_candidates": sum(1 for it in items if not it["in_candidates"]),
            "smrn_median": med([it["smrn"] for it in items]),
            "nc_median": med([it["nc"] for it in items]),
            "ratio_median": med([it["ratio"] for it in items]),
            "smrn_le_nc": sum(1 for it in items if it["smrn"] is not None and it["nc"] is not None and it["smrn"] <= it["nc"]),
            "smrn_le_2": sum(1 for it in items if it["smrn"] is not None and it["smrn"] <= 2),
            "nc_gt_0": sum(1 for it in items if it["nc"] is not None and it["nc"] > 0),
            "type_counts": dict(collections.Counter(it["type"] or "unknown" for it in items)),
            "gram_counts": dict(collections.Counter(it["gram"] or "unknown" for it in items)),
            "crp_status": dict(collections.Counter((c["labs"].get("CRP") or {}).get("status") or "missing" for c in group)),
            "pct_status": dict(collections.Counter((c["labs"].get("PCT") or {}).get("status") or "missing" for c in group)),
            "n_gold_p2_median": med([c["n_gold_p2"] for c in group]),
            "case_max_smrn_median": med([c["case_max_smrn"] for c in group]),
        }

    # 逐例：把漏判分成可核对的原因类，依据该例自己的候选和检验，不套测试集结论
    for c in miss:
        reasons = []
        items = c["gold_items"]
        if c["gold_missing_from_candidates"]:
            reasons.append("金标准P2不在候选表")
        present = [it for it in items if it["in_candidates"]]
        if present and all((it["smrn"] or 0) <= (it["nc"] or 0) for it in present):
            reasons.append("全部金标准P2的SMRN不高于其NC")
        if present and all((it["smrn"] or 0) <= 2 for it in present):
            reasons.append("全部金标准P2的SMRN<=2")
        if present and any((it["nc"] or 0) > 0 for it in present):
            reasons.append("至少一个金标准P2的NC>0")
        crp = (c["labs"].get("CRP") or {}).get("status")
        pct = (c["labs"].get("PCT") or {}).get("status")
        if crp == "↑" or pct == "↑":
            reasons.append("近窗CRP或PCT升高但仍判阴")
        elif crp is None and pct is None:
            reasons.append("近窗CRP与PCT均无读数（未知，不能视为未升高）")
        else:
            reasons.append("近窗CRP与PCT均未升高（至少一项读数为正常）")
        ms = med_support(c["labs"])
        c["med_inflam_support"] = ms
        reasons.append("医学阈值口径炎症" + ms)
        types = sorted({it["type"] or "unknown" for it in present})
        c["root_tags"] = reasons
        c["gold_types"] = types

    summary = {
        "split": "train_oof",
        "test_split_read": False,
        "api_calls": 0,
        "n_train": len(train_ids),
        "n_gold_P2_only": len(cases),
        "e1_pat_on_gold_P2_only": dict(collections.Counter(c["e1_pat"] for c in cases)),
        "n_gold_P2_only_e1_negative": len(miss),
        "n_gold_P2_only_e1_P2_only": len(hit),
        "n_errors_axis_E_P2_only_to_negative": sum(1 for r in errors if r["axis"] == "E" and r["gold_pat"] == "P2_only" and r["pred_pat"] == "negative"),
        "miss_matches_errors_json": sorted(c["sid"] for c in miss) == sorted(
            r["sid"] for r in errors if r["axis"] == "E" and r["gold_pat"] == "P2_only" and r["pred_pat"] == "negative"
        ),
        "missed": item_stats(miss),
        "e1_correct_P2_only": item_stats(hit),
        "other_pred": item_stats(other),
        "root_tag_counts": dict(collections.Counter(t for c in miss for t in c["root_tags"])),
        "root_tag_combos": dict(collections.Counter(" + ".join(c["root_tags"]) or "无标签" for c in miss)),
    }

    # ---------- 近窗口径对照：legacy(|diff| 最小，r1 口径) / 检测前不限窗 / 检测前 24h / 检测前 48h
    variants = {"legacy_abs_diff_min(r1口径)": "legacy", "pretest_no_cap(diff<=0)": None, "pretest_24h": 24.0, "pretest_48h": 48.0}
    miss_ids = [c["sid"] for c in miss]
    var_tab, var_flags = {}, {}
    for vname, w in variants.items():
        flags = {}
        for sid in miss_ids:
            lb = near_labs(sid, w)
            flags[sid] = {"status_class": status_class(lb), "med": med_support(lb),
                          "il6_up": (lb.get("IL6") or {}).get("status") == "↑",
                          "post_test_used": any((v.get("diff_hours") or 0) > 0 for v in lb.values() if v)}
        var_flags[vname] = flags
        var_tab[vname] = {
            "status_class": dict(collections.Counter(f["status_class"] for f in flags.values())),
            "medical_threshold_support": dict(collections.Counter(f["med"] for f in flags.values())),
            "cases_using_post_test_reading": sum(f["post_test_used"] for f in flags.values()),
        }
    base = var_flags["legacy_abs_diff_min(r1口径)"]
    moves = {}
    for vname in variants:
        if vname.startswith("legacy"):
            continue
        ch = collections.Counter()
        for sid in miss_ids:
            a, b = base[sid]["status_class"], var_flags[vname][sid]["status_class"]
            if a != b:
                ch[a + " -> " + b] += 1
        moves[vname] = dict(ch)
    # 旧「83」里哪些读数本身是检测后或超窗
    r1_elev = [sid for sid in miss_ids if base[sid]["status_class"] == "CRP或PCT标记↑"]
    reasons_gone = {}
    for vname in ("pretest_no_cap(diff<=0)", "pretest_24h", "pretest_48h"):
        still = [sid for sid in r1_elev if var_flags[vname][sid]["status_class"] == "CRP或PCT标记↑"]
        reasons_gone[vname] = {"r1_elevated": len(r1_elev), "still_elevated": len(still), "no_longer_elevated": len(r1_elev) - len(still)}
    # 逐例明细：r1 口径标记↑、但新口径不再标记↑ 的病例
    detail = []
    for sid in r1_elev:
        if var_flags["pretest_24h"][sid]["status_class"] == "CRP或PCT标记↑":
            continue
        lg = near_labs(sid, "legacy")
        n24 = near_labs(sid, 24.0)
        detail.append({"sid": sid,
                       "legacy": {k: {"value": v["value"], "status": v["status"], "diff_hours": v["diff_hours"]} for k, v in lg.items() if k in ("CRP", "PCT", "IL6")},
                       "pretest_24h": {k: {"value": v["value"], "status": v["status"], "diff_hours": v["diff_hours"]} for k, v in n24.items() if k in ("CRP", "PCT", "IL6")},
                       "new_status_class_24h": var_flags["pretest_24h"][sid]["status_class"],
                       "new_med_24h": var_flags["pretest_24h"][sid]["med"]})

    # ---------- 单位与量级核对（训练集全部 labs 行，不含测试集）
    import re as _re
    def _p(v):
        m = _re.match(r"^([<>≤≥＜＞]?)\s*(\d+(?:\.\d+)?)$", str(v).strip())
        return (m.group(1), float(m.group(2))) if m else (None, None)
    unit_check = {"note": "labs.parquet 只有 item/value/status/diff_hours/study_id，没有单位列、没有参考区间列；无法直接核对单位，只能用量级、检出限标记和实验室自带 status 一致性做间接核对。"}
    for item, key in INFL_ITEMS[:3]:
        g = labs[labs["item"] == item].copy()
        g["q"] = g["value"].map(lambda v: _p(v)[0]); g["x"] = g["value"].map(lambda v: _p(v)[1])
        n_unp = int(g["x"].isna().sum()); gg = g[g["x"].notna()]
        nm = gg[gg["status"] == "正常"]["x"]; up = gg[gg["status"] == "↑"]["x"]
        qs = {str(k): round(float(gg["x"].quantile(k)), 3) for k in (0, .1, .25, .5, .75, .9, .99, 1)}
        unit_check[key] = {
            "item": item, "n_rows": int(len(g)), "n_unparsed_value": n_unp, "unparsed_examples": g[g["x"].isna()]["value"].astype(str).value_counts().head(5).to_dict(),
            "qualifier_counts": {str(k): int(v) for k, v in g["q"].fillna("无").value_counts().items()},
            "value_quantiles": qs,
            "status_normal": {"n": int(len(nm)), "max": None if nm.empty else float(nm.max())},
            "status_up": {"n": int(len(up)), "min": None if up.empty else float(up.min()), "median": None if up.empty else float(up.median()), "max": None if up.empty else float(up.max())},
            "status_vs_value_conflicts": {"标记↑但数值<=正常最大值": int(((gg["status"] == "↑") & (gg["x"] <= (nm.max() if len(nm) else -1))).sum()),
                                           "标记正常但数值>=↑最小值": int(((gg["status"] == "正常") & (gg["x"] >= (up.min() if len(up) else 1e18))).sum())},
            "n_at_or_above_cap": {"CRP": int((gg["x"] >= 160).sum()), "PCT": int((gg["x"] >= 100).sum()), "IL6": int((gg["x"] >= 5000).sum())}[key],
            "diff_hours": {"n_post_test(>0)": int((g["diff_hours"] > 0).sum()), "n_in_24h": int(((g["diff_hours"] <= 0) & (g["diff_hours"] >= -24)).sum()), "n_in_48h": int(((g["diff_hours"] <= 0) & (g["diff_hours"] >= -48)).sum()), "min": float(g["diff_hours"].min()), "max": float(g["diff_hours"].max())},
            "rows_per_study_max": int(g.groupby("study_id").size().max()),
        }
    unit_check["thresholds_used_in_medical_rules"] = dict(MED_THR)
    # 全训练集「炎症高」比例对照（不限于 124 例）：任一项（CRP>=10 / PCT>=0.5 / IL6>=7，r2c 口径）、实验室 ↑ 标记、医学阈值口径
    def _hi_any(lb):
        thr = {"CRP": 10.0, "PCT": 0.5, "IL6": 7.0}
        return any((lb.get(k) or {}).get("num") is not None and lb[k]["num"] >= t for k, t in thr.items())
    rate = {}
    for vname, w in (("pretest_no_cap(diff<=0)", None), ("pretest_24h", 24.0), ("pretest_48h", 48.0)):
        n_read = n_any = n_lab_up = n_med = n_med_unk = 0
        for sid in train_ids:
            lb = near_labs(sid, w)
            if not any(k in lb for k in ("CRP", "PCT", "IL6")):
                continue
            n_read += 1
            n_any += int(_hi_any(lb))
            n_lab_up += int(any((lb.get(k) or {}).get("status") == "↑" for k in ("CRP", "PCT", "IL6")))
            m = med_support(lb)
            n_med += int(m == "支持"); n_med_unk += int(m == "未知")
        rate[vname] = {"n_cases_with_any_reading": n_read, "any_item_over_cut(CRP>=10|PCT>=0.5|IL6>=7)": n_any,
                       "any_item_lab_flag_up": n_lab_up, "medical_rule_support": n_med, "medical_rule_unknown": n_med_unk}
    unit_check["train_high_rate"] = rate

    summary["inflam_window"] = {"main_hours": [-WIN, 0.0], "sensitivity_hours": [-48.0, 0.0], "missing_policy": "窗口内无读数=未知，不当作未升高",
                                "medical_rules_file": str(MED_RULES), "medical_thresholds": dict(MED_THR)}
    summary["variants_on_124"] = var_tab
    summary["status_class_moves_vs_legacy"] = moves
    summary["r1_elevated_83_check"] = reasons_gone
    summary["r1_elevated_but_not_in_pretest_24h"] = detail
    summary["unit_check"] = unit_check
    summary["supersedes"] = "results/case_root_train_oof_r1/summary.json 中 root_tag_counts['近窗CRP或PCT升高但仍判阴']=83 的口径（|diff_hours| 最小，未限制检测前）"

    def dump(name, obj):
        p = out / name
        if p.exists():
            raise SystemExit(f"refuse overwrite {p}")
        p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")

    dump("summary.json", summary)
    dump("cases_gold_P2_only_e1_negative.json", miss)
    dump("cases_gold_P2_only_all.json", cases)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
