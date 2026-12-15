"""统计骨架 r15（按折拟合）= r14 逻辑 + 防样本内泄漏。

监督员第 5 条打回点：r14 骨架 fills 在训练集 1000 例上一次性算出，C 条件高侧切点（4.5）样本内。
本脚本复用 r14 全部逻辑（含去 CRP、检测前 24h 近窗），只改「拟合集」：
  - 对 fit_fold=k（k=0,1），只用折 k 的病例拟合 fills（金标、候选表、E1 折外错误记录、检验读数全部限制在折 k）；
  - 折 k 拟合出的 fills 只用于评估另一折（1-k）。输出目录 fold{k}/ 即「在折 k 上拟合」，meta.json 写明 apply_fold。
折定义：E1 折外预测文件 phase1/e1_preds_fold0.json（501 例）、e1_preds_fold1.json（499 例）的键，即 eval_oof 的两折。
只读训练集；不读测试集；不调用大模型；不覆盖已有文件。
"""
import sys; sys.dont_write_bytecode = True  # nobyte_r1：先置标志（不碰文件系统），再装守卫；任何 v2 模块都在 install() 之后才被 import
import test_guard_v3_r3_nobyte_r1 as _guard; _guard.install(profile="v2_whitelist")
# r3 白名单守卫版：原件 stats_skeleton_v3_r15_perfold.py 与 r2 守卫版均保留不改；本文件相对原件只多这 2 行并删去 from __future__ import annotations。

import argparse
import collections
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa: E402
import stats_skeleton_v2 as SK2  # noqa: E402
import stats_skeleton_v3_r14 as R14  # noqa: E402
import train_stats_skeleton as TSS  # noqa: E402

FOLD_PATHS = {0: P.PHASE1_E1_FOLD0, 1: P.PHASE1_E1_FOLD1}


def fold_ids(k: int) -> set[str]:
    return set(json.loads(FOLD_PATHS[k].read_text(encoding="utf-8")))


def restrict_td(td, ids: set[str]):
    """把 TrainData 所有数据结构限制到 ids（拟合集），之后任何统计都碰不到另一折。"""
    assert ids <= td.train_ids
    td.train_ids = set(ids)
    td.gold_rows = [r for r in td.gold_rows if r["studyID"] in ids]
    gold = collections.defaultdict(lambda: {"P1": set(), "P2": set()})
    reads = collections.defaultdict(list)
    for r in td.gold_rows:
        if r["tag"] in ("P1", "P2"):
            gold[r["studyID"]][r["tag"]].add(r["Pathogen"].strip())
            try:
                reads[(r["Pathogen"].strip(), r["tag"])].append(float(r["reads"]))
            except (TypeError, ValueError):
                pass
    td.gold, td.gold_reads = gold, reads
    td.case_pattern = {s: TSS.pattern_of(td.gold[s]["P1"], td.gold[s]["P2"]) for s in ids}
    td.cand = {k: v for k, v in td.cand.items() if k[0] in ids}
    ubc = collections.defaultdict(set)
    cbu = collections.defaultdict(set)
    for (s, u) in td.cand:
        ubc[s].add(u)
        cbu[u].add(s)
    td.units_by_case, td.cases_by_unit = ubc, cbu
    td.errors = [e for e in td.errors if e["sid"] in ids]
    eb = collections.defaultdict(list)
    for e in td.errors:
        eb[(e.get("axis"), e.get("pair"))].append(e)
    td.err_by_axis_pair = eb
    return td


def repair_token_fields(n2: dict, orig: dict, log: list):
    """修复 v2 骨架的潜伏问题：error_count 令牌若未绑定（折内漏报/误报计数不等等），
    role_of 返回的 field（如 train.errors.n_miss_real）会覆盖令牌所在文本字段名，导致 r14 process_note 的
    texts[t['field']] KeyError。全 1000 例拟合时不触发。这里按 (start,end,raw) 在原笔记文本里找回真实文本字段；
    找不到或不唯一就 raise，不静默。"""
    texts = dict(SK2.iter_text_fields(orig))
    for t in n2["number_tokens_v2"]:
        if t.get("field") in texts:
            continue
        cands = [f for f, tx in texts.items() if tx[t["start"]:t["end"]] == t["raw"]]
        if len(cands) != 1:
            raise SystemExit(f"无法唯一恢复令牌文本字段: {t.get('field')} raw={t['raw']} cands={cands}")
        log.append({"note_id": orig["note_id"], "bad_field": t["field"], "restored_field": cands[0], "raw": t["raw"]})
        t["field"] = cands[0]


