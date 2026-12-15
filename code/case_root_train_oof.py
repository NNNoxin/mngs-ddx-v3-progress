"""训练集折外逐例归因：E1 把金标准 P2_only 判成阴性的病例。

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, required=True)
    args = ap.parse_args()
    out = args.outdir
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

    def near_labs(sid):
        sub = labs[labs["study_id"] == sid]
        outl = {}
        for item, key in (("C反应蛋白", "CRP"), ("降钙素原测定(快速法)", "PCT"),
                          ("白细胞介素-6检测(快速法)", "IL6"), ("中性粒细胞百分率", "NEUT_PCT"),
                          ("白细胞", "WBC")):
            rows = sub[sub["item"] == item]
            if rows.empty:
                continue
            # 取 |diff_hours| 最小
            rows = rows.assign(ad=rows["diff_hours"].abs()).sort_values("ad")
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
        if crp in (None, "正常") and pct in (None, "正常", "missing"):
            reasons.append("近窗CRP与PCT均未升高或缺失")
        if crp == "↑" or pct == "↑":
            reasons.append("近窗CRP或PCT升高但仍判阴")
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
