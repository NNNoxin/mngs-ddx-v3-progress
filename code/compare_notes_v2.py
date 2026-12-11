"""第 3、4 条修正版：笔记层面前后对比（不调用大模型、不读测试集）。

输入：
- results/skeleton_v2_final3/notes_pool80_skeleton_v2.json（第 4 条 v2 输出）
- results/fact_gate/gate_pool80.json（第 3 条 v1）
- results/fact_gate_v2_final3/gate_v2_pool80.json（第 3 条 v2）
输出：results/compare_notes_v2/note_level_before_after.json
"""
from __future__ import annotations
import collections, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P

R = P.RESULTS
OUT = R / "compare_notes_v2" / "note_level_before_after.json"


def lj(p):
    b = json.loads(Path(p).read_text(encoding="utf-8"))
    return b


def main():
    if OUT.exists():
        raise SystemExit(f"拒绝覆盖：{OUT}")
    sk = lj(R / "skeleton_v2_final3" / "notes_pool80_skeleton_v2.json")["notes"]
    g1 = {r["note_id"]: r for r in lj(R / "fact_gate" / "gate_pool80.json")["reports"]}
    g2 = {r["note_id"]: r for r in lj(R / "fact_gate_v2_final3" / "gate_v2_pool80.json")["reports"]}
    acc = lj(P.NOTES_ACCEPTED11)
    acc = acc["notes"] if isinstance(acc, dict) else acc
    acc_ids = {n["note_id"] for n in acc}
    rows = []
    for n in sk:
        nid = n["note_id"]
        toks = n["number_tokens_v2"]
        stat = [t for t in toks if t["category"] == "stat_candidate"]
        removed = [t for t in stat if t["action"] == "remove_unverified"]
        mism = [t for t in stat if t.get("check") == "不一致"]
        bound_ok = [t for t in stat if t.get("check") == "一致"]
        # 渲染后残留：渲染文本正文（去掉程序追加的统计行）中仍存在的、无训练集依据的统计数字
        rend_left = 0
        for f, v in n["text_rendered_from_train_skeleton_v2"].items():
            if not isinstance(v, str):
                continue
            body = v.split("【训练集统计")[0].split("【无可计算骨架")[0]
            for t in removed + mism:
                if t["field"] == f and t["action"] == "remove_unverified":
                    pass
        # 结构化字段（discriminators threshold 等）待核对
        pend = n.get("pending_check_numbers_structured") or []
        r1, r2 = g1.get(nid), g2.get(nid)
        rows.append({
            "note_id": nid, "axis": n.get("axis"), "accepted11": nid in acc_ids,
            "old_status": (n.get("decision_rule") or {}).get("status"),
            "gate_v1_pass": r1["pass"] if r1 else None,
            "gate_v2_pass": r2["pass"] if r2 else None,
            "gate_v2_failed_checks": r2["failed_checks"] if r2 else None,
            "skeleton_computable": bool(n["stats_skeleton_train_v2"].get("computable")),
            "n_stat_numbers_text": len(stat),
            "n_bound_consistent": len(bound_ok),
            "n_bound_mismatch": len(mism),
            "n_removed_unverified": len(removed),
            "n_structured_pending": len(pend),
            "self_written_number_note_orig": bool(removed or mism),
            "direction_fixes": len(n.get("direction_word_fixes") or []),
            "direction_unresolved_rendered": len(n.get("direction_word_unresolved") or []),
        })

    def agg(rs):
        st_old = collections.Counter(r["old_status"] for r in rs)
        st_v1 = collections.Counter(("rejected_by_fact_gate" if r["gate_v1_pass"] is False else r["old_status"]) for r in rs)
        st_v2 = collections.Counter(("rejected_by_fact_gate" if r["gate_v2_pass"] is False else r["old_status"]) for r in rs)
        return {
            "n": len(rs),
            "status_before_gate": dict(st_old),
            "status_after_gate_v1": dict(st_v1),
            "status_after_gate_v2": dict(st_v2),
            "notes_with_self_written_numbers_orig": sum(r["self_written_number_note_orig"] for r in rs),
            "notes_with_bound_mismatch": sum(r["n_bound_mismatch"] > 0 for r in rs),
            "notes_with_removed_unverified": sum(r["n_removed_unverified"] > 0 for r in rs),
            "occurrences_removed_unverified": sum(r["n_removed_unverified"] for r in rs),
            "occurrences_bound_mismatch": sum(r["n_bound_mismatch"] for r in rs),
            "occurrences_bound_consistent": sum(r["n_bound_consistent"] for r in rs),
            "notes_no_computable_skeleton": sum(not r["skeleton_computable"] for r in rs),
            "direction_fixes": sum(r["direction_fixes"] for r in rs),
            "direction_unresolved_in_rendered": sum(r["direction_unresolved_rendered"] for r in rs),
        }
    out = {"pool80": agg(rows), "accepted11": agg([r for r in rows if r["accepted11"]]), "rows": rows,
           "api_calls": 0, "test_split_read": False}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("pool80", "accepted11")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
