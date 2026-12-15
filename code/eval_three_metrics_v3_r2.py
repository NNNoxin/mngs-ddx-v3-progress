"""第 10 条 r2：统一评估脚本（新文件；r1 的 eval_three_metrics_v3.py 原样保留不改）。

相对 r1 的改动（监督员第 10 条待办 + 硬伤 2）：
1. 先校验、校验通过再建输出目录：r1 在 L113-118 先 mkdir 再加载/校验预测，校验失败会留下空目录（r1 的 case1-4 留下 4 个空目录，不删、已记录）。
   r2 把「预测加载、病例集合校验、全部指标与配对检验计算」都做完后才 mkdir 并写文件。
2. 开头第一条可执行语句装守卫（test_guard_v3_r2，profile=strict）：开发阶段读终评产物、测试集划分、v2 结果/原始输出一律抛错。
指标口径与计算代码与 r1 完全相同（对 r1 的逐行 diff 见 results/item10_unified_eval_r2_build/diff_vs_r1_final.diff）。

---- 以下为 r1 原文档 ----
第 10 条：统一评估脚本（新文件，不覆盖任何已有文件）。

同时输出【严格口径 strict】与【别名口径 alias】，按折分别给数（all / fold0 / fold1），
并对每个方案输出三组指标：
  (1) 病例级 4 类准确率（报告模式 P1_only / P2_only / P1+P2 / negative；multi_P1 计入 P1_only）
  (2) 整份菌名一致 exact（P1 集合与 P2 集合都完全一致）
  (3) 条目级 P1/P2 召回、精确率、F1

口径定义（与 code/eval_oof.py 第 125-237 行 evaluate_preds 完全一致，本脚本只做调度、分折与落盘）：
- 严格口径 strict：菌名按原始字符串逐字比对，不做任何别名归一。
- 别名口径 alias：菌名先过 v2 ontology.canonicalize(expand_aliases())，同义写法归一后再比对。
- 条目级：同一病例内 P2 集合先减去 P1 集合（预测侧），避免同名重复计数；
  P1 召回分母=金标 P1 条数，P1 精确率分母=预测 P1 条数；P2 同理；F1=2PR/(P+R)。
- 折号：用 eval_oof.stratified_folds(ids, pattern_of_detail, n_folds=2, seed=42) 重建，
  与 v2 phase1 的折划分一致（eval_oof.verify_v2_folds 已核对 fold0=501 / fold1=499）。

硬约束：
- 只评训练集折外；预测病例集合必须等于 split_train.tsv 的 1000 例，否则直接拒跑。
- 代码级拒绝读取 DDx_v2_实验/results/、DDx_v2_实验/raw_llm/、split_test.tsv（测试集禁区）。
- 0 次大模型调用。
"""
import test_guard_v3_r2 as _guard; _guard.install(profile="strict")
# r2 守卫版：原件 eval_three_metrics_v3.py 保留不改。

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_oof as E  # noqa: E402
import paths_v3 as P  # noqa: E402

FORBIDDEN_SUBSTR = (
    "DDx_v2_实验/results",
    "DDx_v2_实验/raw_llm",
    "split_test.tsv",
)


def assert_allowed(path: Path) -> Path:
    s = str(Path(path).resolve())
    for bad in FORBIDDEN_SUBSTR:
        if bad in s:
            raise SystemExit(f"[禁区拒绝] 该路径属于测试集/ v2 结果禁区，拒绝读取：{s}（命中 {bad}）")
    return Path(path)


