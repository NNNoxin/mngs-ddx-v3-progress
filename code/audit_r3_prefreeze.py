"""r3 冻结前审计（新文件）：
1) r2c 误删的 36 条金标准 P2 逐例拆解（附 61 条背景删除作对照）；
2) 金标准 P2_only 而 E1 折外整例判阴的 124 例逐例归因与分布。
只读训练集（E1 折外预测 + 金标准 + labs）；不读测试集；不调用大模型。产物只新建不覆盖。"""
from __future__ import annotations
import argparse, json
from collections import Counter
from pathlib import Path
import pandas as pd
import paths_v3 as P
import eval_oof as EO
import medical_rules_r3 as M

ROOT = Path(__file__).resolve().parents[1]


def safe_write(path, text):
    if path.exists():
        raise SystemExit(f"拒绝覆盖已有文件：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def ratio_bin(r):
    return "<1" if r < 1 else "1-<2" if r < 2 else "2-<5" if r < 5 else ">=5"


def rank_bin(k):
    return "未在候选" if k is None else "1" if k == 1 else "2-3" if k <= 3 else "4-10" if k <= 10 else ">10"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", default="config/medical_rules.json")
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    out = Path(a.outdir)
    out = out if out.is_absolute() else ROOT / out
    if out.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out}")
    rules = M.load_rules(a.rules)
    train = EO.read_train_ids()
    gold = EO.load_gold(train)
    preds = EO.merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    al = EO.expand_aliases()
    canon = lambda x: EO.canonicalize(x, al)
    f0 = set(json.loads(Path(P.PHASE1_E1_FOLD0).read_text(encoding="utf-8")))
    fold_of = {s: 0 if s in f0 else 1 for s in train}
    gram = M.load_gram()
    names = set(gram) | {n for p in preds.values() for n in (p.get("scores") or {})}
    _, flags = M.build_alias_map(rules, names, canon)
    infl = M.load_inflammation(train, rules)
    infl48 = M.load_inflammation(train, rules, rules["inflam_sensitivity_window_hours"])

    def ranked(sid):
        sc = preds[sid].get("scores") or {}
        items = sorted(sc.items(), key=lambda kv: -float(kv[1].get("p_any") or 0))
        return {canon(n): (i + 1, n, s) for i, (n, s) in reversed(list(enumerate(items)))}

    # ---- 1) r2c 误删
    sel = json.loads((ROOT / "results/graded_p2_r2c/selection.json").read_text(encoding="utf-8"))
    drop_cfg = {x["held_out_fold"]: x["config"]["drop_by_stratum"] for x in sel}
    grades = json.loads((ROOT / "results/graded_p2_r2c/item_grades.json").read_text(encoding="utf-8"))
    rows = []
    for g in grades:
        if g["action"] != "drop":
            continue
        sid = g["study_id"]
        rk = ranked(sid)
        p2 = [a for a in preds[sid].get("annotations") or [] if a.get("label") == "P2"]
        p2s = sorted(p2, key=lambda a: -float(a.get("p_any") or 0))
        pos = [canon(a["species"]) for a in p2s].index(canon(g["species"])) + 1
        rule = drop_cfg[fold_of[sid]].get(g["stratum"])
        fl = flags.get(g["species"], {})
        rows.append({
            "study_id": sid, "species": g["species"], "stratum": g["stratum"], "gold": g["gold_audit"],
            "held_out_fold": fold_of[sid], "smrn": g["smrn"], "nc": g["nc"], "ratio": g["ratio"],
            "nc_gt_0": g["nc"] > 0, "p_any": g["p_any"], "e1_rank_all": rk.get(canon(g["species"]), (None,))[0],
            "n_e1_p2": len(p2), "pos_among_e1_p2": pos, "single_p2_case": len(p2) == 1,
            "species_prior_dev_fold": g["species_prior_dev_fold"],
            "trigger_rule": f"stratum={g['stratum']}: prior<{rule[0]} 且 ratio<{rule[1]}" + ("，且炎症不高(旧口径)" if rule[2] else "") if rule else "?",
            "r2c_inflam_high_old": g["inflam_high"],
            "inflam_r3_24h": infl[sid]["status"], "inflam_r3_48h": infl48[sid]["status"],
            "crp": infl[sid]["crp"], "pct": infl[sid]["pct"], "il6": infl[sid]["il6"],
            "colonizer_list": fl.get("colonizer_or_reagent_cn", ""), "never_drop_list": fl.get("never_drop_species_cn", ""),
        })
    df = pd.DataFrame(rows).sort_values(["gold", "stratum", "species", "study_id"])
    out.mkdir(parents=True)
    safe_write(out / "misdrop_36_audit.tsv", df[df.gold == "P2"].to_csv(sep="\t", index=False))
    safe_write(out / "r2c_drop_97_all.tsv", df.to_csv(sep="\t", index=False))
    cmp = {}
    for gl, sub in df.groupby("gold"):
        cmp[gl] = {"n": len(sub), "ratio_median": float(sub.ratio.median()), "smrn_median": float(sub.smrn.median()),
                   "nc_gt_0": int(sub.nc_gt_0.sum()), "single_p2_case": int(sub.single_p2_case.sum()),
                   "pos1_strongest": int((sub.pos_among_e1_p2 == 1).sum()),
                   "inflam_r3": dict(Counter(sub.inflam_r3_24h)), "species": dict(Counter(sub.species).most_common()),
                   "stratum": dict(Counter(sub.stratum)), "trigger_rule": dict(Counter(sub.trigger_rule))}

    # ---- 2) 124 例
    att = []
    neg_ids = []
    for sid in train:
        g1, g2 = gold[sid]["P1"], gold[sid]["P2"]
        p1, p2 = EO.pred_sets(preds[sid])
        if g1 or not g2 or p1 or p2:
            continue
        neg_ids.append(sid)
        rk = ranked(sid)
        for name in sorted(g2):
            hit = rk.get(canon(name))
            if hit:
                k, dn, s = hit
                smrn, nc = float(s.get("smrn") or 0), float(s.get("nc") or 0)
                st = M.stratum_of(dn, s.get("type"), gram, canon)
                pany = float(s.get("p_any") or 0)
            else:
                k, dn, smrn, nc, st, pany = None, name, None, None, None, None
            fl = flags.get(dn, {})
            r = (smrn + 1) / (nc + 1) if smrn is not None else None
            att.append({"study_id": sid, "gold_P2": name, "data_name": dn, "stratum": st or "未在候选",
                        "e1_rank_by_p_any": k, "n_candidates": len(rk), "p_any": pany,
                        "smrn": smrn, "nc": nc, "ratio": None if r is None else round(r, 3),
                        "nc_gt_0": None if nc is None else nc > 0,
                        "colonizer_list": fl.get("colonizer_or_reagent_cn", ""),
                        "never_drop_list": fl.get("never_drop_species_cn", ""),
                        "inflam_r3_24h": infl[sid]["status"], "inflam_r3_48h": infl48[sid]["status"],
                        "crp": infl[sid]["crp"], "pct": infl[sid]["pct"], "il6": infl[sid]["il6"],
                        "n_gold_P2_in_case": len(g2)})
    at = pd.DataFrame(att)
    safe_write(out / "p2only_124_attribution.tsv", at.to_csv(sep="\t", index=False))
    at["rank_bin"] = at.e1_rank_by_p_any.map(lambda k: rank_bin(None if pd.isna(k) else int(k)))
    at["ratio_bin"] = at.ratio.map(lambda r: "未在候选" if pd.isna(r) else ratio_bin(r))
    at["nc"] = at.nc_gt_0.map(lambda x: "未在候选" if x is None or (isinstance(x, float) and pd.isna(x)) else ("NC>0" if x else "NC=0"))
    dist = at.groupby(["stratum", "rank_bin", "ratio_bin", "nc"]).size().reset_index(name="n_gold_P2_items")
    safe_write(out / "p2only_124_distribution.tsv", dist.to_csv(sep="\t", index=False))
    summ = {"n_cases": len(neg_ids), "n_gold_P2_items": len(at),
            "by_stratum": dict(Counter(at.stratum)), "by_rank_bin": dict(Counter(at.rank_bin)),
            "by_ratio_bin": dict(Counter(at.ratio_bin)), "by_nc": dict(Counter(at.nc)),
            "colonizer_items": int((at.colonizer_list != "").sum()),
            "inflam_r3_24h_items": dict(Counter(at.inflam_r3_24h)),
            "smrn_ge": {str(t): int((at.smrn >= t).sum()) for t in (3, 5, 10)},
            "misdrop_compare": cmp, "rules_file": a.rules, "api_calls": 0, "test_split_read": False}
    safe_write(out / "prefreeze_summary.json", json.dumps(summ, ensure_ascii=False, indent=2, default=str))
    print(json.dumps(summ, ensure_ascii=False, default=str)[:6000])


if __name__ == "__main__":
    main()
