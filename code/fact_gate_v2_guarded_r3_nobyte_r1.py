"""采纳前事实核查门禁 v2（优化第 3 条修正版）。

相对 v1（fact_gate.py）的修正：
问题 3 术语：邻近正则不得跨越 ）。 。 ； 换行（以及 （ ( ， , 、）；并新增括号释义检查 NC（X）/ X（NC）。
          输出与 badcase_v2 人工口径（文本含「中性粒」即计）的逐条差异。
问题 4 支持数：support_n 必须能从训练集错误统计原始记录 results/phase1/errors.json 按 (axis, pair) 重新计数得到才算通过；
          只能与笔记内部字段（factor_snapshot、截断的 support_cases）自洽的，标「未能从原始记录复算」，不算通过。
问题 5 统计方向：对所有笔记（不再只查结核）检查方向性统计声称：
          - 数值型：轴 C「P1侧中位SMRN=x … P2侧=y」的 x/y 大小方向 vs 训练集骨架两侧中位数方向
          - 文字型：轴 C 方向词（低值/高值、较低/较高、高于/低于、低载量/高载量…）
          - 样本级成对规则：「若样本SMRN<X，倾向P1侧；若SMRN>X，倾向P2侧」
          - 轴 A 真病原 vs 背景：如「真感染序列数高于背景」「核酸释放量低于背景菌群」
          - 轴 R 报告模式两侧
          训练集方向来自 train_stats_skeleton（训练集一声标注 + 候选表）。
只读训练集；不读测试集；不调用大模型；不覆盖已有文件。
"""
import sys; sys.dont_write_bytecode = True  # nobyte_r1：先置标志（不碰文件系统），再装守卫；任何 v2 模块都在 install() 之后才被 import
import test_guard_v3_r3_nobyte_r1 as _guard; _guard.install(profile="v2_whitelist")
# r3 白名单守卫版：原件 fact_gate_v2.py 与 r2 守卫版均保留不改；本文件相对原件只多这 2 行并删去 from __future__ import annotations。

import argparse
import collections
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa: E402
import fact_gate as FG1  # noqa: E402  v1 的定义检查、文本拼接
import stats_skeleton_v2 as SK2  # noqa: E402
import train_stats_skeleton as TSS  # noqa: E402

V2_RESULTS = P.V2_ROOT / "results"
ERRORS_JSON = V2_RESULTS / "phase1" / "errors.json"
TERM_V2 = P.CONFIG / "terminology_v2.json"


