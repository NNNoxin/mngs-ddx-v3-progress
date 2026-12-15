"""第 6、7、8 条 r2：条目级 P2 分级，按菌类型分层，依据 SMRN/NC + 近窗炎症 + 物种经验。

相对 r1 的三处改动：
1. 去掉折外泄漏：物种经验表只用开发折本身，在开发折上打分时对当前病例做留一（扣掉本例贡献），
   留出折打分时用开发折整折的经验，绝不读留出折金标准。
2. 依据补齐第 6 条原文：SMRN/NC 比值、菌类型（细菌 G+/G-/其他、真菌、病毒、结核复合群等）、
   近窗炎症指标（CRP / PCT / IL-6，取距检测最近一次）。
3. 不再只处理「同一病例已报多个 P2」：E1 整例判阴的病例里，弱 P2 候选也逐条判一次，
   够证据就补报，对应第 6 条「不再整例判阴清掉弱 P2」。

阈值按菌类型分层（第 8 条 S6），每层单独选 drop / add 规则，坐标下降在开发折上选，
并加硬约束：开发折病例级 4 类不得低于 E1。不调用大模型。不读测试集。不覆盖已有文件。
"""
from __future__ import annotations

import argparse
import copy
import json
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

import paths_v3 as P
import eval_oof as EO

ROOT = Path(__file__).resolve().parents[1]

STRATA = ["bacteria_G+", "bacteria_G-", "bacteria_other", "fungi", "virus",
          "mtbc", "ntm", "parasite", "other"]

INFL_ITEMS = {"C反应蛋白": "crp", "降钙素原测定(快速法)": "pct", "白细胞介素-6检测(快速法)": "il6"}
INFL_CUT = {"crp": 10.0, "pct": 0.5, "il6": 7.0}


