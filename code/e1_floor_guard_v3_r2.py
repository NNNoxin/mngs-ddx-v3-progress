"""第 2 条「不许比 E1 更差」保护 r2（e1_floor_guard_v3_r2）。基于 r1 code/e1_floor_guard_v3.py，不覆盖 r1。新文件，不改任何已有代码。

交接文档第 4 节第 2 条原文：「E1 已报出的 P2，只有证据明确是背景菌时大模型才可删。」
本保护分两层，任何相对 E1 的候选系统（规则或大模型）都先过这两层：

A 层（条目级，对应原文）：逐条找出「E1 报为 P2、候选系统里既不是 P2 也不是 P1」的删除。
  只有同时满足下面全部条件，删除才算「证据明确是背景菌」，否则把该条按 E1 原注释恢复：
  A0 不属冻结 med_r3 的 never_drop_types / never_drop_species_cn（结核复合群、NTM、寄生虫、病毒、点名病原）；
  A1 不属结核复合群（med_r3 mtbc_rule.never_drop=true）；
  A2 SMRN < NC（样本读数低于阴性对照，原始值严格小于）；
  r2：去掉 r1 的 A3 炎症条件。医学审核定稿：近窗炎症在本数据无区分力（已报对 P2 支持率 22%、背景 37%），只作描述；
  约一半细菌性肺炎 PCT<0.5，「炎症不支持」不能作为删除细菌条目的证据。炎症状态只写入 trail（inflam_24h、crp、pct、il6），不参与判定。
  A 层判定不读金标准；金标准只在事后写入 gold_audit 列作审计。
  另外记录（不参与 A 层判定）：E1 P1 被删或降级的条目、med_r3b2 的 E1「唯一/最强 P2」与 E4「非马拉色菌真菌」两项（未冻结，仅留痕）。

B 层（系统级）：在训练集两折折外，逐折比较候选与 E1 的病例级 4 类准确率（严格口径），
  任一折低于该折 E1 → 整个配置判「拒绝」，输出回退为 E1 全部预测；两折都不低于 → 「通过」。
  地板由程序从 E1 折外预测现算并与登记值核对（折文件 fold0=501 例 309、fold1=499 例 303、合计 612/1000）。
  B 层用的是训练集金标准，属于冻结前的配置筛选；被拒配置回退 E1 后的指标等于 E1，不能当作提升报告。

不调用大模型（api_calls=0），不读测试集，不覆盖已有文件。
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

import paths_v3 as P
import eval_oof as EO
import medical_rules_r3 as M
from graded_p2_v3_3 import build_rows, is_never_drop

ROOT = Path(__file__).resolve().parents[1]
FROZEN_RULES = ROOT / "config" / "medical_rules.json"
FROZEN_RULES_SHA = "e7115b144e137558f42677ef330d652b42a42733c019879ab9d1ccf4ed131c24"
REGISTERED_FLOOR = {"fold0": (309, 501), "fold1": (303, 499)}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write_new(path: Path, text: str) -> None:
    if path.exists():
        raise SystemExit(f"拒绝覆盖已有文件：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def labels_of(pred: dict) -> dict:
    out = {}
    for a in pred.get("annotations") or []:
        sp = (a.get("species") or "").strip()
        if sp and a.get("label") in ("P1", "P2"):
            # 同名既有 P1 又有 P2 时按 P1（与 eval_oof p2 - p1 一致）
            if out.get(sp) != "P1":
                out[sp] = a["label"]
    return out


def regate(pred: dict) -> None:
    labs = {a.get("label") for a in pred.get("annotations") or []}
    pred["gate"] = "P1_positive" if "P1" in labs else ("P2_only" if "P2" in labs else "negative")


def four_acc(preds, gold, ids) -> int:
    m = EO.evaluate_preds({s: preds[s] for s in ids}, gold, ids, modes=("strict",))
    return int(m["strict"]["case_4class"]["accuracy"].split("/")[0])


def brief(preds, gold, ids) -> dict:
    s = EO.evaluate_preds({k: preds[k] for k in ids}, gold, ids)["strict"]
    return {"case_4class": s["case_4class"]["accuracy"], "exact_report": s["exact_report"]["accuracy"],
            "P1_f1": round(s["item"]["P1_f1"], 4), "P2_recall": s["item"]["P2_recall"],
            "P2_precision": s["item"]["P2_precision"], "P2_f1": round(s["item"]["P2_f1"], 4)}


def layer_a(e1, cand, ids, rows, infl, rules, flags, gold_of):
    """返回 (A 层修正后的预测, 删除轨迹列表)。判定不读金标准。"""
    out, trail = {}, []
    for sid in ids:
        pe, pc = e1[sid], json.loads(json.dumps(cand[sid], ensure_ascii=False))
        le, lc = labels_of(pe), labels_of(pc)
        by = {r["name"]: r for r in rows[sid]}
        e1_p2 = [a for a in pe.get("annotations") or [] if a.get("label") == "P2"]
        top = max((float(a.get("p_any") or 0) for a in e1_p2), default=0.0)
        st = infl[sid]["status"]
        for sp, lab in le.items():
            if lab == "P1" and lc.get(sp) != "P1":
                trail.append({"study_id": sid, "species": sp, "e1_label": "P1", "cand_label": lc.get(sp, "无"),
                              "layer": "A_log_only", "decision": "仅记录（E1 P1 被删/降级，不在第 2 条原文范围）",
                              "gold_audit": gold_of(sid, sp)})
            if lab != "P2" or sp in lc:
                continue
            row = by.get(sp)
            ea = next(a for a in e1_p2 if (a.get("species") or "").strip() == sp)
            smrn = float(row["smrn"]) if row else float(ea.get("smrn") or 0)
            nc = float(row["nc"]) if row else float(ea.get("nc") or 0)
            stratum = row["stratum"] if row else "unknown"
            a0 = not (row is not None and is_never_drop(row, rules, flags))
            a1 = stratum != "mtbc"
            a2 = smrn < nc
            ok = row is not None and a0 and a1 and a2  # r2：炎症不参与判定
            failed = [n for n, v in (("A0:never_drop", a0), ("A1:结核复合群", a1),
                                     ("A2:SMRN>=NC", a2)) if not v]
            if row is None:
                failed.insert(0, "无候选行(缺 SMRN/NC)")
            if not ok:
                pc.setdefault("annotations", []).append(json.loads(json.dumps(ea, ensure_ascii=False)))
            fungi_non_malassezia = stratum == "fungi" and "skin_fungi:" not in flags.get(sp, {}).get("colonizer_or_reagent_cn", "")
            trail.append({"study_id": sid, "species": sp, "e1_label": "P2", "cand_label": "无",
                          "stratum": stratum, "smrn": smrn, "nc": nc, "inflam_24h": st,
                          "crp": infl[sid]["crp"], "pct": infl[sid]["pct"], "il6": infl[sid]["il6"],
                          "layer": "A", "decision": "允许删除（证据明确为背景）" if ok else "恢复为 E1 P2",
                          "failed_conditions": failed,
                          "log_only_r3b2_E1_only_or_strongest": len(e1_p2) < 2 or float(ea.get("p_any") or 0) >= top - 1e-12,
                          "log_only_r3b2_E4_fungi_non_malassezia": fungi_non_malassezia,
                          "gold_audit": gold_of(sid, sp)})
        regate(pc)
        out[sid] = pc
    return out, trail


def layer_b(e1, cand, gold, folds):
    per, ok = {}, True
    for f, ids in folds.items():
        fl, n = four_acc(e1, gold, ids), len(ids)
        c = four_acc(cand, gold, ids)
        met = c >= fl
        ok &= met
        per[f] = {"n": n, "E1_floor": f"{fl}/{n}", "candidate": f"{c}/{n}", "delta": c - fl, "floor_met": met}
    return ok, per


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", action="append", required=True, help="name=path/to/preds_oof.json；可多次")
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    out = Path(a.outdir)
    out = out if out.is_absolute() else ROOT / out
    if out.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out}")
    if sha(FROZEN_RULES) != FROZEN_RULES_SHA:
        raise SystemExit("冻结规则 medical_rules.json 的 sha256 与登记不符")
    rules = M.load_rules(FROZEN_RULES)
    train = EO.read_train_ids()
    gold = EO.load_gold(train)
    e1 = EO.merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    f0 = set(json.loads(Path(P.PHASE1_E1_FOLD0).read_text(encoding="utf-8")))
    folds = {"fold0": [s for s in train if s in f0], "fold1": [s for s in train if s not in f0]}
    for f, ids in folds.items():
        fl = four_acc(e1, gold, ids)
        if (fl, len(ids)) != REGISTERED_FLOOR[f]:
            raise SystemExit(f"{f} E1 地板 {fl}/{len(ids)} 与登记 {REGISTERED_FLOOR[f]} 不符")
    al = EO.expand_aliases()
    canon = lambda x: EO.canonicalize(x, al)
    gram = M.load_gram()
    names = set(gram) | {n for p in e1.values() for n in (p.get("scores") or {})}
    _, flags = M.build_alias_map(rules, names, canon)
    infl = M.load_inflammation(train, rules)
    rows = build_rows(e1, train, gram, canon)
    gsets = {s: ({canon(x) for x in gold[s]["P1"]}, {canon(x) for x in gold[s]["P2"]}) for s in train}

    def gold_of(s, sp):
        c = canon(sp)
        return "P1" if c in gsets[s][0] else "P2" if c in gsets[s][1] else "bg"

    report = {"item": "第 2 条 不许比 E1 更差 r2", "code": "code/e1_floor_guard_v3_r2.py", "inflammation_in_decision": False, "code_sha256": sha(Path(__file__)),
              "frozen_rules": "config/medical_rules.json", "frozen_rules_sha256": FROZEN_RULES_SHA,
              "e1_floor": {f: f"{four_acc(e1, gold, ids)}/{len(ids)}" for f, ids in folds.items()},
              "e1_oof": brief(e1, gold, train), "api_calls": 0, "test_split_read": False, "candidates": {}}
    for spec in a.candidate:
        name, path = spec.split("=", 1)
        if path == "@E1":  # E1 自身：两份折外文件合并
            pp, cand = P.PHASE1_E1_FOLD0, json.loads(json.dumps(e1, ensure_ascii=False))
        else:
            pp = Path(path) if Path(path).is_absolute() else ROOT / path
            cand = json.loads(pp.read_text(encoding="utf-8"))
        if set(cand) != set(train):
            raise SystemExit(f"{name}: 预测病例集合与训练集 1000 例不一致（{len(cand)}）")
        b_ok, b_per = layer_b(e1, cand, gold, folds)
        guarded_a, trail = layer_a(e1, cand, train, rows, infl, rules, flags, gold_of)
        ab_ok, ab_per = layer_b(e1, guarded_a, gold, folds)
        final_name = "candidate+A层修正" if ab_ok else "E1（回退）"
        final = guarded_a if ab_ok else e1
        d = out / name
        write_new(d / "decision_trail.json", json.dumps(trail, ensure_ascii=False, indent=1))
        cols = ["study_id", "species", "e1_label", "cand_label", "stratum", "smrn", "nc", "inflam_24h",
                "layer", "decision", "failed_conditions", "gold_audit"]
        write_new(d / "decision_trail.tsv", "\t".join(cols) + "\n" + "".join(
            "\t".join(str(t.get(c, "")) for c in cols) + "\n" for t in trail))
        write_new(d / "preds_after_layerA.json", json.dumps(guarded_a, ensure_ascii=False))
        write_new(d / "preds_guarded_final.json", json.dumps(final, ensure_ascii=False))
        a_rows = [t for t in trail if t["layer"] == "A"]
        rep = {"source_preds": "E1 phase1 e1_preds_fold0.json+fold1.json" if path == "@E1" else str(pp),
               "source_sha256": (sha(P.PHASE1_E1_FOLD0) + "+" + sha(P.PHASE1_E1_FOLD1)) if path == "@E1" else sha(pp),
               "raw_oof": brief(cand, gold, train),
               "layerB_on_raw": {"decision": "通过" if b_ok else "拒绝", "per_fold": b_per},
               "layerA": {"e1_p2_deleted_by_candidate": len(a_rows),
                          "allowed": sum(t["decision"].startswith("允许") for t in a_rows),
                          "restored": sum(t["decision"].startswith("恢复") for t in a_rows),
                          "allowed_by_gold_audit": dict(Counter(t["gold_audit"] for t in a_rows if t["decision"].startswith("允许"))),
                          "restored_by_gold_audit": dict(Counter(t["gold_audit"] for t in a_rows if t["decision"].startswith("恢复"))),
                          "restore_reasons": dict(Counter(r for t in a_rows if t["decision"].startswith("恢复") for r in t["failed_conditions"])),
                          "e1_p1_changed_log_only": sum(t["layer"] == "A_log_only" for t in trail)},
               "after_layerA_oof": brief(guarded_a, gold, train),
               "layerB_after_layerA": {"decision": "通过" if ab_ok else "拒绝", "per_fold": ab_per},
               "final_output": final_name,
               "final_oof": brief(final, gold, train)}
        report["candidates"][name] = rep
    write_new(out / "guard_report.json", json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({k: (v["layerB_on_raw"]["decision"], v["raw_oof"]["case_4class"], v["layerA"]["e1_p2_deleted_by_candidate"],
                          v["layerA"]["restored"], v["after_layerA_oof"]["case_4class"], v["layerB_after_layerA"]["decision"],
                          v["final_output"]) for k, v in report["candidates"].items()}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
