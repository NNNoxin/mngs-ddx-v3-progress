"""第 2 条保护 r3 核心（新文件，基于 e1_guard_r3f_v2_core.py）：A 层默认全部恢复。主口径是否关闭补报由规则文件 rescue.enabled_main 决定。A 层条目级保护 + B 层折外地板，供 e1_floor_guard_v3_r3.py 与 cda_infer_v3_guard.py 共用。

A 层（判定不读金标准、不读任何炎症 / CRP / PCT / IL-6 字段）：
  E1 报为 P2、候选里既不是 P2 也不是 P1 的条目，只有同时满足
    A0 不属规则文件的 never_drop（类型 + 点名物种，按规则文件自己的匹配方式）；
    A1 不是结核复合群；
    A2 SMRN < NC；
  才允许删除，否则按 E1 原注释恢复为 P2。
  主口径（医学终审）：关闭补报。候选里 E1 没有报出（既非 E1 P1 也非 E1 P2）的条目一律去掉，只保留删除与保护。
  补报只在附录敏感性里保留，且只在开发折上统计。
B 层：训练集两折折外，任一折 4 类准确率低于同折 E1 即拒绝并回退 E1。B 层用训练集金标准，只用于冻结前筛选配置；
  输入 split 为 test，或任一 study_id 在 cases.parquet 的 split 列为 test 时，B 层直接 raise。
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

import paths_v3 as P
import eval_oof as EO
import medical_rules_r3 as M
from graded_p2_v3_3 import build_rows

ROOT = Path(__file__).resolve().parents[1]
CASES = P.MNGS1200 / "cases.parquet"
MED_R3 = ROOT / "config" / "medical_rules.json"
MED_R3_SHA = "e7115b144e137558f42677ef330d652b42a42733c019879ab9d1ccf4ed131c24"
REGISTERED_FLOOR = {"fold0": (309, 501), "fold1": (303, 499)}


class TestSplitGuardError(RuntimeError):
    pass


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def write_new(path: Path, text: str) -> None:
    path = Path(path)
    if path.exists():
        raise SystemExit(f"拒绝覆盖已有文件：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def split_of_cases() -> dict:
    """只读 cases.parquet 的 studyID 与 split 两列，不读任何标签。"""
    c = pd.read_parquet(CASES, columns=["studyID", "split"])
    return dict(zip(c["studyID"].astype(str), c["split"].astype(str)))


def assert_train_only(ids, split_arg: str = "train", what: str = "B层") -> None:
    if split_arg != "train":
        raise TestSplitGuardError(f"{what}禁止在 split={split_arg} 上运行：B 层使用金标准，只能用于训练集冻结前筛选；评测试集时只跑 A 层")
    sp = split_of_cases()
    bad = [s for s in ids if sp.get(str(s)) != "train"]
    if bad:
        raise TestSplitGuardError(f"{what}禁止：{len(bad)} 个 study_id 不在 cases.parquet split=train 中，例如 {bad[0]}")


def labels_of(pred: dict) -> dict:
    out = {}
    for a in pred.get("annotations") or []:
        s = (a.get("species") or "").strip()
        if s and a.get("label") in ("P1", "P2") and out.get(s) != "P1":
            out[s] = a["label"]
    return out


def regate(pred: dict) -> None:
    labs = {a.get("label") for a in pred.get("annotations") or []}
    pred["gate"] = "P1_positive" if "P1" in labs else ("P2_only" if "P2" in labs else "negative")


def base_from_scores(pred: dict, t_p1: float = 0.06, t_any: float = 0.41) -> dict:
    """由大模型输入的 E1 分数重建该病例的 E1 基线预测（E1 规则：p_p1>=t_p1 为 P1，否则 p_any>=t_any 为 P2）。"""
    ann = []
    for n, s in (pred.get("scores") or {}).items():
        p1, pa = float(s.get("p_p1") or 0), float(s.get("p_any") or 0)
        if p1 >= t_p1:
            lab = "P1"
        elif pa >= t_any:
            lab = "P2"
        else:
            continue
        ann.append({"species": n, "label": lab, "confidence": p1 if lab == "P1" else pa,
                    "rationale": f"B_signal pP1={p1:.3f} pAny={pa:.3f} thrP1={t_p1:.3f}",
                    "p_p1": p1, "p_any": pa, "smrn": s.get("smrn"), "nc": s.get("nc"), "type": s.get("type")})
    labs = {a["label"] for a in ann}
    gate = "P1_positive" if "P1" in labs else ("P2_only" if "P2" in labs else "negative")
    return {"gate": gate, "annotations": ann, "summary": "E1 base reconstructed from scores",
            "scores": pred.get("scores") or {}}


# ---------------- never_drop 匹配（按规则文件） ----------------
def _never_drop_matcher(rules: dict, canon):
    types = set(rules.get("never_drop_types") or [])
    entries = list(rules.get("never_drop_species_cn") or [])
    aliases = rules.get("never_drop_species_aliases") or {}
    flags = rules.get("never_drop_match_flags") or {}
    ntm = rules.get("never_drop_ntm_rule") or {}
    ntm_limited = set(ntm.get("species_limited_cn") or []) if ntm.get("policy") == "species_limited" else set()

    def hit(name: str):
        for e in entries:
            exact_only = bool((flags.get(e) or {}).get("exact_only")) or e in ntm_limited
            names = [e] + list(aliases.get(e) or []) + list((flags.get(e) or {}).get("aliases") or [])
            if exact_only:
                if any(name == x or canon(name) == canon(x) for x in names):
                    return e
                continue
            for x in names:
                if M.match_entry(name, x, canon):
                    return e
        return None

    def is_nd(name: str, stratum: str):
        if stratum in types:
            return f"type:{stratum}"
        h = hit(name)
        return f"species:{h}" if h else None

    return is_nd


def load_rule_set(path, expect_sha: str | None):
    p = Path(path)
    p = p if p.is_absolute() else ROOT / p
    got = sha(p)
    if expect_sha and got != expect_sha:
        raise SystemExit(f"规则文件 {p} 的 sha256 {got} 与给定 {expect_sha} 不符")
    rules = json.loads(p.read_text(encoding="utf-8"))
    return p, got, rules


def prepare_context(e1_for_rows: dict, ids: list, rule_sets: dict):
    """rule_sets: tag -> (path, expect_sha)。返回上下文；不加载炎症。"""
    al = EO.expand_aliases()
    canon = lambda x: EO.canonicalize(x, al)
    gram = M.load_gram()
    rows = build_rows(e1_for_rows, ids, gram, canon)
    out = {"canon": canon, "rows": rows, "rules": {}}
    for tag, (path, es) in rule_sets.items():
        p, got, rules = load_rule_set(path, es)
        resc = rules.get("rescue") or {}
        if "enabled_main" in resc:
            close = resc["enabled_main"] is False
            src = f"rescue.enabled_main={json.dumps(resc['enabled_main'])}"
        else:
            close = True
            src = "规则文件无 rescue.enabled_main；按医学终审 R4「第 2 条主口径关闭补报」关闭"
        out["rules"][tag] = {"close_rescue_main": close, "close_rescue_source": src,
                             "record_only_species": list((rules.get("rickettsia_genus_rule") or {}).get("record_only_species") or []),
                             "path": str(p.relative_to(ROOT)) if str(p).startswith(str(ROOT)) else str(p),
                             "sha256": got, "version": rules.get("version"), "status": rules.get("status"),
                             "never_drop_types": rules.get("never_drop_types"),
                             "is_nd": _never_drop_matcher(rules, canon)}
    return out


def gold_audit_fn(ids):
    gold = EO.load_gold(ids)
    al = EO.expand_aliases()
    canon = lambda x: EO.canonicalize(x, al)
    g = {s: ({canon(x) for x in gold[s]["P1"]}, {canon(x) for x in gold[s]["P2"]}) for s in ids}

    def f(s, sp):
        c = canon(sp)
        return "P1" if c in g[s][0] else "P2" if c in g[s][1] else "bg"
    return gold, f


def layer_a(e1: dict, cand: dict, ids: list, ctx: dict, rule_tag: str, close_rescue: bool = True,
            gold_of=None, source: str = "", restore_all: bool = True):
    """r3：restore_all=True 为主口径，E1 报出的 P2 被候选删除时一律恢复（大模型/规则一律不能删）。
    restore_all=False 只用于附录对照（r2 的 never_drop / 非结核 / SMRN<NC 放行规则）。"""
    """返回 (修正后预测, 轨迹)。gold_of 只用于事后审计列，可为 None（测试集）。"""
    is_nd = ctx["rules"][rule_tag]["is_nd"]
    out, trail = {}, []
    for sid in ids:
        pe = e1[sid]
        pc = json.loads(json.dumps(cand[sid], ensure_ascii=False))
        le, lc = labels_of(pe), labels_of(pc)
        by = {r["name"]: r for r in ctx["rows"][sid]}
        e1_p2_ann = {(a.get("species") or "").strip(): a for a in pe.get("annotations") or [] if a.get("label") == "P2"}
        # 关闭补报：去掉 E1 没有报出的条目
        if close_rescue:
            kept = []
            rescue_branch_entered = True  # 只有 close_rescue=True 才会进入去除补报的分支
            for a in pc.get("annotations") or []:
                s = (a.get("species") or "").strip()
                if s and s not in le and a.get("label") in ("P1", "P2"):
                    trail.append({"study_id": sid, "species": s, "stratum": by.get(s, {}).get("stratum", "unknown"),
                                  "smrn": by.get(s, {}).get("smrn"), "nc": by.get(s, {}).get("nc"),
                                  "e1_label": "无", "cand_label": a.get("label"), "layer": "rescue_closed",
                                  "decision": "主口径关闭补报：去掉", "failed_conditions": [],
                                  "gold_audit": gold_of(sid, s) if gold_of else "", "source": source, "rule_set": rule_tag})
                    continue
                kept.append(a)
            pc["annotations"] = kept
            lc = labels_of(pc)
        for sp, lab in le.items():
            if lab == "P1" and lc.get(sp) != "P1":
                trail.append({"study_id": sid, "species": sp, "stratum": by.get(sp, {}).get("stratum", "unknown"),
                              "smrn": by.get(sp, {}).get("smrn"), "nc": by.get(sp, {}).get("nc"),
                              "e1_label": "P1", "cand_label": lc.get(sp, "无"), "layer": "A_log_only",
                              "decision": "仅记录（E1 P1 被删/降级，不在第 2 条原文范围）", "failed_conditions": [],
                              "gold_audit": gold_of(sid, sp) if gold_of else "", "source": source, "rule_set": rule_tag})
            if lab != "P2" or sp in lc:
                continue
            row = by.get(sp)
            ea = e1_p2_ann[sp]
            smrn = float(row["smrn"]) if row else float(ea.get("smrn") or 0)
            nc = float(row["nc"]) if row else float(ea.get("nc") or 0)
            stratum = row["stratum"] if row else "unknown"
            nd = is_nd(sp, stratum) if row else None
            a0 = nd is None and row is not None
            a1 = stratum != "mtbc"
            a2 = smrn < nc
            ok = row is not None and a0 and a1 and a2
            appendix_would_allow = ok
            if restore_all:
                ok = False  # r3 主口径：全部恢复
            failed = [n for n, v in ((f"A0:never_drop({nd})" if nd else "A0:never_drop", a0),
                                     ("A1:结核复合群", a1), ("A2:SMRN>=NC", a2)) if not v]
            if row is None:
                failed.insert(0, "无候选行(缺 SMRN/NC)")
            if not ok:
                pc.setdefault("annotations", []).append(json.loads(json.dumps(ea, ensure_ascii=False)))
            trail.append({"study_id": sid, "species": sp, "stratum": stratum, "smrn": smrn, "nc": nc,
                          "e1_label": "P2", "cand_label": "无", "layer": "A",
                          "decision": "允许删除" if ok else "恢复为 E1 P2", "failed_conditions": failed,
                          "appendix_r2_rule_would_allow": appendix_would_allow,
                          "main_policy": "全部恢复" if restore_all else "附录对照：r2 放行规则",
                          "gold_audit": gold_of(sid, sp) if gold_of else "", "source": source, "rule_set": rule_tag})
        if close_rescue:
            # 断言：主口径关闭补报时，输出里不得残留任何 E1 未报出的条目
            left = [x for x in labels_of(pc) if x not in le]
            if left:
                raise AssertionError(f"主口径关闭补报失效：{sid} 残留补报 {left}")
        regate(pc)
        out[sid] = pc
    return out, trail


def four_acc(preds, gold, ids) -> int:
    m = EO.evaluate_preds({s: preds[s] for s in ids}, gold, ids, modes=("strict",))
    return int(m["strict"]["case_4class"]["accuracy"].split("/")[0])


def brief(preds, gold, ids) -> dict:
    s = EO.evaluate_preds({k: preds[k] for k in ids}, gold, ids)["strict"]
    return {"n": len(ids), "e1_or_cand_4class_correct": s["case_4class"]["accuracy"],
            "exact_report": s["exact_report"]["accuracy"],
            "P1_f1": round(s["item"]["P1_f1"], 4) if s["item"]["P1_f1"] is not None else None,
            "P2_f1": round(s["item"]["P2_f1"], 4) if s["item"]["P2_f1"] is not None else None,
            "P1_recall": s["item"]["P1_recall"], "P2_recall": s["item"]["P2_recall"],
            "P2_precision": s["item"]["P2_precision"]}


def layer_b(e1, cand, gold, folds, split_arg="train"):
    ids_all = [s for v in folds.values() for s in v]
    assert_train_only(ids_all, split_arg, "B层")
    per, ok = {}, True
    for f, ids in folds.items():
        fl, c = four_acc(e1, gold, ids), four_acc(cand, gold, ids)
        met = c >= fl
        ok &= met
        per[f] = {"n": len(ids), "E1_floor": f"{fl}/{len(ids)}", "candidate": f"{c}/{len(ids)}", "delta": c - fl, "floor_met": met}
    return ok, per


def a_counts(trail):
    a = [t for t in trail if t["layer"] == "A"]
    al = [t for t in a if t["decision"] == "允许删除"]
    rs = [t for t in a if t["decision"] != "允许删除"]
    resc = [t for t in trail if t["layer"] == "rescue_closed"]
    return {"e1_p2_deleted_by_candidate": len(a), "allowed": len(al),
            "allowed_gold_P2": sum(t["gold_audit"] == "P2" for t in al),
            "allowed_by_gold_audit": dict(Counter(t["gold_audit"] for t in al)),
            "restored": len(rs), "restored_gold_P2": sum(t["gold_audit"] == "P2" for t in rs),
            "restored_by_gold_audit": dict(Counter(t["gold_audit"] for t in rs)),
            "restore_reasons": dict(Counter(r for t in rs for r in t["failed_conditions"])),
            "rescue_closed_removed": len(resc),
            "rescue_closed_removed_by_gold_audit": dict(Counter(t["gold_audit"] for t in resc)),
            "e1_p1_changed_log_only": sum(t["layer"] == "A_log_only" for t in trail)}


def dist(trail, decision):
    rows = [t for t in trail if t["layer"] == "A" and t["decision"] == decision]
    by_species = defaultdict(Counter)
    by_stratum = defaultdict(Counter)
    for t in rows:
        by_species[t["species"]][t["gold_audit"]] += 1
        by_stratum[t["stratum"]][t["gold_audit"]] += 1
    fmt = lambda d: {k: dict(v) for k, v in sorted(d.items(), key=lambda kv: -sum(kv[1].values()))}
    n = len(rows)
    g = sum(t["gold_audit"] == "P2" for t in rows)
    return {"n": n, "gold_P2": g, "gold_P2_share": round(g / n, 4) if n else None,
            "by_species": fmt(by_species), "by_stratum": fmt(by_stratum)}


TSV_COLS = ["study_id", "species", "stratum", "smrn", "nc", "gold_audit", "source", "rule_set",
            "appendix_r2_rule_would_allow", "main_policy",
            "e1_label", "cand_label", "layer", "decision", "failed_conditions"]


def tsv(rows) -> str:
    return "\t".join(TSV_COLS) + "\n" + "".join(
        "\t".join(json.dumps(t.get(c), ensure_ascii=False) if isinstance(t.get(c), list) else str(t.get(c, "")) for c in TSV_COLS) + "\n"
        for t in rows)


FLOOR_MIN = {"fold0": 309, "fold1": 303}


def fold_floor_marks(per_fold: dict) -> dict:
    """逐折对照下限（fold0 文件 501 例，下限 309；fold1 文件 499 例，下限 303）。低于下限标红。"""
    out = {}
    for f, v in per_fold.items():
        c = int(v["candidate"].split("/")[0])
        red = c < FLOOR_MIN[f]
        out[f] = {"candidate": v["candidate"], "floor_min": FLOOR_MIN[f], "below_floor": red,
                  "mark": "标红：低于下限" if red else "达标"}
    return out


def rescue_zero_check(e1: dict, main_preds: dict, ids: list, cand_raw: dict) -> dict:
    """主口径补报数 = 主口径输出中 E1 未报出的条目数；原始候选中的补报数一并列出。"""
    kept = raw = 0
    for s in ids:
        le = labels_of(e1[s])
        kept += sum(1 for x in labels_of(main_preds[s]) if x not in le)
        raw += sum(1 for x in labels_of(cand_raw[s]) if x not in le)
    return {"raw_candidate_added_items": raw, "main_output_added_items": kept, "main_rescue_is_zero": kept == 0}