def safe_write(path: Path, text: str) -> None:
    if path.exists():
        raise SystemExit(f"拒绝覆盖已有文件：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def lab_num(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip()
    if s[:1] in "<>＜＞":
        try:
            x = float(s[1:])
        except ValueError:
            return None
        return x / 2 if s[0] in "<＜" else x
    try:
        return float(s)
    except ValueError:
        return None


def load_inflammation(train_ids):
    labs = pd.read_parquet(P.MNGS1200 / "labs.parquet")
    labs = labs[labs["study_id"].isin(set(train_ids))]
    latest = defaultdict(dict)
    for _, r in labs.iterrows():
        key = INFL_ITEMS.get(r["item"])
        if not key:
            continue
        prev = latest[r["study_id"]].get(key)
        hours = float(r["diff_hours"])
        if prev is None or hours > prev[1]:
            latest[r["study_id"]][key] = (lab_num(r["value"]), hours)
    out = {}
    for sid in train_ids:
        d = latest.get(sid) or {}
        vals = {k: (d.get(k) or (None, None))[0] for k in ("crp", "pct", "il6")}
        high = any(vals[k] is not None and vals[k] >= INFL_CUT[k] for k in vals)
        known = any(vals[k] is not None for k in vals)
        out[sid] = {"high": high, "known": known,
                    "crp": vals["crp"], "pct": vals["pct"], "il6": vals["il6"]}
    return out


def load_gram():
    sp = pd.read_csv(P.SPECIES, sep="\t")
    return {str(r["Chinese"]): str(r["Gram"]) for _, r in sp.iterrows()}


def stratum_of(name, typ, gram_by, canon):
    cn = canon(name)
    if typ == "mtbc" or name in P.MTBC_CN_MEMBERS or cn == P.MTBC_CN:
        return "mtbc"
    if typ in ("fungi", "virus", "ntm", "parasite"):
        return typ
    if typ == "bacteria":
        g = gram_by.get(name, "")
        if g == "G+":
            return "bacteria_G+"
        if g in ("G-", "类似G-"):
            return "bacteria_G-"
        return "bacteria_other"
    return "other"


def build_entries(train_ids, preds, gold, canon, gram_by, infl):
    entries = {}
    for sid in train_ids:
        pred = preds[sid]
        anns = pred.get("annotations") or []
        p1 = {canon(a["species"]) for a in anns if a.get("label") == "P1"}
        p2 = {canon(a["species"]) for a in anns if a.get("label") == "P2"}
        g1 = {canon(x) for x in gold[sid]["P1"]}
        g2 = {canon(x) for x in gold[sid]["P2"]}
        rows, seen = [], set()
        for name, sc in (pred.get("scores") or {}).items():
            cn = canon(name)
            if cn in seen:
                continue
            seen.add(cn)
            smrn = float(sc.get("smrn") or 0)
            nc = float(sc.get("nc") or 0)
            rows.append({
                "name": name, "canon": cn, "type": sc.get("type"),
                "stratum": stratum_of(name, sc.get("type"), gram_by, canon),
                "smrn": smrn, "nc": nc, "ratio": (smrn + 1) / (nc + 1),
                "p_any": float(sc.get("p_any") or 0), "p_p1": float(sc.get("p_p1") or 0),
                "reported_p1": cn in p1, "reported_p2": cn in p2,
                "gold": "P2" if cn in g2 else "P1" if cn in g1 else "bg",
            })
        entries[sid] = {"rows": rows, "n_p2": len(p2), "neg": (not p1 and not p2),
                        "infl": infl[sid]}
    return entries


def build_counts(entries, case_ids):
    """S2 经验：开发折里每个物种被检出时是金标准病原的比例，并按菌类型汇总。"""
    spc = defaultdict(lambda: [0, 0])
    typ = defaultdict(lambda: [0, 0])
    per_case = {}
    for sid in case_ids:
        contrib = []
        for r in entries[sid]["rows"]:
            g = 1 if r["gold"] != "bg" else 0
            spc[r["canon"]][0] += g
            spc[r["canon"]][1] += 1
            typ[r["stratum"]][0] += g
            typ[r["stratum"]][1] += 1
            contrib.append((r["canon"], r["stratum"], g))
        per_case[sid] = contrib
    return {"spc": spc, "typ": typ, "per_case": per_case}


def prior_of(counts, sid, row, loo, alpha=2.0):
    g, n = counts["spc"][row["canon"]]
    tg, tn = counts["typ"][row["stratum"]]
    if loo:
        for cn, st, gg in counts["per_case"].get(sid, []):
            if cn == row["canon"]:
                g -= gg
                n -= 1
            if st == row["stratum"]:
                tg -= gg
                tn -= 1
    type_rate = (tg + 1) / (tn + 2)
    return (g + alpha * type_rate) / (n + alpha), n, round(type_rate, 4)


def blank_cfg():
    return {"drop": {st: None for st in STRATA}, "add": {st: None for st in STRATA},
            "protect_top": True}


def grade_case(sid, case, counts, cfg, loo, canon, preds):
    """对一个病例的每个候选条目做分级。返回新预测和分级记录。"""
    pred = copy.deepcopy(preds[sid])
    anns = list(pred.get("annotations") or [])
    by_canon = {r["canon"]: r for r in case["rows"]}
    top_pany = max((r["p_any"] for r in case["rows"] if r["reported_p2"]), default=0.0)
    high = case["infl"]["high"]
    new_anns, grades = [], []
    for a in anns:
        if a.get("label") != "P2":
            new_anns.append(a)
            continue
        row = by_canon.get(canon(a["species"]))
        if row is None:
            new_anns.append(a)
            continue
        pr, n, type_rate = prior_of(counts, sid, row, loo)
        rule = cfg["drop"].get(row["stratum"])
        drop = False
        if rule is not None:
            dp, dr, need_low_infl = rule
            drop = pr < dp and row["ratio"] < dr
            if need_low_infl and high:
                drop = False
            if cfg["protect_top"] and case["n_p2"] >= 2 and row["p_any"] >= top_pany - 1e-12:
                drop = False
        if drop:
            grade = "background"
        elif pr >= 0.35 and row["ratio"] >= 2.0 and (high or row["smrn"] >= 5):
            grade = "true_P2"
        else:
            grade = "insufficient"
        grades.append({
            "study_id": sid, "species": a["species"], "stratum": row["stratum"],
            "smrn": row["smrn"], "nc": row["nc"], "ratio": round(row["ratio"], 3),
            "p_any": round(row["p_any"], 4), "species_prior_dev_fold": round(pr, 4),
            "dev_fold_n": n, "type_rate_dev_fold": type_rate,
            "inflam_high": high, "inflam_known": case["infl"]["known"],
            "crp": case["infl"]["crp"], "pct": case["infl"]["pct"], "il6": case["infl"]["il6"],
            "e1_reported_p2": True, "case_e1_negative": case["neg"],
            "grade": grade, "action": "drop" if drop else "keep",
        })
        if not drop:
            new_anns.append(a)
    if case["neg"]:
        cands = []
        for row in case["rows"]:
            rule = cfg["add"].get(row["stratum"])
            if rule is None or row["reported_p1"] or row["reported_p2"]:
                continue
            pr, n, type_rate = prior_of(counts, sid, row, loo)
            ap, apany, ar, need_high = rule
            ok = pr >= ap and row["p_any"] >= apany and row["ratio"] >= ar
            if need_high and not high:
                ok = False
            if not ok:
                continue
            cands.append((row["p_any"], row, pr, n, type_rate))
        cands.sort(key=lambda x: x[0], reverse=True)
        for _, row, pr, n, type_rate in cands[:1]:
            new_anns.append({
                "species": row["name"], "label": "P2", "confidence": row["p_any"],
                "p_any": row["p_any"], "p_p1": row["p_p1"], "smrn": row["smrn"],
                "nc": row["nc"], "type": row["type"], "rationale": "graded_p2_rescue",
            })
            grades.append({
                "study_id": sid, "species": row["name"], "stratum": row["stratum"],
                "smrn": row["smrn"], "nc": row["nc"], "ratio": round(row["ratio"], 3),
                "p_any": round(row["p_any"], 4), "species_prior_dev_fold": round(pr, 4),
                "dev_fold_n": n, "type_rate_dev_fold": type_rate,
                "inflam_high": high, "inflam_known": case["infl"]["known"],
                "crp": case["infl"]["crp"], "pct": case["infl"]["pct"], "il6": case["infl"]["il6"],
                "e1_reported_p2": False, "case_e1_negative": True,
                "grade": "true_P2", "action": "add",
            })
    pred["annotations"] = new_anns
    labels = [a.get("label") for a in new_anns]
    pred["gate"] = "P1_positive" if "P1" in labels else ("P2_only" if "P2" in labels else "negative")
    return pred, grades


def apply_cfg(entries, case_ids, counts, cfg, loo, canon, preds):
    out, grades = {}, []
    for sid in case_ids:
        pred, g = grade_case(sid, entries[sid], counts, cfg, loo, canon, preds)
        out[sid] = pred
        grades.extend(g)
    return out, grades


DROP_RULES = [None] + [(dp, dr, low)
                       for dp in (0.10, 0.20, 0.35)
                       for dr in (1.5, 2.5, 6.0)
                       for low in (False, True)]

ADD_RULES = [None] + [(ap, apany, ar, hi)
                      for ap in (0.20, 0.35, 0.50)
                      for apany in (0.08, 0.14, 0.20)
                      for ar in (1.0, 2.0)
                      for hi in (False, True)]


def pack(metrics):
    out = {}
    for mode in ("strict", "alias"):
        s = metrics[mode]
        out[mode] = {
            "case_4class": s["case_4class"]["accuracy"],
            "exact_report": s["exact_report"]["accuracy"],
            "P1_recall": s["item"]["P1_recall"], "P1_precision": s["item"]["P1_precision"],
            "P1_f1": round(s["item"]["P1_f1"], 4),
            "P2_recall": s["item"]["P2_recall"], "P2_precision": s["item"]["P2_precision"],
            "P2_f1": round(s["item"]["P2_f1"], 4),
        }
    return out


def key_of(metrics, base_four):
    s = metrics["strict"]
    four = int(s["case_4class"]["accuracy"].split("/")[0])
    exact = int(s["exact_report"]["accuracy"].split("/")[0])
    # 硬约束：开发折 4 类不得低于 E1，否则该配置不可选
    if four < base_four:
        return (-1, -1, -1.0, -1.0)
    return (exact, four, s["item"]["P2_f1"], s["item"]["P1_f1"])


def select_cfg(entries, dev_ids, counts, gold, canon, preds, passes=2):
    base_four = int(EO.evaluate_preds({s: preds[s] for s in dev_ids}, gold, dev_ids)
                    ["strict"]["case_4class"]["accuracy"].split("/")[0])
    cfg = blank_cfg()
    pred, _ = apply_cfg(entries, dev_ids, counts, cfg, True, canon, preds)
    best = key_of(EO.evaluate_preds(pred, gold, dev_ids), base_four)
    for _ in range(passes):
        for st in STRATA:
            for field, rules in (("drop", DROP_RULES), ("add", ADD_RULES)):
                cur = cfg[field][st]
                best_rule = cur
                for rule in rules:
                    if rule == cur:
                        continue
                    cfg[field][st] = rule
                    pred, _ = apply_cfg(entries, dev_ids, counts, cfg, True, canon, preds)
                    k = key_of(EO.evaluate_preds(pred, gold, dev_ids), base_four)
                    if k > best:
                        best, best_rule = k, rule
                cfg[field][st] = best_rule
    pred, _ = apply_cfg(entries, dev_ids, counts, cfg, True, canon, preds)
    return cfg, pack(EO.evaluate_preds(pred, gold, dev_ids)), base_four


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()
    outdir = Path(args.outdir)
    if not outdir.is_absolute():
        outdir = ROOT / outdir
    if outdir.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{outdir}")

    train = EO.read_train_ids()
    gold = EO.load_gold(train)
    preds = EO.merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    alias = EO.expand_aliases()

    def canon(x):
        return EO.canonicalize(x, alias)

    f0 = set(json.loads(Path(P.PHASE1_E1_FOLD0).read_text(encoding="utf-8")))
    fold_of = {sid: (0 if sid in f0 else 1) for sid in train}
    ids = {f: [s for s in train if fold_of[s] == f] for f in (0, 1)}

    infl = load_inflammation(train)
    gram_by = load_gram()
    entries = build_entries(train, preds, gold, canon, gram_by, infl)
    counts = {f: build_counts(entries, ids[f]) for f in (0, 1)}

    combined, grades, selection = {}, [], []
    for held in (0, 1):
        dev = 1 - held
        cfg, dev_metrics, base_four = select_cfg(entries, ids[dev], counts[dev], gold, canon, preds)
        pred, g = apply_cfg(entries, ids[held], counts[dev], cfg, False, canon, preds)
        combined.update(pred)
        grades.extend(g)
        selection.append({
            "held_out_fold": held, "selected_on_fold": dev,
            "species_experience_source": f"fold{dev} only, leave-one-case-out when scoring fold{dev}",
            "dev_fold_4class_floor_from_E1": base_four,
            "config": {"drop_by_stratum": cfg["drop"], "add_by_stratum": cfg["add"],
                       "protect_strongest_reported_P2": cfg["protect_top"]},
            "dev_metrics": dev_metrics,
        })

    before = pack(EO.evaluate_preds(preds, gold, train))
    after = pack(EO.evaluate_preds(combined, gold, train))
    # 金标准只在分级结束后用于审计统计，不进入分级决策
    gold_of = {(sid, r["canon"]): r["gold"] for sid in train for r in entries[sid]["rows"]}
    for g in grades:
        g["gold_audit"] = gold_of.get((g["study_id"], canon(g["species"])), "bg")
    act = Counter((g["action"], g["gold_audit"]) for g in grades if g["action"] in ("drop", "add"))
    by_stratum = Counter((g["stratum"], g["action"]) for g in grades if g["action"] in ("drop", "add"))

    outdir.mkdir(parents=True)
    safe_write(outdir / "preds_oof.json", json.dumps(combined, ensure_ascii=False))
    safe_write(outdir / "item_grades.json", json.dumps(grades, ensure_ascii=False, indent=2))
    safe_write(outdir / "selection.json", json.dumps(selection, ensure_ascii=False, indent=2))
    summary = {
        "before_E1_train_oof": before,
        "after_graded_train_oof": after,
        "selection": selection,
        "grade_counts": dict(Counter(g["grade"] for g in grades)),
        "action_by_gold": {f"{a}|{b}": c for (a, b), c in sorted(act.items())},
        "action_by_stratum": {f"{a}|{b}": c for (a, b), c in sorted(by_stratum.items())},
        "api_calls": 0,
        "test_split_read": False,
        "evidence_used": ["SMRN/NC 比值", "近窗炎症 CRP/PCT/IL-6", "菌类型分层（S6）", "开发折物种经验（S2）"],
        "leakage_fix": "物种经验只来自开发折；开发折打分留一；留出折用开发折整折经验",
    }
    safe_write(outdir / "summary.json", json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps({"before": before["strict"], "after": after["strict"],
                      "grade_counts": summary["grade_counts"],
                      "action_by_gold": summary["action_by_gold"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