def build(k: int, outdir: Path):
    ids = fold_ids(k)
    td = restrict_td(TSS.TrainData(), ids)
    # 复位 r14 模块级全局状态
    R14.LABV.clear(); R14.LAB_ULN.clear(); R14.LAB_FILTER_STATS.clear(); R14.R14_LOG.clear()
    R14.WINDOW_HOURS = 24.0
    R14.load_labs(td)
    leaked = {s for d in R14.LABV.values() for s in d} - ids
    assert not leaked, "检验读数含拟合集外病例"
    pool = SK2._as_notes(json.loads(P.NOTES_POOL80.read_text(encoding="utf-8")))
    pool = R14.r14_strip_crp(pool)
    acc = SK2._as_notes(json.loads(P.NOTES_ACCEPTED11.read_text(encoding="utf-8")))
    acc_ids = {n["note_id"] for n in acc}
    out, all_recs, all_changes, repairs = [], [], [], []
    import re
    for orig in pool:
        sk = TSS.build_note_skeleton(orig, td)
        sk["fields"] = TSS.flat_fields(sk)
        n2 = SK2.skeletonize_note_v2(orig, sk)
        repair_token_fields(n2, orig, repairs)
        rendered, recs, sides = R14.process_note(n2, orig, td)
        for field in list(rendered):
            rendered[field] = re.sub(r"(\d+(?:\.\d+)?)\s*[-~～]\s*\1\s*倍", r"\1倍", rendered[field])
        rendered, changes = R14.rewrite_tb_rules(orig, rendered, sides, td)
        for c in changes:
            c["note_id"] = orig["note_id"]
        all_changes.extend(changes)
        all_recs.extend(recs)
        out.append({"note_id": orig["note_id"], "axis": orig.get("axis"),
                    "differential_pair": orig.get("differential_pair"),
                    "accepted11": orig["note_id"] in acc_ids,
                    "text_rendered_v2": n2["text_rendered_from_train_skeleton_v2"],
                    "text_rendered_v3": rendered,
                    "direction_rewrites_v3": changes,
                    "fills_v3": recs})
    meta = {
        "fit_fold": k, "fit_n": len(ids), "apply_fold": 1 - k,
        "apply_n": len(fold_ids(1 - k)),
        "note": f"fills 只用折{k}的病例拟合；只能用于评估折{1-k}（渲染笔记文字同理）",
        "lab_window_hours": [-24.0, 0.0],
        "lab_filter_stats": dict(R14.LAB_FILTER_STATS),
        "r14_crp_edits": list(R14.R14_LOG),
        "token_field_repairs": repairs,
        "api_calls": 0, "test_split_read": False,
        "derived_from_code": "stats_skeleton_v3_r14.py（逻辑复用，仅拟合集不同）",
    }
    R14.safe_write(outdir / "notes_pool80_skeleton_v3.json", json.dumps({"n_notes": len(out), "notes": out}, ensure_ascii=False, indent=1))
    R14.safe_write(outdir / "fills_v3.json", json.dumps(all_recs, ensure_ascii=False, indent=1))
    R14.safe_write(outdir / "meta.json", json.dumps(meta, ensure_ascii=False, indent=2))
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, required=True, help="根目录，写 fold0/ 与 fold1/")
    ap.add_argument("--fit-fold", type=int, choices=[0, 1], default=None, help="只算一折；缺省两折都算")
    args = ap.parse_args()
    for k in ([args.fit_fold] if args.fit_fold is not None else [0, 1]):
        m = build(k, args.outdir / f"fold{k}")
        print(json.dumps({"fit_fold": k, "fit_n": m["fit_n"], "apply_fold": m["apply_fold"], "lab": m["lab_filter_stats"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
