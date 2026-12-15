"""逐条比较 r15 按折 fills 与 r14 全训练集 fills 的差异。输出 TSV + JSON 摘要。零调用。
键 = (note_id, field, metric, semantic_role, raw)；比较 action 与 value。
"""
import argparse, collections, json
from pathlib import Path


def key(r):
    return (r["note_id"], r["field"], r.get("metric"), r.get("semantic_role"), r.get("raw"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--r14", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.out.exists():
        raise SystemExit("拒绝覆盖")
    r14 = {key(r): r for r in json.loads((a.r14 / "fills_v3.json").read_text(encoding="utf-8"))}
    rows, summ = [], {}
    for k in (0, 1):
        r15 = {key(r): r for r in json.loads((a.root / f"fold{k}" / "fills_v3.json").read_text(encoding="utf-8"))}
        only14 = set(r14) - set(r15); only15 = set(r15) - set(r14)
        chg = [x for x in r14 if x in r15 and (r14[x].get("value") != r15[x].get("value") or r14[x].get("action") != r15[x].get("action"))]
        same = len(r14) - len(chg) - len(only14)
        summ[f"fit_fold{k}"] = {"r14_n": len(r14), "r15_n": len(r15), "unchanged": same, "changed": len(chg),
                                "only_in_r14": len(only14), "only_in_r15": len(only15),
                                "changed_by_note": dict(collections.Counter(x[0] for x in chg)),
                                "changed_by_metric": dict(collections.Counter(x[2] for x in chg))}
        for x in sorted(chg):
            rows.append((k, "changed", *x[:4], r14[x].get("value"), r14[x].get("action"), r15[x].get("value"), r15[x].get("action")))
        for x in sorted(only14):
            rows.append((k, "only_r14", *x[:4], r14[x].get("value"), r14[x].get("action"), "", ""))
        for x in sorted(only15):
            rows.append((k, "only_r15", *x[:4], "", "", r15[x].get("value"), r15[x].get("action")))
    a.out.mkdir(parents=True)
    with (a.out / "diff_fills_r15_vs_r14.tsv").open("w", encoding="utf-8") as f:
        f.write("fit_fold\tkind\tnote_id\tfield\tmetric\trole\tr14_value\tr14_action\tr15_value\tr15_action\n")
        for r in rows:
            f.write("\t".join("" if v is None else str(v) for v in r) + "\n")
    (a.out / "diff_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summ, ensure_ascii=False, indent=1))
    focus = [r for r in rows if r[2] in ("N-A-a332f78db8", "N-E-case_neg_vs_pos")]
    for r in focus: print(r)


if __name__ == "__main__":
    main()
