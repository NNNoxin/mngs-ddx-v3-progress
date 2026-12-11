"""训练集折外评测底座：三种口径 × 严格/别名；绝不评测测试集。

口径：
1) 病例级 4 类准确率：报告模式 P1_only / P2_only / P1+P2 / negative 是否一致
   （multi_P1 归入 P1_only 侧的「有P1无P2」类，与 score_v2 四模式 N/P1/P2/P1+P2 对齐时：
    negative→negative, P1_only/multi_P1→P1_only, P2_only→P2_only, P1+P2→P1+P2）
2) 整份菌名一致 exact：P1 集合与 P2 集合都完全一致
3) 条目级 P1/P2 召回、精确率、F1
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import random
import sys
from pathlib import Path

import paths_v3 as P

# 复用 v2 ontology（只读 import，不改 v2 文件）
sys.path.insert(0, str(P.V2_CODE))
from ontology import canonicalize, expand_aliases  # noqa: E402


FOUR_LABELS = ("P1_only", "P2_only", "P1+P2", "negative")


def read_train_ids() -> list[str]:
    ids = []
    with open(P.TRAIN_SPLIT, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("study"):
                continue
            ids.append(line)
    return ids


def load_gold(ids: list[str] | None = None) -> dict:
    allow = set(ids) if ids is not None else None
    g = collections.defaultdict(lambda: {"P1": set(), "P2": set()})
    with open(P.LABELS, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            sid = r["studyID"]
            if allow is not None and sid not in allow:
                continue
            if r["tag"] in ("P1", "P2"):
                g[sid][r["tag"]].add(r["Pathogen"].strip())
    # 确保 ids 中阴性病例也有键
    if ids is not None:
        for sid in ids:
            _ = g[sid]
    return g


def pred_sets(pred: dict) -> tuple[set, set]:
    p1, p2 = set(), set()
    for a in pred.get("annotations") or []:
        lab = a.get("label")
        sp = (a.get("species") or "").strip()
        if not sp:
            continue
        if lab == "P1":
            p1.add(sp)
        elif lab == "P2":
            p2.add(sp)
    return p1, p2


def map_set(s, alias, mode: str) -> set:
    if mode == "strict":
        return set(s)
    return {canonicalize(x, alias) for x in s}


def four_class(p1: set, p2: set) -> str:
    """病例级 4 类（与交接文档表一致；multi_P1 计入 P1_only）。"""
    if p1 and p2:
        return "P1+P2"
    if p1:
        return "P1_only"
    if p2:
        return "P2_only"
    return "negative"


def pattern_of_detail(p1: set, p2: set) -> str:
    """含 multi_P1 的细分模式（与 notes_v2.pattern_of 一致）。"""
    if p1 and p2:
        return "P1+P2"
    if p1:
        return "P1_only" if len(p1) == 1 else "multi_P1"
    if p2:
        return "P2_only"
    return "negative"


def stratified_folds(ids, patterns, n_folds=2, seed=42):
    """与 notes_v2.stratified_folds 相同实现，保证可复现。"""
    by = collections.defaultdict(list)
    for i in ids:
        by[patterns[i]].append(i)
    folds = [[] for _ in range(n_folds)]
    rng = random.Random(seed)
    for pat, L in by.items():
        L = list(L)
        rng.shuffle(L)
        for k, sid in enumerate(L):
            folds[k % n_folds].append(sid)
    return folds


def f1(tp, fp, fn) -> float | None:
    if tp == 0 and fp == 0 and fn == 0:
        return None
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    if prec + rec == 0:
        return 0.0
    return 2 * prec * rec / (prec + rec)


def evaluate_preds(preds: dict, gold: dict, ids: list[str], modes=("strict", "alias")) -> dict:
    alias = expand_aliases()
    out = {}
    for mode in modes:
        n = 0
        four_ok = 0
        exact_ok = 0
        conf = {g: {p: 0 for p in FOUR_LABELS} for g in FOUR_LABELS}
        recall_by = collections.Counter()  # gold_label -> hit
        gold_by = collections.Counter()
        tp1 = fp1 = fn1 = 0
        tp2 = fp2 = fn2 = 0
        to_p2 = to_p1 = 0
        ref1 = ref2 = rep1 = rep2 = 0
        per_case = []
        for sid in ids:
            if sid not in preds:
                continue
            n += 1
            g1 = map_set(gold[sid]["P1"], alias, mode)
            g2 = map_set(gold[sid]["P2"], alias, mode)
            p1, p2 = pred_sets(preds[sid])
            p1 = map_set(p1, alias, mode)
            p2 = map_set(p2, alias, mode)
            p2 = p2 - p1

            g4 = four_class(g1, g2)
            p4 = four_class(p1, p2)
            conf[g4][p4] += 1
            hit4 = g4 == p4
            four_ok += int(hit4)
            gold_by[g4] += 1
            if hit4:
                recall_by[g4] += 1

            exact = g1 == p1 and g2 == p2
            exact_ok += int(exact)

            _tp1 = g1 & p1
            _fn1 = g1 - p1 - p2
            _to_p2 = g1 & p2
            _tp2 = g2 & p2
            _fn2 = g2 - p2 - p1
            _to_p1 = g2 & p1
            _fp1 = p1 - g1 - g2
            _fp2 = p2 - g1 - g2

            tp1 += len(_tp1)
            fn1 += len(_fn1)
            to_p2 += len(_to_p2)
            tp2 += len(_tp2)
            fn2 += len(_fn2)
            to_p1 += len(_to_p1)
            fp1 += len(_fp1)
            fp2 += len(_fp2)
            ref1 += len(g1)
            ref2 += len(g2)
            rep1 += len(p1)
            rep2 += len(p2)

            per_case.append(
                {
                    "id": sid,
                    "gold_4": g4,
                    "pred_4": p4,
                    "four_ok": hit4,
                    "exact": exact,
                    "gold_detail": pattern_of_detail(g1, g2),
                    "pred_detail": pattern_of_detail(p1, p2),
                }
            )

        p1_prec = tp1 / rep1 if rep1 else None
        p1_rec = tp1 / ref1 if ref1 else None
        p2_prec = tp2 / rep2 if rep2 else None
        p2_rec = tp2 / ref2 if ref2 else None
        out[mode] = {
            "n_cases": n,
            "case_4class": {
                "accuracy": f"{four_ok}/{n}",
                "accuracy_num": four_ok / n if n else None,
                "confusion": conf,
                "per_class_recall": {
                    lab: f"{recall_by[lab]}/{gold_by[lab]}" for lab in FOUR_LABELS
                },
                "per_class_recall_num": {
                    lab: (recall_by[lab] / gold_by[lab] if gold_by[lab] else None)
                    for lab in FOUR_LABELS
                },
                "macro_f1_4class": _macro_f1_4(conf),
            },
            "exact_report": {
                "accuracy": f"{exact_ok}/{n}",
                "accuracy_num": exact_ok / n if n else None,
            },
            "item": {
                "P1_recall": f"{tp1}/{ref1}",
                "P1_recall_num": p1_rec,
                "P1_precision": f"{tp1}/{rep1}",
                "P1_precision_num": p1_prec,
                "P1_f1": f1(tp1, fp1, fn1),
                "P1_to_P2": f"{to_p2}/{ref1}",
                "P2_recall": f"{tp2}/{ref2}",
                "P2_recall_num": p2_rec,
                "P2_precision": f"{tp2}/{rep2}",
                "P2_precision_num": p2_prec,
                "P2_f1": f1(tp2, fp2, fn2),
                "P2_to_P1": f"{to_p1}/{ref2}",
            },
            # per_case 很大，默认不写入主摘要；需要时另存
        }
        out[mode]["_per_case_n"] = len(per_case)
    return out


def _macro_f1_4(conf: dict) -> float | None:
    f1s = []
    for lab in FOUR_LABELS:
        tp = conf[lab][lab]
        fp = sum(conf[g][lab] for g in FOUR_LABELS if g != lab)
        fn = sum(conf[lab][p] for p in FOUR_LABELS if p != lab)
        v = f1(tp, fp, fn)
        if v is not None:
            f1s.append(v)
    return sum(f1s) / len(f1s) if f1s else None


def merge_fold_preds(fold_paths: list[Path]) -> dict:
    merged = {}
    for p in fold_paths:
        d = json.loads(p.read_text(encoding="utf-8"))
        overlap = set(merged) & set(d)
        if overlap:
            raise ValueError(f"fold preds overlap on {len(overlap)} ids, e.g. {next(iter(overlap))}")
        merged.update(d)
    return merged


def verify_v2_folds(train_ids: list[str]) -> dict:
    """核对 phase1 e1_preds_fold{{0,1}} 是否为折外预测且覆盖训练集。"""
    gold = load_gold(train_ids)
    # 用细分模式分层（与 phase1 一致）
    patterns = {sid: pattern_of_detail(gold[sid]["P1"], gold[sid]["P2"]) for sid in train_ids}
    folds = stratified_folds(train_ids, patterns, n_folds=2, seed=42)
    f0 = json.loads(P.PHASE1_E1_FOLD0.read_text(encoding="utf-8"))
    f1 = json.loads(P.PHASE1_E1_FOLD1.read_text(encoding="utf-8"))
    set0, set1 = set(folds[0]), set(folds[1])
    return {
        "train_n": len(train_ids),
        "rebuild_fold0_n": len(set0),
        "rebuild_fold1_n": len(set1),
        "file_fold0_n": len(f0),
        "file_fold1_n": len(f1),
        "fold0_ids_match_file": set0 == set(f0),
        "fold1_ids_match_file": set1 == set(f1),
        "union_covers_train": (set(f0) | set(f1)) == set(train_ids),
        "intersection_empty": len(set(f0) & set(f1)) == 0,
        "is_oof_reusable": (
            set0 == set(f0)
            and set1 == set(f1)
            and (set(f0) | set(f1)) == set(train_ids)
            and len(set(f0) & set(f1)) == 0
        ),
        "pattern_counts": dict(collections.Counter(patterns.values())),
    }


def evaluate_e1_oof_baseline(n_folds: int = 2, seed: int = 42) -> dict:
    train_ids = read_train_ids()
    gold = load_gold(train_ids)
    verify = verify_v2_folds(train_ids)
    if n_folds == 2 and verify["is_oof_reusable"]:
        preds = merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
        source = {
            "kind": "reuse_v2_phase1_e1_preds",
            "files": [str(P.PHASE1_E1_FOLD0), str(P.PHASE1_E1_FOLD1)],
            "verify": verify,
        }
    else:
        raise RuntimeError(
            f"n_folds={n_folds} 需要重训 E1；本批默认只复用 2 折。verify={verify}"
        )
    metrics = evaluate_preds(preds, gold, train_ids)
    return {
        "split": "train_oof",
        "n_folds": n_folds,
        "seed": seed,
        "n_train": len(train_ids),
        "source": source,
        "metrics": metrics,
        "note": "未读取、未评测 split_test.tsv",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=P.EVAL_DIR / "e1_baseline_2fold.json")
    ap.add_argument("--n-folds", type=int, default=2)
    args = ap.parse_args()
    P.EVAL_DIR.mkdir(parents=True, exist_ok=True)
    blob = evaluate_e1_oof_baseline(n_folds=args.n_folds)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(blob, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"wrote": str(args.out), "strict_4class": blob["metrics"]["strict"]["case_4class"]["accuracy"],
                      "alias_4class": blob["metrics"]["alias"]["case_4class"]["accuracy"],
                      "reusable": blob["source"]["verify"]["is_oof_reusable"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