def sha256_of(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def exact_binom_two_sided(b: int, c: int) -> float | None:
    """McNemar 精确检验（二项，p=0.5）；b+c=0 时返回 None。"""
    n = b + c
    if n == 0:
        return None
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def load_preds(path: Path) -> dict:
    assert_allowed(path)
    return json.loads(Path(path).read_text(encoding="utf-8"))


def case_correct_map(preds: dict, gold: dict, ids: list[str], mode: str) -> dict:
    """逐例 4 类是否正确 + exact 是否正确（用于逐例表与配对检验）。"""
    from ontology import canonicalize, expand_aliases  # noqa: F401

    alias = expand_aliases()
    out = {}
    for sid in ids:
        g1 = E.map_set(gold[sid]["P1"], alias, mode)
        g2 = E.map_set(gold[sid]["P2"], alias, mode)
        p1, p2 = E.pred_sets(preds[sid])
        p1 = E.map_set(p1, alias, mode)
        p2 = E.map_set(p2, alias, mode) - p1
        g4, p4 = E.four_class(g1, g2), E.four_class(p1, p2)
        out[sid] = {
            "gold_4": g4,
            "pred_4": p4,
            "four_ok": int(g4 == p4),
            "exact_ok": int(g1 == p1 and g2 == p2),
            "gold_P1": "|".join(sorted(g1)),
            "gold_P2": "|".join(sorted(g2)),
            "pred_P1": "|".join(sorted(p1)),
            "pred_P2": "|".join(sorted(p2)),
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="第10条 统一评估（strict+alias，分折）")
    ap.add_argument("--preds", action="append", required=True,
                    help="名称=路径，可重复；路径相对 DDx_v3_优化/ 或绝对路径")
    ap.add_argument("--baseline", default="E1", help="配对比较的基准方案名")
    ap.add_argument("--outdir", required=True, help="输出目录（相对 DDx_v3_优化/ 或绝对），已存在则拒跑")
    args = ap.parse_args()

    root = Path(__file__).resolve().parents[1]
    outdir = Path(args.outdir)
    if not outdir.is_absolute():
        outdir = root / outdir
    if outdir.exists():
        raise SystemExit(f"[拒绝覆盖] 输出目录已存在：{outdir}")

    train_ids = E.read_train_ids()
    gold = E.load_gold(train_ids)
    pat = {s: E.pattern_of_detail(gold[s]["P1"], gold[s]["P2"]) for s in train_ids}
    folds = E.stratified_folds(train_ids, pat, n_folds=2, seed=42)
    fold_of = {}
    for k, f in enumerate(folds):
        for sid in f:
            fold_of[sid] = f"fold{k}"
    groups = [("all", train_ids), ("fold0", folds[0]), ("fold1", folds[1])]

    systems = {}
    for spec in args.preds:
        name, _, rel = spec.partition("=")
        if not rel:
            raise SystemExit(f"--preds 需写成 名称=路径，收到：{spec}")
        p = Path(rel)
        if not p.is_absolute():
            p = root / rel
        pr = load_preds(p)
        if set(pr) != set(train_ids):
            raise SystemExit(
                f"[折外校验失败] {name}: 预测病例集合与训练集 1000 例不一致 "
                f"(预测 {len(pr)}，多出 {len(set(pr) - set(train_ids))}，缺 {len(set(train_ids) - set(pr))})"
            )
        systems[name] = {"path": str(p), "sha256": sha256_of(p), "preds": pr}

    rows = []
    metrics_json = {}
    for name, info in systems.items():
        metrics_json[name] = {"path": info["path"], "sha256": info["sha256"], "metrics": {}}
        for mode in ("strict", "alias"):
            for gname, ids in groups:
                m = E.evaluate_preds(info["preds"], gold, ids, modes=(mode,))[mode]
                it = m["item"]
                row = {
                    "system": name,
                    "mode": mode,
                    "fold": gname,
                    "n": m["n_cases"],
                    "case_4class": m["case_4class"]["accuracy"],
                    "case_4class_acc": round(m["case_4class"]["accuracy_num"], 4),
                    "macro_f1_4class": round(m["case_4class"]["macro_f1_4class"], 4),
                    "exact": m["exact_report"]["accuracy"],
                    "exact_acc": round(m["exact_report"]["accuracy_num"], 4),
                    "P1_recall": it["P1_recall"],
                    "P1_precision": it["P1_precision"],
                    "P1_f1": round(it["P1_f1"], 4) if it["P1_f1"] is not None else "",
                    "P2_recall": it["P2_recall"],
                    "P2_precision": it["P2_precision"],
                    "P2_f1": round(it["P2_f1"], 4) if it["P2_f1"] is not None else "",
                    "sha256": info["sha256"],
                }
                rows.append(row)
                metrics_json[name]["metrics"][f"{mode}/{gname}"] = m

    # 逐例对错表 + 与基准的配对差（McNemar 精确检验）
    percase = {}
    for name, info in systems.items():
        for mode in ("strict", "alias"):
            percase[(name, mode)] = case_correct_map(info["preds"], gold, train_ids, mode)

    mc_rows = []
    base = args.baseline
    if base in systems:
        for name in systems:
            if name == base:
                continue
            for mode in ("strict", "alias"):
                for gname, ids in groups:
                    for key in ("four_ok", "exact_ok"):
                        b = sum(1 for s in ids if percase[(base, mode)][s][key] == 1
                                and percase[(name, mode)][s][key] == 0)
                        c = sum(1 for s in ids if percase[(base, mode)][s][key] == 0
                                and percase[(name, mode)][s][key] == 1)
                        p = exact_binom_two_sided(b, c)
                        mc_rows.append({
                            "baseline": base, "system": name, "mode": mode, "fold": gname,
                            "metric": key, "base_only_correct": b, "sys_only_correct": c,
                            "net": c - b, "mcnemar_exact_p": "" if p is None else round(p, 6)})
    outdir.mkdir(parents=True)  # r2：全部校验与计算完成后才建输出目录
    hdr = ["system", "mode", "fold", "n", "case_4class", "case_4class_acc", "macro_f1_4class",
           "exact", "exact_acc", "P1_recall", "P1_precision", "P1_f1",
           "P2_recall", "P2_precision", "P2_f1", "sha256"]
    (outdir / "metrics_strict_alias_by_fold.tsv").write_text(
        "\t".join(hdr) + "\n" + "\n".join("\t".join(str(r[h]) for h in hdr) for r in rows) + "\n",
        encoding="utf-8")

    pc_hdr = ["id", "fold", "system", "mode", "gold_4", "pred_4", "four_ok", "exact_ok",
              "gold_P1", "gold_P2", "pred_P1", "pred_P2"]
    lines = ["\t".join(pc_hdr)]
    for (name, mode), d in percase.items():
        for sid in train_ids:
            r = d[sid]
            lines.append("\t".join([sid, fold_of[sid], name, mode] +
                                   [str(r[k]) for k in pc_hdr[4:]]))
    (outdir / "per_case_all_systems.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")

    mc_hdr = ["baseline", "system", "mode", "fold", "metric", "base_only_correct",
              "sys_only_correct", "net", "mcnemar_exact_p"]
    (outdir / "paired_vs_baseline_mcnemar.tsv").write_text(
        "\t".join(mc_hdr) + "\n" + "\n".join("\t".join(str(r[h]) for h in mc_hdr) for r in mc_rows) + "\n",
        encoding="utf-8")

    summary = {
        "split": "train_oof_only",
        "n_train_cases": len(train_ids),
        "folds": {"fold0": len(folds[0]), "fold1": len(folds[1])},
        "modes": ["strict", "alias"],
        "systems": {k: {"path": v["path"], "sha256": v["sha256"]} for k, v in systems.items()},
        "forbidden_substrings_enforced": list(FORBIDDEN_SUBSTR),
        "llm_calls": 0,
        "note": "未读取、未评测 split_test.tsv；未读取 DDx_v2_实验/results/ 与 raw_llm/",
    }
    (outdir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (outdir / "metrics_full.json").write_text(
        json.dumps(metrics_json, ensure_ascii=False, indent=2), encoding="utf-8")

    for r in rows:
        print("\t".join(str(r[h]) for h in hdr[:-1]))
    print(f"[写出] {outdir}")


if __name__ == "__main__":
    main()
