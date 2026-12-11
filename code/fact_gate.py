"""采纳前事实核查门禁（优化第 3 条）。

检查项（任一不过关 → status=rejected_by_fact_gate）：
1. 术语表：NC ≠ 中性粒细胞
2. 定义表：multi_P1 ≠ 同患者多次送检
3. 统计方向：笔记中关于 SMRN/reads/NC 比值等大小方向须与训练集全体复算一致
4. 支持数非占位：support_cases 空而 support_n>0，或已知硬编码，拒

另：新采纳流程取消「强制采纳 N-E/N-L」与「不足 5 条按 support 拔高」（见 apply_gate_to_pool）。
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import statistics as st
import sys
from pathlib import Path

import paths_v3 as P

sys.path.insert(0, str(P.V2_CODE))


def _load_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def note_text_blob(note: dict) -> str:
    parts = []
    dr = note.get("decision_rule") or {}
    parts.append(str(dr.get("text") or ""))
    parts.append(str(note.get("llm_why") or ""))
    for s in note.get("shared_similarities") or []:
        parts.append(str(s))
    for r in note.get("interaction_rules") or []:
        if isinstance(r, dict):
            parts.append(str(r.get("if") or ""))
            parts.append(str(r.get("then") or ""))
        else:
            parts.append(str(r))
    # discriminators 里也可能有 note 文字
    disc = note.get("discriminators") or {}
    parts.append(json.dumps(disc, ensure_ascii=False))
    return "\n".join(parts)


def find_spans(text: str, pattern: str, window: int = 40) -> list[dict]:
    out = []
    for m in re.finditer(pattern, text, flags=re.IGNORECASE | re.DOTALL):
        a = max(0, m.start() - window)
        b = min(len(text), m.end() + window)
        out.append({"match": m.group(0), "span": [m.start(), m.end()], "context": text[a:b]})
    return out


# ---------- check 1: terminology ----------
def check_terminology(note: dict, terminology: dict) -> dict:
    text = note_text_blob(note)
    failures = []
    evidence = []
    for term in terminology.get("terms") or []:
        for bad in term.get("forbidden_senses") or []:
            for pat in bad.get("patterns") or []:
                hits = find_spans(text, pat)
                if hits:
                    failures.append(
                        {
                            "term_id": term["id"],
                            "forbidden_id": bad["id"],
                            "pattern": pat,
                            "note": bad.get("note"),
                        }
                    )
                    evidence.extend(hits[:3])
    return {
        "check": "terminology",
        "pass": len(failures) == 0,
        "failures": failures,
        "evidence": evidence[:6],
    }


# ---------- check 2: definitions ----------
def check_definitions(note: dict, definitions: dict) -> dict:
    text = note_text_blob(note)
    failures = []
    evidence = []
    # 仅当笔记提到该定义 id 或相关模式时才检查冲突
    for d in definitions.get("definitions") or []:
        did = d["id"]
        # multi_P1 相关：若文字提到 multi_P1 或 PATTERN:multi_P1
        mentioned = bool(re.search(re.escape(did), text, flags=re.IGNORECASE))
        if did == "multi_P1":
            mentioned = mentioned or bool(re.search(r"multi[_\s-]?P1", text, flags=re.IGNORECASE))
        if not mentioned:
            continue
        for bad in d.get("forbidden_senses") or []:
            for pat in bad.get("patterns") or []:
                hits = find_spans(text, pat)
                if hits:
                    failures.append(
                        {
                            "def_id": did,
                            "canonical": d["canonical"],
                            "forbidden_id": bad["id"],
                            "pattern": pat,
                            "note": bad.get("note"),
                        }
                    )
                    evidence.extend(hits[:3])
    return {
        "check": "definitions",
        "pass": len(failures) == 0,
        "failures": failures,
        "evidence": evidence[:6],
    }


# ---------- check 3: stats direction ----------
def _is_tb_pathogen(name: str) -> bool:
    if name in P.MTBC_CN_MEMBERS:
        return True
    if "结核分枝杆菌" in name and "硬脂酸" not in name:
        return True
    return False


def _is_tb_cand_row(chinese: str, species: str) -> bool:
    ch = chinese or ""
    sp = species or ""
    if "硬脂酸" in ch:
        return False
    if "结核" in ch:
        return True
    return sp in P.MTBC_LAT or sp.startswith("Mycobacterium_tuberculosis")


def recompute_train_tb_stats(train_ids: set[str]) -> dict:
    """训练集全体：结核复合群 P1/P2 的 reads（金标）与 SMRN（候选聚合）。"""
    import pandas as pd

    p1_reads, p2_reads = [], []
    with open(P.LABELS, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["studyID"] not in train_ids:
                continue
            if r["tag"] not in ("P1", "P2"):
                continue
            path = r["Pathogen"].strip()
            if not _is_tb_pathogen(path):
                continue
            try:
                reads = float(r["reads"])
            except (TypeError, ValueError):
                continue
            (p1_reads if r["tag"] == "P1" else p2_reads).append(
                {"studyID": r["studyID"], "Pathogen": path, "reads": reads}
            )

    # gold map for SMRN join
    gold_tb = collections.defaultdict(lambda: {"P1": False, "P2": False})
    for row in p1_reads:
        gold_tb[row["studyID"]]["P1"] = True
    for row in p2_reads:
        gold_tb[row["studyID"]]["P2"] = True

    cand = pd.read_parquet(P.CANDIDATES)
    smrn_p1, smrn_p2 = [], []
    for sid, tags in gold_tb.items():
        sub = cand[cand.study_id == sid]
        if sub.empty:
            continue
        mask = sub.apply(lambda r: _is_tb_cand_row(str(r.get("Chinese") or ""), str(r.get("Species") or "")), axis=1)
        tb = sub[mask]
        if tb.empty:
            continue
        total = float(tb["SMRN"].sum())
        # 病例若同时有 P1+P2 结核极少见；按标签侧分别计入
        if tags["P1"]:
            smrn_p1.append({"studyID": sid, "SMRN": total})
        if tags["P2"] and not tags["P1"]:
            smrn_p2.append({"studyID": sid, "SMRN": total})

    def pack(rows, key):
        vals = [r[key] for r in rows]
        return {
            "n": len(vals),
            "median": round(st.median(vals), 4) if vals else None,
            "mean": round(sum(vals) / len(vals), 4) if vals else None,
            "source_file": str(P.LABELS if key == "reads" else P.CANDIDATES),
            "sample_ids": [r.get("studyID") for r in rows[:8]],
        }

    return {
        "group": "结核分枝杆菌复合群（训练集一声标注）",
        "scope": "split_train.tsv 全体，非 E1 错级子集",
        "reads_gold": {
            "P1": pack(p1_reads, "reads"),
            "P2": pack(p2_reads, "reads"),
            "direction": "P1_median_gt_P2"
            if (p1_reads and p2_reads and st.median([r["reads"] for r in p1_reads]) > st.median([r["reads"] for r in p2_reads]))
            else "P1_median_le_P2",
        },
        "smrn_candidates_aggregated": {
            "P1": pack(smrn_p1, "SMRN"),
            "P2": pack(smrn_p2, "SMRN"),
            "direction": "P1_median_gt_P2"
            if (smrn_p1 and smrn_p2 and st.median([r["SMRN"] for r in smrn_p1]) > st.median([r["SMRN"] for r in smrn_p2]))
            else "P1_median_le_P2",
            "note": "P2 仅计 P2-only 病例的候选聚合 SMRN；P1 计所有金标含 P1 结核的病例",
        },
    }


def _extract_claimed_medians(text: str) -> list[dict]:
    """从文字抽取类似 P1...中位...=3 / P2...=19 的声称。"""
    claims = []
    # P1侧中位SMRN=3.0（低值），P2侧=19.0（高值）
    m = re.search(
        r"P1[^。\n]{0,20}中位\s*SMRN\s*=\s*([0-9.]+)[^。\n]{0,30}P2[^。\n]{0,10}=\s*([0-9.]+)",
        text,
        flags=re.IGNORECASE,
    )
    if m:
        claims.append({"kind": "P1_P2_smrn_medians", "P1": float(m.group(1)), "P2": float(m.group(2)), "match": m.group(0)})
    # 「SMRN<5，倾向P1」「SMRN>15，倾向P2」暗示 P1 低、P2 高
    if re.search(r"SMRN\s*<\s*\d+[^。\n]{0,20}倾向\s*P1", text) and re.search(
        r"SMRN\s*>\s*\d+[^。\n]{0,20}倾向\s*P2", text
    ):
        claims.append({"kind": "threshold_implies_P1_low_P2_high", "match": "SMRN<θ→P1 & SMRN>θ→P2"})
    # 显式「P1 ... 低」「P2 ... 高」且同句谈 SMRN
    if re.search(r"P1[^。\n]{0,30}(低值|低于|更低)", text) and re.search(
        r"P2[^。\n]{0,30}(高值|高于|更高)", text
    ):
        if re.search(r"SMRN|reads|序列", text, flags=re.IGNORECASE):
            claims.append({"kind": "P1_low_P2_high_wording", "match": "P1低/P2高 wording with SMRN|reads"})
    return claims


def check_stats_direction(note: dict, tb_stats: dict) -> dict:
    text = note_text_blob(note)
    unit = None
    side = note.get("side_A") or {}
    if isinstance(side, dict):
        unit = side.get("unit")
    pair = note.get("differential_pair") or ""
    # 仅对结核相关笔记做方向硬核验；其他笔记若出现明确 P1/P2 中位对比也记录但不强制（无全体复算）
    is_tb_note = (
        (unit and _is_tb_pathogen(str(unit)))
        or ("结核" in pair)
        or ("结核" in text[:200])
    )
    claims = _extract_claimed_medians(text)
    failures = []
    evidence = []
    if is_tb_note and claims:
        gold_dir = tb_stats["reads_gold"]["direction"]
        smrn_dir = tb_stats["smrn_candidates_aggregated"]["direction"]
        # 训练集全体：P1 应高于 P2
        expect_p1_gt_p2 = gold_dir == "P1_median_gt_P2" or smrn_dir == "P1_median_gt_P2"
        for c in claims:
            claimed_p1_lt_p2 = False
            if c["kind"] == "P1_P2_smrn_medians":
                claimed_p1_lt_p2 = c["P1"] < c["P2"]
            else:
                claimed_p1_lt_p2 = True
            if expect_p1_gt_p2 and claimed_p1_lt_p2:
                failures.append(
                    {
                        "reason": "claimed_P1_lt_P2_but_train_P1_gt_P2",
                        "claim": c,
                        "recompute": {
                            "reads_gold": tb_stats["reads_gold"],
                            "smrn_candidates_aggregated": tb_stats["smrn_candidates_aggregated"],
                        },
                    }
                )
                evidence.append({"claim": c, "train_reads_P1_median": tb_stats["reads_gold"]["P1"]["median"],
                                 "train_reads_P2_median": tb_stats["reads_gold"]["P2"]["median"],
                                 "train_smrn_P1_median": tb_stats["smrn_candidates_aggregated"]["P1"]["median"],
                                 "train_smrn_P2_median": tb_stats["smrn_candidates_aggregated"]["P2"]["median"]})
    return {
        "check": "stats_direction",
        "pass": len(failures) == 0,
        "applicable": bool(is_tb_note and claims) or bool(claims),
        "is_tb_note": is_tb_note,
        "claims": claims,
        "failures": failures,
        "evidence": evidence,
        "recompute_tb": tb_stats if is_tb_note else None,
    }


# ---------- check 4: support_n placeholder ----------
KNOWN_HARDCODE_SUPPORT = {
    "N-L-inflam_support": 100,  # notes_v2.py 硬编码
}


def check_support_placeholder(note: dict) -> dict:
    dr = note.get("decision_rule") or {}
    support_n = dr.get("support_n")
    cases = dr.get("support_cases") or []
    snap = note.get("factor_snapshot") or {}
    failures = []
    evidence = []
    nid = note.get("note_id")

    if support_n is None:
        return {"check": "support_placeholder", "pass": True, "failures": [], "evidence": [], "note": "no support_n"}

    try:
        support_n = int(support_n)
    except (TypeError, ValueError):
        failures.append({"reason": "support_n_not_int", "support_n": support_n})
        return {"check": "support_placeholder", "pass": False, "failures": failures, "evidence": []}

    # 硬编码占位
    if nid in KNOWN_HARDCODE_SUPPORT and support_n == KNOWN_HARDCODE_SUPPORT[nid]:
        failures.append(
            {
                "reason": "known_hardcoded_support_n",
                "note_id": nid,
                "support_n": support_n,
                "code_ref": "notes_v2.py decision_rule support_n=100 for N-L",
            }
        )

    # support_cases 空而 support_n>0
    if support_n > 0 and len(cases) == 0:
        failures.append(
            {
                "reason": "empty_support_cases_with_positive_support_n",
                "support_n": support_n,
                "support_cases_n": 0,
            }
        )

    # 可复算一致性：优先 factor_snapshot 计数，其次 support_cases 长度（允许截断到 20）
    recomputable = False
    recon_from = None
    for key in ("n_errors", "n", "n_miss", "n_fa"):
        if key in snap and isinstance(snap[key], int):
            # n_miss+n_fa 组合
            pass
    if "n_errors" in snap and snap["n_errors"] == support_n:
        recomputable = True
        recon_from = "factor_snapshot.n_errors"
    elif "n" in snap and snap["n"] == support_n:
        recomputable = True
        recon_from = "factor_snapshot.n"
    elif "n_miss" in snap and "n_fa" in snap and (snap["n_miss"] + snap["n_fa"]) == support_n:
        recomputable = True
        recon_from = "factor_snapshot.n_miss+n_fa"
    elif len(cases) > 0 and support_n == len(cases):
        recomputable = True
        recon_from = "len(support_cases)"
    elif len(cases) > 0 and support_n > len(cases) and len(cases) == 20:
        # aggregate_to_notes 截断到 20
        recomputable = True
        recon_from = "support_cases_truncated_20_and_support_n_ge"

    if support_n > 0 and not recomputable and not failures:
        # 没有失败项但也无法复算 → 拒
        failures.append(
            {
                "reason": "support_n_not_recomputable",
                "support_n": support_n,
                "support_cases_n": len(cases),
                "factor_snapshot": snap,
            }
        )

    evidence.append(
        {
            "support_n": support_n,
            "support_cases_n": len(cases),
            "recomputable": recomputable,
            "recon_from": recon_from,
            "factor_snapshot": snap,
        }
    )
    return {
        "check": "support_placeholder",
        "pass": len(failures) == 0,
        "failures": failures,
        "evidence": evidence,
        "recomputable": recomputable,
        "recon_from": recon_from,
    }


def gate_one_note(note: dict, terminology: dict, definitions: dict, tb_stats: dict) -> dict:
    checks = [
        check_terminology(note, terminology),
        check_definitions(note, definitions),
        check_stats_direction(note, tb_stats),
        check_support_placeholder(note),
    ]
    ok = all(c["pass"] for c in checks)
    dr = dict(note.get("decision_rule") or {})
    old_status = dr.get("status")
    reasons = []
    for c in checks:
        if not c["pass"]:
            for f in c.get("failures") or []:
                reasons.append({"check": c["check"], **f})
    new_status = old_status if ok else "rejected_by_fact_gate"
    return {
        "note_id": note.get("note_id"),
        "axis": note.get("axis"),
        "old_status": old_status,
        "new_status": new_status,
        "pass": ok,
        "checks": checks,
        "reject_reasons": reasons,
    }


def apply_gate_to_pool(notes: list[dict], terminology: dict, definitions: dict, tb_stats: dict,
                       cancel_force_accept: bool = True) -> tuple[list[dict], list[dict]]:
    """返回 (gated_notes, per_note_reports)。取消强制采纳与拔高：仅保留 gate 通过且原 accepted 的，
    不再把 N-E/N-L 强制 accepted，也不按 support 拔高 candidate。"""
    reports = []
    out_notes = []
    for n in notes:
        n2 = json.loads(json.dumps(n, ensure_ascii=False))  # deep copy via json
        rep = gate_one_note(n2, terminology, definitions, tb_stats)
        reports.append(rep)
        dr = n2.setdefault("decision_rule", {})
        if not rep["pass"]:
            dr["status"] = "rejected_by_fact_gate"
            dr["fact_gate_reasons"] = rep["reject_reasons"]
        else:
            # 通过门禁：保持原 status，但若 cancel_force 且我们要重新定义采纳，留给上层
            dr["fact_gate_pass"] = True
        out_notes.append(n2)

    if cancel_force_accept:
        # 新采纳逻辑：只有 gate 通过 且 （原 net_flips>0 且 support>=3，或已是 accepted 且非强制产物）
        # 这里明确：不再强制 N-E/N-L；若它们未过 gate 已是 rejected；若过 gate 仍看原 flip 规则
        for n in out_notes:
            dr = n.get("decision_rule") or {}
            if dr.get("status") == "rejected_by_fact_gate":
                continue
            # 取消「强制」：若仅因强制而 accepted、但 net_flips 不满足，降为 candidate_needs_ab_test
            nid = n.get("note_id")
            net = dr.get("net_flips")
            support_n = dr.get("support_n") or 0
            if nid in ("N-E-case_neg_vs_pos", "N-L-inflam_support"):
                # 标记曾被强制；第 5 条对照实验前暂保留 accepted_pending_ab 若过 gate
                if dr.get("status") == "accepted":
                    if net is None or (isinstance(net, (int, float)) and net <= 0) or support_n < 3:
                        dr["status"] = "accepted_was_forced_pending_ab"
                        dr["force_accept_cancelled"] = True
            # 不拔高 candidate
    return out_notes, reports


def compare_with_human_audit(reports: list[dict], analysis: dict) -> dict:
    human = {a["note_id"]: a for a in analysis.get("notes11_audit") or []}
    human_wrong = {nid for nid, a in human.items() if a.get("verdict") == "错"}
    human_partial = {nid for nid, a in human.items() if a.get("verdict") == "部分错"}
    gate_reject = {r["note_id"] for r in reports if not r["pass"]}
    caught_wrong = sorted(human_wrong & gate_reject)
    missed_wrong = sorted(human_wrong - gate_reject)
    extra_reject_on_partial = sorted(human_partial & gate_reject)
    return {
        "human_wrong_ids": sorted(human_wrong),
        "human_partial_ids": sorted(human_partial),
        "gate_reject_ids_in_11": sorted(gate_reject & set(human)),
        "caught_all_4_wrong": len(missed_wrong) == 0 and len(human_wrong) == 4,
        "caught_wrong": caught_wrong,
        "missed_wrong": missed_wrong,
        "also_rejected_partial": extra_reject_on_partial,
        "notes11_verdict_counts_human": analysis.get("notes11_verdict_counts"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", type=Path, default=P.NOTES_POOL80)
    ap.add_argument("--accepted", type=Path, default=P.NOTES_ACCEPTED11)
    ap.add_argument("--outdir", type=Path, default=P.GATE_DIR)
    args = ap.parse_args()
    args.outdir.mkdir(parents=True, exist_ok=True)

    terminology = _load_json(P.TERMINOLOGY)
    definitions = _load_json(P.DEFINITIONS)
    train_ids = {
        l.strip()
        for l in open(P.TRAIN_SPLIT, encoding="utf-8")
        if l.strip() and not l.startswith("study")
    }
    tb_stats = recompute_train_tb_stats(train_ids)
    (args.outdir / "tb_train_recompute.json").write_text(
        json.dumps(tb_stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    pool_blob = _load_json(args.pool)
    pool_notes = pool_blob["notes"] if isinstance(pool_blob, dict) else pool_blob
    acc_blob = _load_json(args.accepted)
    acc_notes = acc_blob["notes"] if isinstance(acc_blob, dict) else acc_blob

    gated_pool, rep_pool = apply_gate_to_pool(pool_notes, terminology, definitions, tb_stats)
    gated_acc, rep_acc = apply_gate_to_pool(acc_notes, terminology, definitions, tb_stats)

    analysis = _load_json(P.ANALYSIS_JSON)
    cmp11 = compare_with_human_audit(rep_acc, analysis)

    def summarize(reps, label):
        return {
            "label": label,
            "n": len(reps),
            "n_pass": sum(1 for r in reps if r["pass"]),
            "n_reject": sum(1 for r in reps if not r["pass"]),
            "reject_ids": [r["note_id"] for r in reps if not r["pass"]],
            "reject_by_check": dict(
                collections.Counter(
                    c["check"]
                    for r in reps
                    if not r["pass"]
                    for c in r["checks"]
                    if not c["pass"]
                )
            ),
        }

    summary = {
        "tb_recompute": {
            "reads_P1_n": tb_stats["reads_gold"]["P1"]["n"],
            "reads_P1_median": tb_stats["reads_gold"]["P1"]["median"],
            "reads_P2_n": tb_stats["reads_gold"]["P2"]["n"],
            "reads_P2_median": tb_stats["reads_gold"]["P2"]["median"],
            "smrn_P1_n": tb_stats["smrn_candidates_aggregated"]["P1"]["n"],
            "smrn_P1_median": tb_stats["smrn_candidates_aggregated"]["P1"]["median"],
            "smrn_P2_n": tb_stats["smrn_candidates_aggregated"]["P2"]["n"],
            "smrn_P2_median": tb_stats["smrn_candidates_aggregated"]["P2"]["median"],
            "handover_said": "P1 中位 reads≈80（18 条）、P2 中位 5（38 条）",
            "diff_vs_handover": {
                "reads_P1_median": tb_stats["reads_gold"]["P1"]["median"],
                "reads_P2_n_vs_38": tb_stats["reads_gold"]["P2"]["n"] - 38,
            },
        },
        "pool80": summarize(rep_pool, "phase2_notes_final_80"),
        "accepted11": summarize(rep_acc, "notes_for_test_11"),
        "vs_human_audit": cmp11,
        "force_accept_cancelled": True,
        "topup_by_support_cancelled": True,
        "api_calls": 0,
    }

    (args.outdir / "gate_pool80.json").write_text(
        json.dumps({"notes": gated_pool, "reports": rep_pool, "summary": summary["pool80"]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (args.outdir / "gate_accepted11.json").write_text(
        json.dumps({"notes": gated_acc, "reports": rep_acc, "summary": summary["accepted11"]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    # 门禁后仍可采纳的集合（通过 gate 且 status 以 accepted 开头）
    still = [
        n
        for n in gated_acc
        if (n.get("decision_rule") or {}).get("status") not in ("rejected_by_fact_gate",)
        and str((n.get("decision_rule") or {}).get("status") or "").startswith("accepted")
    ]
    (args.outdir / "notes_after_gate.json").write_text(
        json.dumps({"n_notes": len(still), "notes": still}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (args.outdir / "gate_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
