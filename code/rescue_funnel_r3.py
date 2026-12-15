"""补报漏斗（r3 冻结前审计，新文件）。门槛取已冻结 med_r3（config/medical_rules.json）。
三组：A=金标 P2_only 且 E1 整例判阴 124 例中的 141 条金标 P2；B=金标 P2_only 且 E1 判对 P2_only 的 177 例中的 257 条金标 P2；
C=背景：E1 整例判阴的全部训练病例中，非金标（非 P1/P2）的候选条目。
逐道门（顺序累计）：ratio>=2 → SMRN>=5 → NC<SMRN → 非定植/试剂名单 → 近窗炎症支持(24h)。
另算综合征通道读数门（监督员 03:07）：SMRN>NC、SMRN>=3、细菌层、非定植名单。
只读训练集；不读测试集；不调用大模型；不打开主诉/入院诊断文本。"""
from __future__ import annotations
import argparse, hashlib, json
from collections import Counter
from pathlib import Path
import pandas as pd
import paths_v3 as P
import eval_oof as EO
import medical_rules_r3 as M

ROOT = Path(__file__).resolve().parents[1]
BACT = ("bacteria_G+", "bacteria_G-", "bacteria_other")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", default="config/medical_rules.json")
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    out = ROOT / a.outdir
    if out.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out}")
    rp = ROOT / a.rules
    rules = M.load_rules(rp)
    sha = hashlib.sha256(rp.read_bytes()).hexdigest()
    train = EO.read_train_ids(); gold = EO.load_gold(train)
    preds = EO.merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    al = EO.expand_aliases(); canon = lambda x: EO.canonicalize(x, al)
    gram = M.load_gram()
    names = set(gram) | {n for p in preds.values() for n in (p.get("scores") or {})}
    _, flags = M.build_alias_map(rules, names, canon)
    infl = M.load_inflammation(train, rules)
    rows = []
    for sid in train:
        g1 = {canon(x) for x in gold[sid]["P1"]}; g2 = {canon(x) for x in gold[sid]["P2"]}
        p1, p2 = EO.pred_sets(preds[sid])
        p1c = {canon(x) for x in p1}; p2c = {canon(x) for x in p2}
        e1neg = not p1 and not p2
        grp_gold = None
        if not g1 and g2 and e1neg:
            grp_gold = "A_missed_141"
        elif not g1 and g2 and not p1 and p2 and p2c == g2:
            grp_gold = None  # placeholder
        e1_right_p2only = (not g1 and g2 and not p1c and p2c and EO.four_class(p1c, p2c) == EO.four_class(g1, g2))
        sc = {canon(n): (n, s) for n, s in (preds[sid].get("scores") or {}).items()}
        def rec(group, cn, gl):
            n, s = sc.get(cn, (cn, None))
            if s is None:
                return {"group": group, "study_id": sid, "species": n, "gold": gl, "in_candidates": False}
            smrn, nc = float(s.get("smrn") or 0), float(s.get("nc") or 0)
            return {"group": group, "study_id": sid, "species": n, "gold": gl, "in_candidates": True,
                    "stratum": M.stratum_of(n, s.get("type"), gram, canon), "smrn": smrn, "nc": nc,
                    "ratio": (smrn + 1) / (nc + 1),
                    "colonizer": bool(flags.get(n, {}).get("colonizer_or_reagent_cn")),
                    "inflam": infl[sid]["status"]}
        if grp_gold:
            for cn in sorted(g2):
                rows.append(rec("A_missed_141", cn, "P2"))
        if e1_right_p2only:
            for cn in sorted(g2):
                rows.append(rec("B_e1_correct_P2only_257", cn, "P2"))
        if e1neg:
            for cn in sorted(sc):
                if cn not in g1 and cn not in g2:
                    rows.append(rec("C_background_e1neg", cn, "bg"))
    df = pd.DataFrame(rows)
    ic = df.in_candidates.astype(bool)
    gates = [
        ("G0 起始", ic | ~ic),
        ("G0b 在候选表", ic),
        ("G1 ratio>=2", ic & (df.ratio >= rules["rescue"]["min_ratio"])),
    ]
    g = gates[-1][1]
    g = g & (df.smrn >= rules["rescue"]["min_smrn_raw"]); gates.append(("G2 SMRN>=5", g))
    g = g & (df.nc < df.smrn); gates.append(("G3 NC<SMRN", g))
    g = g & (df.colonizer == False); gates.append(("G4 非定植/试剂名单", g))
    g = g & (df.inflam == "support"); gates.append(("G5 近窗炎症支持(24h)", g))
    ch = ic & (df.smrn > df.nc) & (df.smrn >= 3)
    ch_gates = [("S1 SMRN>NC 且 SMRN>=3", ch)]
    ch = ch & df.stratum.isin(BACT); ch_gates.append(("S2 + 细菌层", ch))
    ch = ch & (df.colonizer == False); ch_gates.append(("S3 + 非定植/试剂名单（综合征通道读数门最终）", ch))
    tab = []
    groups = ["A_missed_141", "B_e1_correct_P2only_257", "C_background_e1neg"]
    tot = {gr: int((df.group == gr).sum()) for gr in groups}
    for label, mask in gates + ch_gates:
        row = {"gate": label}
        for gr in groups:
            n = int((mask & (df.group == gr)).sum())
            row[gr] = n
            row[gr + "_pct"] = round(100 * n / tot[gr], 1) if tot[gr] else None
        tab.append(row)
    out.mkdir(parents=True)
    pd.DataFrame(tab).to_csv(out / "rescue_funnel.tsv", sep="\t", index=False)
    df.to_csv(out / "rescue_funnel_items.tsv", sep="\t", index=False)
    fin = df[ch & df.group.isin(groups)]
    fin[["group", "study_id", "species", "gold", "stratum", "smrn", "nc", "ratio", "inflam"]].to_csv(
        out / "syndrome_channel_read_gate_pass.tsv", sep="\t", index=False)
    summ = {"rules_file": a.rules, "rules_version": rules["version"], "rules_sha256": sha,
            "group_totals": tot, "n_e1_negative_cases": int(df[df.group == "C_background_e1neg"].study_id.nunique()),
            "funnel": tab,
            "syndrome_channel_read_gate_by_group_stratum": {gr: dict(Counter(fin[fin.group == gr].stratum)) for gr in groups},
            "note": "C 组为 E1 整例判阴病例中非金标的全部候选条目（误补上限的分母）；A/B 中不在候选表的条目在 G0b 起不计",
            "api_calls": 0, "test_split_read": False, "clinical_text_opened": False}
    (out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"totals": tot, "funnel": tab, "channel": summ["syndrome_channel_read_gate_by_group_stratum"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
