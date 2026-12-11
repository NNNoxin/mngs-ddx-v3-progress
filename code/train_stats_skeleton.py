"""训练集统计骨架计算模块（优化第 4 条 v2 的基础，第 3 条方向/支持数检查共用）。

原则：
- 骨架数字只从训练集原始数据计算：一声金标准 sample_results_de_20250720.tsv（split_train.tsv 1000 例）、
  候选表 candidates.parquet（按 ontology 报告单位聚合）、E1 训练集 2 折折外错误记录 results/phase1/errors.json。
- 不读 split_test.tsv。
- 笔记自身的 discriminators.threshold / factor_snapshot / 文字里的数字一律不进入骨架，只作为「待核对数字」。
- 每个字段记录：value、口径、样本量 n、来源文件、train_only。

按笔记鉴别对（axis + side_A/side_B）选择统计：
- 轴 C（同单位 P1 vs P2）：side_A=该单位金标 P1 条目，side_B=该单位金标 P2 条目；
  指标 gold_reads（金标 reads）、cand_smrn（候选聚合 SMRN）、cand_nc（候选聚合 NC）、ratio_p1（(SMRN+1)/(NC+1)）。
- 轴 A（某单位 真病原 vs 背景）：side_A=候选中检出该单位且该病例金标含该单位（P1 或 P2）；
  side_B=候选中检出该单位但该病例金标不含该单位。指标同上（cand_*）。
- 轴 E（整例阴性 vs 弱阳）：side_A=金标 negative 病例，side_B=金标 P2_only 病例（「至少弱阳 P2」）；
  另给 side_B_any_positive=金标任一 P1/P2 病例。指标 case_max_cand_smrn（病例内最大单位 SMRN）。
- 轴 R（报告模式 A vs B）：两侧=金标模式为 A / B 的病例。指标同轴 E；另给两侧病例数。
- 轴 B（竞争对）：病例同时检出两单位；统计两单位各自为金标 P1 的病例数、两单位 cand_smrn。
- 轴 L（炎症支持 vs 弱）：无金标准定义的两侧 → 无可计算骨架。
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa: E402

ERRORS_JSON = P.V2_RESULTS / "phase1" / "errors.json"
OUT_DIR = P.RESULTS / "train_skeleton_v2"


def _read_ids(path: Path) -> set[str]:
    return {l.strip() for l in open(path, encoding="utf-8") if l.strip() and not l.startswith("study")}


def _unit_key(chinese, latin) -> str:
    cn = chinese if isinstance(chinese, str) else ""
    lat = latin if isinstance(latin, str) else ""
    if lat in P.MTBC_LAT or cn in P.MTBC_CN_MEMBERS:
        return P.MTBC_CN
    return cn if cn not in ("", "-") else lat


def _q(vals: list[float]) -> dict:
    vals = sorted(float(v) for v in vals)
    if not vals:
        return {"n": 0, "median": None, "q1": None, "q3": None}
    if len(vals) == 1:
        return {"n": 1, "median": vals[0], "q1": vals[0], "q3": vals[0]}
    qs = st.quantiles(vals, n=4, method="inclusive")
    return {"n": len(vals), "median": round(st.median(vals), 4), "q1": round(qs[0], 4), "q3": round(qs[2], 4)}


def pattern_of(g1, g2) -> str:
    if g1 and g2:
        return "P1+P2"
    if g1:
        return "P1_only" if len(g1) == 1 else "multi_P1"
    if g2:
        return "P2_only"
    return "negative"


class TrainData:
    """只加载 split_train.tsv 内的病例。"""

    def __init__(self):
        import pandas as pd

        self.train_ids = _read_ids(P.TRAIN_SPLIT)
        assert len(self.train_ids) == 1000, len(self.train_ids)

        # 金标（一声）：去完全重复行
        gold_rows = []
        seen = set()
        with open(P.LABELS, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r["studyID"] not in self.train_ids:
                    continue
                key = (r["studyID"], r["tag"], r["Pathogen"], r["reads"])
                if key in seen:
                    continue
                seen.add(key)
                gold_rows.append(r)
        self.gold_rows = gold_rows
        self.gold = collections.defaultdict(lambda: {"P1": set(), "P2": set()})
        self.gold_reads = collections.defaultdict(list)  # (unit, tag) -> [reads]
        for r in gold_rows:
            if r["tag"] in ("P1", "P2"):
                self.gold[r["studyID"]][r["tag"]].add(r["Pathogen"].strip())
                try:
                    self.gold_reads[(r["Pathogen"].strip(), r["tag"])].append(float(r["reads"]))
                except (TypeError, ValueError):
                    pass
        self.case_pattern = {s: pattern_of(self.gold[s]["P1"], self.gold[s]["P2"]) for s in self.train_ids}

        # 候选表：按 ontology 报告单位聚合（同 ontology.load_units：同单位 SMRN/NC 求和，MTBC 合并）
        c = pd.read_parquet(P.CANDIDATES)
        c = c[c.study_id.isin(self.train_ids)].copy()
        c["unit"] = [_unit_key(a, b) for a, b in zip(c.Chinese, c.Species)]
        agg = c.groupby(["study_id", "unit"]).agg(smrn=("SMRN", "sum"), nc=("NC_SMRN", "sum")).reset_index()
        self.cand = {(s, u): (float(a), float(b)) for s, u, a, b in zip(agg.study_id, agg.unit, agg.smrn, agg.nc)}
        self.units_by_case = collections.defaultdict(set)
        self.cases_by_unit = collections.defaultdict(set)
        for s, u in zip(agg.study_id, agg.unit):
            self.units_by_case[s].add(u)
            self.cases_by_unit[u].add(s)

        # E1 训练集折外错误记录
        self.errors = json.loads(ERRORS_JSON.read_text(encoding="utf-8"))
        bad = {e["sid"] for e in self.errors} - self.train_ids
        assert not bad, f"errors.json 含非训练集病例 {len(bad)}"
        self.err_by_axis_pair = collections.defaultdict(list)
        for e in self.errors:
            self.err_by_axis_pair[(e.get("axis"), e.get("pair"))].append(e)

    # ---------- helpers ----------
    def is_gold(self, sid, unit) -> bool:
        g = self.gold[sid]
        return unit in g["P1"] or unit in g["P2"]

    def cand_metrics(self, pairs: list[tuple[str, str]]) -> dict:
        smrn, nc, ratio = [], [], []
        for s, u in pairs:
            v = self.cand.get((s, u))
            if v is None:
                continue
            smrn.append(v[0])
            nc.append(v[1])
            ratio.append((v[0] + 1) / (v[1] + 1))
        return {
            "cand_smrn": dict(_q(smrn), 口径="候选表按报告单位聚合的 SMRN（MTBC 合并成员）", 来源文件=str(P.CANDIDATES), train_only=True),
            "cand_nc": dict(_q(nc), 口径="候选表按报告单位聚合的 NC_SMRN（阴性对照序列数）", 来源文件=str(P.CANDIDATES), train_only=True),
            "ratio_p1": dict(_q(ratio), 口径="(SMRN+1)/(NC+1)，与 notes_v2 轴A 阈值口径一致", 来源文件=str(P.CANDIDATES), train_only=True),
        }

    def case_max_smrn(self, sids) -> dict:
        vals = []
        for s in sids:
            us = self.units_by_case.get(s) or set()
            vals.append(max((self.cand[(s, u)][0] for u in us), default=0.0))
        return dict(_q(vals), 口径="病例内所有候选报告单位 SMRN 的最大值（无候选记 0）", 来源文件=str(P.CANDIDATES), train_only=True)


def _side(label, meaning, metrics: dict, n_cases=None) -> dict:
    d = {"label": label, "meaning": meaning, "metrics": metrics}
    if n_cases is not None:
        d["n_cases"] = n_cases
    return d


def _direction(a: dict | None, b: dict | None) -> str:
    if not a or not b or a.get("median") is None or b.get("median") is None or a.get("n", 0) == 0 or b.get("n", 0) == 0:
        return "undetermined"
    if a["median"] > b["median"]:
        return "A_gt_B"
    if a["median"] < b["median"]:
        return "A_lt_B"
    return "equal"


def build_note_skeleton(note: dict, td: TrainData) -> dict:
    axis = note.get("axis")
    pair = note.get("differential_pair") or ""
    sa = note.get("side_A") or {}
    sb = note.get("side_B") or {}
    sk = {
        "note_id": note.get("note_id"),
        "axis": axis,
        "differential_pair": pair,
        "side_A_desc": sa,
        "side_B_desc": sb,
        "source": "computed_from_train_raw_data",
        "train_only": True,
        "computable": False,
        "reason_if_not_computable": None,
        "sides": {},
        "directions": {},
        "error_records": {},
    }

    if axis == "C":
        unit = sa.get("unit")
        sides = {}
        for tag, lab in (("P1", "side_A"), ("P2", "side_B")):
            sids_tag = [s for s in td.train_ids if unit in td.gold[s][tag]]
            m = td.cand_metrics([(s, unit) for s in sids_tag])
            gr = td.gold_reads.get((unit, tag), [])
            m["gold_reads"] = dict(_q(gr), 口径="一声金标 reads（该单位、该 tag 的金标条目；完全重复行已去重）",
                                   来源文件=str(P.LABELS), train_only=True)
            m["gold_reads"]["n_gold_entries"] = len(gr)
            m["n_gold_cases"] = len(sids_tag)
            sides[lab] = _side(f"{unit}#{tag}", "主因" if tag == "P1" else "伴随", m)
        sk["sides"] = sides
        sk["pair_type"] = "same_unit_P1_vs_P2"
        sk["computable"] = any(sides[x]["metrics"]["gold_reads"]["n"] > 0 for x in sides)
    elif axis == "A":
        unit = sa.get("unit")
        detected = sorted(td.cases_by_unit.get(unit) or [])
        real = [s for s in detected if td.is_gold(s, unit)]
        bg = [s for s in detected if not td.is_gold(s, unit)]
        sk["sides"] = {
            "side_A": _side(f"{unit}=real", "候选检出该单位且一声金标含该单位（P1 或 P2）",
                            td.cand_metrics([(s, unit) for s in real]), n_cases=len(real)),
            "side_B": _side(f"{unit}=background", "候选检出该单位但一声金标不含该单位",
                            td.cand_metrics([(s, unit) for s in bg]), n_cases=len(bg)),
        }
        sk["pair_type"] = "unit_real_vs_background"
        sk["computable"] = bool(detected)
    elif axis == "E":
        neg = [s for s in td.train_ids if td.case_pattern[s] == "negative"]
        p2o = [s for s in td.train_ids if td.case_pattern[s] == "P2_only"]
        pos = [s for s in td.train_ids if td.case_pattern[s] != "negative"]
        sk["sides"] = {
            "side_A": _side("CASE_NEGATIVE", "一声金标 negative（P1、P2 皆空）", {"case_max_cand_smrn": td.case_max_smrn(neg)}, n_cases=len(neg)),
            "side_B": _side("CASE_WEAKPOS", "一声金标 P2_only（只有 P2，对应「至少弱阳P2」）", {"case_max_cand_smrn": td.case_max_smrn(p2o)}, n_cases=len(p2o)),
            "side_B_any_positive": _side("CASE_ANY_POSITIVE", "一声金标含任一 P1/P2", {"case_max_cand_smrn": td.case_max_smrn(pos)}, n_cases=len(pos)),
        }
        sk["pair_type"] = "case_negative_vs_weakpos"
        sk["computable"] = bool(neg and p2o)
    elif axis == "R":
        la, lb = sa.get("label"), sb.get("label")
        A = [s for s in td.train_ids if td.case_pattern[s] == la]
        B = [s for s in td.train_ids if td.case_pattern[s] == lb]
        sk["sides"] = {
            "side_A": _side(f"PATTERN:{la}", "一声金标报告模式", {"case_max_cand_smrn": td.case_max_smrn(A)}, n_cases=len(A)),
            "side_B": _side(f"PATTERN:{lb}", "一声金标报告模式", {"case_max_cand_smrn": td.case_max_smrn(B)}, n_cases=len(B)),
        }
        sk["pair_type"] = "gold_pattern_vs_gold_pattern"
        sk["computable"] = bool(A and B)
    elif axis == "B":
        ua, ub = sa.get("unit"), sb.get("unit")
        both = sorted((td.cases_by_unit.get(ua) or set()) & (td.cases_by_unit.get(ub) or set()))
        cnt = {
            "n_cases_both_detected": len(both),
            "A_gold_P1": sum(1 for s in both if ua in td.gold[s]["P1"]),
            "B_gold_P1": sum(1 for s in both if ub in td.gold[s]["P1"]),
            "A_gold_any": sum(1 for s in both if td.is_gold(s, ua)),
            "B_gold_any": sum(1 for s in both if td.is_gold(s, ub)),
        }
        sk["sides"] = {
            "side_A": _side(ua, "竞争候选A", td.cand_metrics([(s, ua) for s in both])),
            "side_B": _side(ub, "竞争候选B", td.cand_metrics([(s, ub) for s in both])),
        }
        sk["culprit_counts"] = dict(cnt, 口径="训练集中同时检出两单位的病例里，各单位为金标 P1 / 任一金标的病例数",
                                    来源文件=f"{P.CANDIDATES}; {P.LABELS}", train_only=True)
        sk["pair_type"] = "culprit_vs_competitor"
        sk["computable"] = bool(both)
    else:  # L 等
        sk["pair_type"] = "undefined_sides"
        sk["computable"] = False
        sk["reason_if_not_computable"] = "无可计算骨架：鉴别对两侧（炎症支持 vs 炎症弱）没有一声金标准定义，无法从训练集标注划分两侧"

    if not sk["computable"] and sk["reason_if_not_computable"] is None:
        sk["reason_if_not_computable"] = "无可计算骨架：训练集中找不到该鉴别对两侧的样本"

    # 方向（按指标）
    if sk["computable"]:
        A = sk["sides"]["side_A"]["metrics"]
        B = sk["sides"]["side_B"]["metrics"]
        for metric in sorted(set(A) & set(B)):
            if isinstance(A[metric], dict) and isinstance(B[metric], dict):
                sk["directions"][metric] = _direction(A[metric], B[metric])

    # 错误记录支持数（来自 errors.json，训练集 E1 折外）
    L = td.err_by_axis_pair.get((axis, pair), [])
    er = {
        "n_error_records": len(L),
        "n_error_cases": len({e["sid"] for e in L}),
        "by_fold": dict(collections.Counter(str(e.get("fold")) for e in L)),
        "口径": "results/phase1/errors.json 中 axis 与 pair 同时等于该笔记的记录数（E1 训练集 2 折折外错误）",
        "来源文件": str(ERRORS_JSON),
        "train_only": True,
    }
    if axis == "A":
        er["n_miss_real"] = sum(1 for e in L if e.get("gold") == "real")
        er["n_false_alarm"] = sum(1 for e in L if e.get("gold") == "background")
    if axis == "C":
        er["n_gold_P1_pred_P2"] = sum(1 for e in L if e.get("gold") == "P1")
        er["n_gold_P2_pred_P1"] = sum(1 for e in L if e.get("gold") == "P2")
        er["err_subset_cand_smrn_gold_P1"] = dict(_q([e["smrn"] for e in L if e.get("gold") == "P1" and e.get("smrn") is not None]),
                                                  口径="仅 E1 错级子集（非训练集全体）；笔记 discriminators 阈值即由此而来")
        er["err_subset_cand_smrn_gold_P2"] = dict(_q([e["smrn"] for e in L if e.get("gold") == "P2" and e.get("smrn") is not None]),
                                                  口径="仅 E1 错级子集（非训练集全体）；笔记 discriminators 阈值即由此而来")
    if axis == "L":
        er["note"] = "errors.json 中没有 axis=L 的记录"
    sk["error_records"] = er
    return sk


def flat_fields(sk: dict) -> dict:
    """把骨架摊平成 {字段名: {value,...}}，供模板占位符引用。只含训练集算出的字段。"""
    out = {}
    for side in ("side_A", "side_B", "side_B_any_positive"):
        sd = (sk.get("sides") or {}).get(side)
        if not sd:
            continue
        for metric, m in sd["metrics"].items():
            if not isinstance(m, dict):
                continue
            for stat in ("median", "q1", "q3", "n"):
                out[f"train.{side}.{metric}.{stat}"] = {
                    "value": m.get(stat), "口径": m.get("口径"), "n": m.get("n"),
                    "来源文件": m.get("来源文件"), "train_only": m.get("train_only", True)}
        if "n_cases" in sd:
            out[f"train.{side}.n_cases"] = {"value": sd["n_cases"], "口径": sd["meaning"], "train_only": True}
    er = sk.get("error_records") or {}
    for k in ("n_error_records", "n_error_cases", "n_miss_real", "n_false_alarm", "n_gold_P1_pred_P2", "n_gold_P2_pred_P1"):
        if k in er:
            out[f"train.errors.{k}"] = {"value": er[k], "口径": er.get("口径"), "来源文件": er.get("来源文件"), "train_only": True}
    cc = sk.get("culprit_counts")
    if cc:
        for k in ("n_cases_both_detected", "A_gold_P1", "B_gold_P1", "A_gold_any", "B_gold_any"):
            out[f"train.culprit.{k}"] = {"value": cc[k], "口径": cc.get("口径"), "train_only": True}
    return out


def _as_notes(blob):
    return blob["notes"] if isinstance(blob, dict) and "notes" in blob else blob


def safe_write(path: Path, text: str):
    if path.exists():
        raise SystemExit(f"拒绝覆盖已有文件：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, default=OUT_DIR)
    args = ap.parse_args()
    td = TrainData()
    pool = _as_notes(json.loads(P.NOTES_POOL80.read_text(encoding="utf-8")))
    acc = _as_notes(json.loads(P.NOTES_ACCEPTED11.read_text(encoding="utf-8")))
    acc_ids = {n["note_id"] for n in acc}
    res = []
    for n in pool:
        sk = build_note_skeleton(n, td)
        sk["fields"] = flat_fields(sk)
        sk["in_accepted11"] = n["note_id"] in acc_ids
        res.append(sk)
    summ = {
        "n_notes": len(res),
        "computable": sum(1 for s in res if s["computable"]),
        "not_computable": [s["note_id"] for s in res if not s["computable"]],
        "by_pair_type": dict(collections.Counter(s["pair_type"] for s in res)),
        "train_cases": len(td.train_ids),
        "test_split_read": False,
        "api_calls": 0,
    }
    safe_write(args.outdir / "train_skeleton_pool80.json", json.dumps({"summary": summ, "notes": res}, ensure_ascii=False, indent=1))
    print(json.dumps(summ, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