def _load_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def safe_write(path: Path, text: str):
    if path.exists():
        raise SystemExit(f"拒绝覆盖已有文件：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _as_notes(blob):
    return blob["notes"] if isinstance(blob, dict) else blob


# ---------------- 问题 3：术语 ----------------
def check_terminology_v2(note: dict, term_cfg: dict) -> dict:
    text = FG1.note_text_blob(note)
    failures, evidence, glosses = [], [], []
    for term in term_cfg["terms"]:
        for pp in term.get("proximity_patterns") or []:
            for m in re.finditer(pp["pattern"], text):
                failures.append({"kind": "proximity", "pattern_id": pp["id"], "match": m.group(0)})
                evidence.append(text[max(0, m.start() - 30):m.end() + 20].replace("\n", "⏎"))
        for gp in term.get("gloss_patterns") or []:
            for m in re.finditer(gp["pattern"], text):
                g = m.group("gloss").strip()
                if re.search(term["gloss_wrong_regex"], g):
                    verdict = "错误释义（血细胞计数）"
                elif re.search(term["gloss_correct_regex"], g, flags=re.IGNORECASE):
                    verdict = "正确（阴性对照）"
                elif re.search(term["gloss_noncanonical_regex"], g):
                    verdict = "非标准释义（未写阴性对照，但非中性粒细胞）"
                else:
                    verdict = "其他释义"
                glosses.append({"pattern_id": gp["id"], "match": m.group(0), "gloss": g, "verdict": verdict})
                if verdict.startswith("错误释义"):
                    failures.append({"kind": "gloss", "pattern_id": gp["id"], "match": m.group(0), "gloss": g})
    # 去重（同一片段被多个模式命中）
    seen, uniq = set(), []
    for f in failures:
        k = f["match"]
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    return {"check": "terminology", "pass": len(uniq) == 0, "failures": uniq,
            "evidence": evidence[:6], "nc_glosses": glosses,
            "mentions_neutrophil": "中性粒" in text}


# ---------------- 问题 4：支持数 ----------------
def load_error_index():
    errs = _load_json(ERRORS_JSON)
    idx = collections.defaultdict(list)
    for r in errs:
        idx[(r.get("axis"), r.get("pair"))].append(r)
    return errs, idx


def check_support_v2(note: dict, err_idx) -> dict:
    dr = note.get("decision_rule") or {}
    support_n = dr.get("support_n")
    cases = dr.get("support_cases") or []
    snap = note.get("factor_snapshot") or {}
    key = (note.get("axis"), note.get("differential_pair"))
    recs = err_idx.get(key, [])
    raw_n = len(recs)
    raw_sids = {r.get("sid") for r in recs}
    internal = []
    for k in ("n_errors", "n"):
        if isinstance(snap.get(k), int):
            internal.append({"field": f"factor_snapshot.{k}", "value": snap[k], "equal_support_n": snap[k] == support_n})
    if "n_miss" in snap and "n_fa" in snap:
        s = (snap.get("n_miss") or 0) + (snap.get("n_fa") or 0)
        internal.append({"field": "factor_snapshot.n_miss+n_fa", "value": s, "equal_support_n": s == support_n})
    internal.append({"field": "len(support_cases)", "value": len(cases),
                     "note": "support_cases 截断到 20，不能证明 support_n"})
    internal_consistent = any(x.get("equal_support_n") for x in internal if x["field"] != "len(support_cases)") \
        or (len(cases) > 0 and support_n == len(cases))
    cases_subset = set(cases) <= raw_sids
    if raw_n > 0 and support_n == raw_n and cases_subset:
        verdict = "通过：从原始记录复算一致"
        ok = True
    elif raw_n == 0:
        verdict = "未能从原始记录复算（errors.json 中无该 axis/pair 的记录）"
        ok = False
    else:
        verdict = "不通过：与原始记录计数不一致"
        ok = False
    return {"check": "support_from_raw_errors", "pass": ok, "support_n": support_n,
            "raw_recount_errors_json": raw_n, "raw_unique_sids": len(raw_sids),
            "support_cases_n": len(cases), "support_cases_subset_of_raw": cases_subset,
            "internal_fields": internal, "internal_consistent": internal_consistent,
            "verdict": verdict,
            "source": str(ERRORS_JSON), "group_key": {"axis": key[0], "pair": key[1]}}


# ---------------- 问题 5：统计方向 ----------------
A_RATIO_RE = re.compile(r"(?:SMRN/NC\s*)?比值(?:通常|往往|常|一般|多|可能)?(?:显著|明显)?(?P<w>高于|低于)背景")
A_SEQ_RE = re.compile(r"(?:序列数|核酸释放量|检出序列数)(?:通常|往往|常|一般|多)?(?:显著|明显)?(?P<w>高于|低于)背景")
A_REAL_SEQ_RE = re.compile(r"若为真感染，其序列数常(?P<w>高于|低于)背景")


def _dir_from_word(subject_is_A: bool, w: str) -> str:
    high = w in ("高于", "较高", "偏高", "升高")
    if subject_is_A:
        return "A_gt_B" if high else "A_lt_B"
    return "A_lt_B" if high else "A_gt_B"


def check_direction_v2(note: dict, sk: dict, tokens: list[dict], orig_dir_checks: list[dict]) -> dict:
    axis = note.get("axis")
    claims = []
    computable = bool(sk.get("computable"))
    # 1) 数值型中位数声称（轴 C）：同一字段内成对的 P1 / P2 中位数声称
    by_field = collections.defaultdict(dict)
    for t in tokens:
        if t.get("role") == "median_claim" and t.get("raw") not in (None, "None"):
            by_field[t["field"]].setdefault(t.get("side"), t)
    for f, d in by_field.items():
        if "side_A" in d and "side_B" in d:
            a, b = float(d["side_A"]["raw"]), float(d["side_B"]["raw"])
            claimed = "A_gt_B" if a > b else ("A_lt_B" if a < b else "equal")
            claims.append({"kind": "数值中位数声称", "field": f, "claimed_P1": a, "claimed_P2": b,
                           "claimed_direction": claimed,
                           "context": d["side_A"]["context"] + " … " + d["side_B"]["context"]})
    # 2) 文字型方向（轴 C，来自 stats_skeleton_v2 的原文方向检查）
    for c in orig_dir_checks:
        claims.append({"kind": "文字方向：" + c["claim_type"], "field": c["field"], "side": c["side"],
                       "word": c["word"], "claimed_direction": c["claimed_direction"], "context": c["clause"]})
    # 3) 轴 A：真病原 vs 背景
    if axis == "A":
        for f, text in SK2.iter_text_fields(note):
            for sent in re.split(r"(?<=[。；;\n])", text):
                for rx, metric in ((A_RATIO_RE, "ratio_p1"), (A_SEQ_RE, "cand_smrn"), (A_REAL_SEQ_RE, "cand_smrn")):
                    for m in rx.finditer(sent):
                        # 主语是否为真病原侧：背景出现在方向词之后 → 主语是真病原
                        ctype = "条件分支" if (f.startswith("interaction_rules") or re.search(r"若|则", sent)) else "描述性声称"
                        claims.append({"kind": "轴A 真病原vs背景 文字方向：" + ctype, "field": f, "metric": metric,
                                       "word": m.group("w"), "claimed_direction": _dir_from_word(True, m.group("w")),
                                       "context": sent.strip()})
    # 轴 C：原文中位数写成字面 None（无数值可比）
    if axis == "C":
        for f, text in SK2.iter_text_fields(note):
            for m in re.finditer(r"P[12]侧?(?:中位)?SMRN\s*(?:=|为)\s*None|P[12]\s*=\s*None", text):
                claims.append({"kind": "数值中位数声称（原文为 None）", "field": f, "claimed_direction": "unknown",
                               "context": text[max(0, m.start() - 10):m.end() + 30]})
    # 轴 R：两侧报告模式的序列数方向（条件句，只列出不拒绝）
    if axis == "R":
        sides = sk.get("sides") or {}
        la = str((sides.get("side_A") or {}).get("label") or "").replace("PATTERN:", "")
        lb = str((sides.get("side_B") or {}).get("label") or "").replace("PATTERN:", "")
        for f, text in SK2.iter_text_fields(note):
            for sent in re.split(r"(?<=[。；;\n])", text):
                for m in re.finditer(r"(P[12]_only|P1\+P2|multi_P1)(?:模式)?中P[12]序列数(?:显著|明显)?(?P<w>高于|低于)(P[12]_only|P1\+P2|multi_P1)(?:模式)?中P[12]序列数", sent):
                    subj, obj, w = m.group(1), m.group(3), m.group("w")
                    if {subj, obj} != {la, lb}:
                        continue
                    d = _dir_from_word(subj == la, w)
                    claims.append({"kind": "轴R 报告模式序列数方向：条件分支", "field": f, "metric": "case_max_cand_smrn",
                                   "claimed_direction": d, "context": sent.strip()})
    # 训练集方向
    tdirs = sk.get("directions") or {}
    results = []
    for c in claims:
        metric = c.get("metric") or "cand_smrn"
        td = tdirs.get(metric)
        alt = None
        if axis == "C" and "gold_reads" in tdirs:
            alt = tdirs.get("gold_reads")
        if not computable or td in (None, "equal", "NA"):
            verdict = "不能判定（无可计算训练集方向）"
        elif c["claimed_direction"] in ("equal", "unknown"):
            verdict = "不能判定（声称两侧相等或原文为 None）"
        elif c["claimed_direction"] == td:
            verdict = "一致"
        else:
            verdict = "不一致"
        if alt and td and alt != td and verdict in ("一致", "不一致"):
            verdict += "（口径冲突：cand_smrn 与 gold_reads 方向不同）"
        results.append({**c, "train_direction": td, "train_direction_gold_reads": alt, "verdict": verdict})
    # 条件分支 / 错判叙述 / 缺失值解释 / 非载量指标方向：列出但不作为拒绝依据
    hard_kinds_excluded = ("条件分支", "错判叙述", "缺失值解释", "非载量指标方向")
    hard_bad = [r for r in results if r["verdict"].startswith("不一致") and not any(k in r["kind"] for k in hard_kinds_excluded)]
    soft_bad = [r for r in results if r["verdict"].startswith("不一致") and any(k in r["kind"] for k in hard_kinds_excluded)]
    if not results:
        overall = "无方向性统计声称"
    elif hard_bad:
        overall = "不一致"
    elif any(r["verdict"] == "一致" for r in results):
        overall = "一致" if not soft_bad else "一致（但有条件/叙述类方向冲突，见 soft）"
    else:
        overall = "不能判定"
    return {"check": "stats_direction_all_notes", "pass": not hard_bad, "overall": overall,
            "n_claims": len(results), "claims": results, "hard_inconsistent": hard_bad, "soft_inconsistent": soft_bad,
            "train_directions": tdirs, "skeleton_computable": computable}


# ---------------- 汇总 ----------------
def gate_one(note, term_cfg, definitions, err_idx, td):
    sk = TSS.build_note_skeleton(note, td)
    sk["fields"] = TSS.flat_fields(sk)
    skn = SK2.skeletonize_note_v2(note, sk)
    checks = [
        check_terminology_v2(note, term_cfg),
        FG1.check_definitions(note, definitions),
        check_direction_v2(note, sk, skn["number_tokens_v2"], skn.get("direction_checks_original_text") or []),
        check_support_v2(note, err_idx),
    ]
    ok = all(c["pass"] for c in checks)
    # 笔记自写数字：原文统计候选数字中，未被训练集字段绑定或绑定但不一致
    toks = [t for t in skn["number_tokens_v2"] if t["category"] == "stat_candidate"]
    self_written = [t for t in toks if t["action"] == "remove_unverified" or t.get("check") == "不一致"]
    return {
        "note_id": note.get("note_id"), "axis": note.get("axis"), "differential_pair": note.get("differential_pair"),
        "old_status": (note.get("decision_rule") or {}).get("status"),
        "pass": ok, "new_status": (note.get("decision_rule") or {}).get("status") if ok else "rejected_by_fact_gate",
        "failed_checks": [c["check"] for c in checks if not c["pass"]],
        "checks": checks,
        "n_stat_numbers_in_text": len(toks),
        "n_self_written_numbers": len(self_written),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, default=P.RESULTS / "fact_gate_v2")
    args = ap.parse_args()
    term_cfg = _load_json(TERM_V2)
    definitions = _load_json(P.DEFINITIONS)
    errs, err_idx = load_error_index()
    td = TSS.TrainData()
    pool = _as_notes(_load_json(P.NOTES_POOL80))
    acc = _as_notes(_load_json(P.NOTES_ACCEPTED11))
    acc_ids = {n["note_id"] for n in acc}
    reps = [gate_one(n, term_cfg, definitions, err_idx, td) for n in pool]
    reps_acc = [r for r in reps if r["note_id"] in acc_ids]

    def summarize(rs):
        return {"n": len(rs), "n_pass": sum(r["pass"] for r in rs), "n_reject": sum(not r["pass"] for r in rs),
                "reject_by_check": dict(collections.Counter(c for r in rs for c in r["failed_checks"])),
                "reject_ids": [r["note_id"] for r in rs if not r["pass"]],
                "old_status_counts": dict(collections.Counter(r["old_status"] for r in rs)),
                "new_status_counts": dict(collections.Counter(r["new_status"] for r in rs))}

    # 术语 vs 人工
    term_rows = []
    for r in reps:
        tc = r["checks"][0]
        human = tc["mentions_neutrophil"]
        gate = not tc["pass"]
        if human or gate:
            reason = ""
            if human and gate:
                reason = "一致：门禁拒绝，人工也计为 NC=中性粒"
            elif human and not gate:
                reason = "人工计入（文本含「中性粒」），门禁未拒绝：中性粒只作为炎症/临床描述出现，未把 NC 释义为中性粒细胞"
            elif gate and not human:
                reason = "门禁拒绝但文本不含「中性粒」：NC 被释义为其他非阴性对照含义"
            term_rows.append({"note_id": r["note_id"], "accepted11": r["note_id"] in acc_ids,
                              "human_contains_中性粒": human, "gate_v2_reject": gate,
                              "failures": [f["match"] for f in tc["failures"]],
                              "nc_glosses": [g["match"] + "→" + g["verdict"] for g in tc["nc_glosses"]],
                              "reason": reason})
    v1 = _load_json(P.GATE_DIR / "gate_summary.json")
    summary = {
        "pool80": summarize(reps), "accepted11": summarize(reps_acc),
        "v1_pool80": {k: v1["pool80"].get(k) for k in ("n_pass", "n_reject", "reject_by_check")},
        "v1_accepted11": {k: v1["accepted11"].get(k) for k in ("n_pass", "n_reject", "reject_by_check")},
        "terminology_vs_human": {
            "human_pool_count": sum(1 for x in term_rows if x["human_contains_中性粒"]),
            "gate_v2_pool_reject": sum(1 for x in term_rows if x["gate_v2_reject"]),
            "human_accepted_count": sum(1 for x in term_rows if x["human_contains_中性粒"] and x["accepted11"]),
            "gate_v2_accepted_reject": sum(1 for x in term_rows if x["gate_v2_reject"] and x["accepted11"]),
            "rows": term_rows},
        "support": [{"note_id": r["note_id"], "accepted11": r["note_id"] in acc_ids,
                     **{k: r["checks"][3][k] for k in ("support_n", "raw_recount_errors_json", "support_cases_n",
                                                        "internal_consistent", "verdict")}} for r in reps],
        "direction": [{"note_id": r["note_id"], "axis": r["axis"], "accepted11": r["note_id"] in acc_ids,
                       "overall": r["checks"][2]["overall"], "n_claims": r["checks"][2]["n_claims"],
                       "hard": [f"{c['kind']}|{c.get('claimed_direction')}|train={c.get('train_direction')}|{c['context'][:80]}" for c in r["checks"][2]["hard_inconsistent"]],
                       "soft": [f"{c['kind']}|{c.get('claimed_direction')}|train={c.get('train_direction')}|{c['context'][:80]}" for c in r["checks"][2]["soft_inconsistent"]]}
                      for r in reps],
        "errors_json_records": len(errs),
        "api_calls": 0, "test_split_read": False,
    }
    safe_write(args.outdir / "gate_v2_pool80.json", json.dumps({"reports": reps}, ensure_ascii=False, indent=1))
    safe_write(args.outdir / "gate_v2_summary.json", json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps({k: summary[k] for k in ("pool80", "accepted11", "v1_pool80", "v1_accepted11")}, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in summary["terminology_vs_human"].items() if k != "rows"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
