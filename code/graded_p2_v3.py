"""第 6、7、8 条：对 E1 已报出的 P2 做条目级分级。

新想法：同一病例里若 E1 同时报了多个 P2，较弱的那条不一定是致病的次要病原，
可能是同一样本里的背景菌。是否降为背景，不看单一全局阈值，而看
「对侧折里，这个物种被 E1 报成 P2 时，有多大比例真是金标准 P2」，
再叠加它相对本病例最强 P2 的 p_any。物种经验按折外累计，参数只在对侧折上选。
不新增报告，不改 P1。分级为 background 时才从报告里去掉该 P2；
true_P2 与 insufficient 都保留 E1 原报告。
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from collections import defaultdict
from pathlib import Path

import paths_v3 as P
import eval_oof as EO

ROOT = Path(__file__).resolve().parents[1]


def safe_write(path: Path, text: str) -> None:
    if path.exists():
        raise SystemExit(f"拒绝覆盖已有文件：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def canon(name: str, alias) -> str:
    return EO.canonicalize(name, alias)


def species_stats(preds, gold, fold_of, alias):
    stat = {0: defaultdict(lambda: [0, 0]), 1: defaultdict(lambda: [0, 0])}
    for sid, pred in preds.items():
        g2 = {canon(x, alias) for x in gold[sid]["P2"]}
        for ann in pred.get("annotations") or []:
            if ann.get("label") != "P2":
                continue
            name = canon(ann["species"], alias)
            cell = stat[fold_of[sid]][name]
            cell[1] += 1
            if name in g2:
                cell[0] += 1
    return stat


def prior(stat, source_fold: int, name: str, alpha: float = 1.0):
    gold_n, total = stat[source_fold][name]
    return (gold_n + alpha) / (total + 2 * alpha), total


GRID = [
    (thr, rel, min_n, True)
    for thr in (0.25, 0.35, 0.45, 0.55, 0.65)
    for rel in (0.5, 0.7, 0.8, 0.9, 1.01)
    for min_n in (0, 2, 4)
]


def apply(preds, case_ids, stat, fold_of, alias, cfg):
    thr, rel_cut, min_n, only_multi = cfg
    out = {}
    grades = []
    for sid in case_ids:
        pred = copy.deepcopy(preds[sid])
        anns = list(pred.get("annotations") or [])
        p2 = [a for a in anns if a.get("label") == "P2"]
        kept = []
        mx = max((a.get("p_any") or 0) for a in p2) if p2 else 0.0
        source = 1 - fold_of[sid]
        for ann in anns:
            if ann.get("label") != "P2":
                kept.append(ann)
                continue
            name = canon(ann["species"], alias)
            pr, n = prior(stat, source, name)
            rel = (ann.get("p_any") or 0) / (mx + 1e-9)
            eligible = (not only_multi) or len(p2) >= 2
            if eligible and pr < thr and rel < rel_cut and n >= min_n:
                grade = "background"
            elif pr >= 0.5 and rel >= 0.8:
                grade = "true_P2"
            else:
                grade = "insufficient"
            grades.append({
                "study_id": sid,
                "species": ann["species"],
                "canon": name,
                "type": ann.get("type"),
                "fold": fold_of[sid],
                "species_prior_opposite_fold": round(pr, 4),
                "opposite_fold_n": n,
                "relative_p_any": round(rel, 4),
                "grade": grade,
                "n_pred_p2": len(p2),
            })
            if grade != "background":
                kept.append(ann)
        pred["annotations"] = kept
        out[sid] = pred
    return out, grades


def score_tuple(metrics, mode="strict"):
    s = metrics[mode]
    return (
        int(s["exact_report"]["accuracy"].split("/")[0]),
        int(s["case_4class"]["accuracy"].split("/")[0]),
        s["item"]["P2_f1"],
    )


def pack(metrics):
    out = {}
    for mode in ("strict", "alias"):
        s = metrics[mode]
        out[mode] = {
            "case_4class": s["case_4class"]["accuracy"],
            "exact_report": s["exact_report"]["accuracy"],
            "P1_recall": s["item"]["P1_recall"],
            "P1_precision": s["item"]["P1_precision"],
            "P1_f1": round(s["item"]["P1_f1"], 4),
            "P2_recall": s["item"]["P2_recall"],
            "P2_precision": s["item"]["P2_precision"],
            "P2_f1": round(s["item"]["P2_f1"], 4),
        }
    return out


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
    f0 = set(json.loads(Path(P.PHASE1_E1_FOLD0).read_text(encoding="utf-8")))
    f1 = set(json.loads(Path(P.PHASE1_E1_FOLD1).read_text(encoding="utf-8")))
    fold_of = {sid: (0 if sid in f0 else 1) for sid in train}
    ids = {0: sorted(s for s in train if fold_of[s] == 0), 1: sorted(s for s in train if fold_of[s] == 1)}
    stat = species_stats(preds, gold, fold_of, alias)

    chosen = {}
    selection = []
    for held in (0, 1):
        dev = 1 - held
        best = None
        for cfg in GRID:
            pred, _ = apply(preds, ids[dev], stat, fold_of, alias, cfg)
            metrics = EO.evaluate_preds(pred, gold, ids[dev])
            key = score_tuple(metrics)
            if best is None or key > best[0]:
                best = (key, cfg)
        chosen[held] = best[1]
        selection.append({
            "held_out_fold": held,
            "selected_on_fold": dev,
            "config": {
                "prior_below": best[1][0],
                "relative_p_any_below": best[1][1],
                "min_opposite_n": best[1][2],
                "only_multi_p2": best[1][3],
            },
            "dev_exact": best[0][0],
            "dev_4class": best[0][1],
            "dev_p2_f1": round(best[0][2], 4),
        })

    combined = {}
    grades = []
    for held in (0, 1):
        pred, g = apply(preds, ids[held], stat, fold_of, alias, chosen[held])
        combined.update(pred)
        grades.extend(g)

    before = pack(EO.evaluate_preds(preds, gold, train))
    after = pack(EO.evaluate_preds(combined, gold, train))
    grade_counts = defaultdict(int)
    for row in grades:
        grade_counts[row["grade"]] += 1

    outdir.mkdir(parents=True)
    safe_write(outdir / "preds_oof.json", json.dumps(combined, ensure_ascii=False))
    safe_write(outdir / "item_grades.json", json.dumps(grades, ensure_ascii=False, indent=2))
    safe_write(outdir / "selection.json", json.dumps(selection, ensure_ascii=False, indent=2))
    summary = {
        "before_E1_train_oof": before,
        "after_graded_train_oof": after,
        "selection": selection,
        "grade_counts": dict(grade_counts),
        "api_calls": 0,
        "test_split_read": False,
        "idea": "同一病例多个已报 P2 中，用对侧折物种经验和相对 p_any 把较弱条目分成 true_P2 / background / insufficient",
    }
    safe_write(outdir / "summary.json", json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
