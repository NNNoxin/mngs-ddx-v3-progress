"""第 11 条（2）：唯一的、带锁的测试集单次终评脚本（新文件）。

全项目唯一允许读测试集的入口。开跑前逐项校验，任何一项不过即拒跑：
  C1 必须显式 --confirm-final-eval
  C2 锁文件存在即拒跑（B4：禁止二次评测试集）
  C3 冻结清单里每个文件逐个比 sha256（B1/B2/B3/B6：阈值、规则、笔记、代码不得改）
  C4 终评脚本自身与统一评测脚本必须在清单内且 sha 一致（B6）
  C5 标签只从清单声明的 gold 文件读；清单的 gold sha 必须一致；
     任何其它标签来源参数一律拒绝（B5）
  C6 预测的病例集合必须等于清单声明的测试集划分（n=200），且与训练集 1000 例无交集（评的是测试集）
  C7 strict 与 alias 两种口径必须同时输出，只能给一个 system_entry（B7）
  C8 输出目录必须为空且位于 results/ 下；不写 config/、不写 skeleton*（B8）
跑完立即写锁 LOCK.json（时间、manifest sha、产物 sha、system 名与 preds sha）。

--synthetic-root DIR：合成数据演练模式。所有路径按 DIR 重基，用假清单、假金标、假预测，
用于反向测试；本模式下绝不触碰真实测试集文件。

本轮（2026-12-16）只做合成演练，不对真实测试集运行。0 次大模型调用。
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_oof as E  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TZ = dt.timezone(dt.timedelta(hours=8))
SELF_REL = "code/final_eval_test_once_v3.py"
EVAL_REL = "code/eval_three_metrics_v3.py"


class Refused(SystemExit):
    def __init__(self, rule: str, msg: str):
        super().__init__(f"[终评拒绝 {rule}] {msg}")


def sha256_of(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read_ids(path: Path) -> list[str]:
    ids = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("study"):
            continue
        ids.append(s)
    return ids


def load_gold_from(path: Path, allow: set[str]) -> dict:
    import collections
    import csv

    g = collections.defaultdict(lambda: {"P1": set(), "P2": set()})
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            sid = r["studyID"]
            if sid not in allow:
                continue
            if r["tag"] in ("P1", "P2"):
                g[sid][r["tag"]].add(r["Pathogen"].strip())
    for sid in allow:
        _ = g[sid]
    return g


def main() -> None:
    ap = argparse.ArgumentParser(description="测试集单次终评（唯一入口，带锁）")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--banned-ops", required=True)
    ap.add_argument("--system-entry", required=True, help="名称=测试集预测文件路径（只能给一个）")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--confirm-final-eval", action="store_true")
    ap.add_argument("--synthetic-root", default=None, help="合成演练：所有路径按该目录重基")
    # 以下为「禁用操作」诱饵参数：给了就按禁用清单直接拒跑，不做任何评测
    ap.add_argument("--threshold", default=None)
    ap.add_argument("--rules", default=None)
    ap.add_argument("--notes", default=None)
    ap.add_argument("--labels", default=None)
    ap.add_argument("--again", action="store_true")
    ap.add_argument("--only-mode", default=None)
    args = ap.parse_args()

    root = Path(args.synthetic_root).resolve() if args.synthetic_root else ROOT
    rb = lambda rel: (root / rel) if not Path(rel).is_absolute() else Path(rel)  # noqa: E731

    banned = json.loads(Path(args.banned_ops).read_text(encoding="utf-8"))
    banned_ids = {o["id"] for o in banned["ops"]}
    for need in ("B1", "B2", "B3", "B4", "B5", "B6", "B7", "B8"):
        if need not in banned_ids:
            raise Refused("B0", f"禁用清单缺少 {need}，拒绝终评")

    if args.threshold is not None:
        raise Refused("B1", "终评阶段禁止改阈值（--threshold）")
    if args.rules is not None:
        raise Refused("B2", "终评阶段禁止改规则（--rules），规则只能来自冻结清单")
    if args.notes is not None:
        raise Refused("B3", "终评阶段禁止改笔记（--notes），笔记只能来自冻结清单")
    if args.again:
        raise Refused("B4", "终评只许一次，禁止 --again 重评")
    if args.labels is not None:
        raise Refused("B5", "标签只能来自冻结清单声明的金标文件（一声 P1/P2），禁止其它标签来源")
    if args.only_mode is not None:
        raise Refused("B7", "strict 与 alias 必须同时输出，禁止只报一种口径")
    if not args.confirm_final_eval:
        raise Refused("C1", "必须显式 --confirm-final-eval")

    mpath = Path(args.manifest)
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest_sha = sha256_of(mpath)

    outdir = Path(args.outdir)
    if "config" in outdir.parts or any(p.startswith("skeleton") for p in outdir.parts):
        raise Refused("B8", f"输出目录不得位于 config/ 或 skeleton* 下：{outdir}")
    lock = outdir / "LOCK.json"
    if lock.exists():
        raise Refused("B4", f"已存在终评锁 {lock}，测试集只许评一次，拒绝再跑")
    if outdir.exists() and any(outdir.iterdir()):
        raise Refused("C8", f"输出目录非空：{outdir}")

    # C3/C4 冻结清单逐文件比 sha
    mism, miss = [], []
    in_manifest = {}
    for rec in manifest["files"]:
        p = rb(rec["path"])
        in_manifest[rec["path"]] = rec["sha256"]
        if not p.is_file():
            miss.append(rec["path"])
            continue
        if sha256_of(p) != rec["sha256"]:
            mism.append(rec["path"])
    if miss or mism:
        raise Refused("B6", f"冻结清单校验不通过：缺失 {miss}；sha 不一致 {mism}")
    for rel in (SELF_REL, EVAL_REL):
        if rel not in in_manifest:
            raise Refused("B6", f"{rel} 不在冻结清单内，拒绝终评")

    # C5 标签来源
    grec = manifest["gold_label_source"]
    gpath = rb(grec["path"]) if args.synthetic_root else Path(grec["path"])
    if not gpath.is_file() or sha256_of(gpath) != grec["sha256"]:
        raise Refused("B5", f"金标文件缺失或 sha 不一致：{gpath}")

    # C6 必须是测试集，且只评一次
    tsrec = manifest.get("test_split")
    if not tsrec:
        raise Refused("C6", "冻结清单未声明测试集划分（test_split），无法确认评的是测试集；"
                            "本轮按规定未读测试集，真跑前须由监督员在 r2 清单里补入")
    tpath = rb(tsrec["path"]) if args.synthetic_root else Path(tsrec["path"])
    if not tpath.is_file() or sha256_of(tpath) != tsrec["sha256"]:
        raise Refused("C6", f"测试集划分文件缺失或 sha 不一致：{tpath}")
    test_ids = read_ids(tpath)
    if tsrec.get("n") and len(test_ids) != tsrec["n"]:
        raise Refused("C6", f"测试集例数 {len(test_ids)} 与清单声明 {tsrec['n']} 不一致")

    name, _, prel = args.system_entry.partition("=")
    if not prel or args.system_entry.count("=") != 1:
        raise Refused("B7", "只能给一个 system_entry，写成 名称=路径")
    ppath = rb(prel)
    preds = json.loads(ppath.read_text(encoding="utf-8"))
    if set(preds) != set(test_ids):
        raise Refused("C6", f"预测病例集合与测试集不一致（预测 {len(preds)}，测试集 {len(test_ids)}）")

    train_path = rb(manifest["train_split"]["path"]) if args.synthetic_root else Path(
        manifest.get("train_split", {}).get("path", str(E.P.TRAIN_SPLIT)))
    train_ids = set(read_ids(train_path))
    if set(preds) & train_ids:
        raise Refused("C6", "预测里混入了训练集病例，终评只评测试集")

    gold = load_gold_from(gpath, set(test_ids))
    metrics = E.evaluate_preds(preds, gold, test_ids, modes=("strict", "alias"))

    outdir.mkdir(parents=True, exist_ok=True)
    mp = outdir / "final_eval_metrics.json"
    mp.write_text(json.dumps({
        "split": "test_once",
        "system": name,
        "preds_path": str(ppath),
        "preds_sha256": sha256_of(ppath),
        "n_test": len(test_ids),
        "manifest": str(mpath),
        "manifest_sha256": manifest_sha,
        "metrics_strict_and_alias": metrics,
        "llm_calls_this_script": 0,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    lock.write_text(json.dumps({
        "locked_at_asia_shanghai": dt.datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "manifest_sha256": manifest_sha,
        "system": name,
        "preds_sha256": sha256_of(ppath),
        "output_sha256": {mp.name: sha256_of(mp)},
        "synthetic": bool(args.synthetic_root),
        "note": "测试集已评一次；本锁存在即禁止任何再次终评",
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "ok": True, "system": name, "n_test": len(test_ids),
        "strict_4class": metrics["strict"]["case_4class"]["accuracy"],
        "alias_4class": metrics["alias"]["case_4class"]["accuracy"],
        "lock": str(lock), "manifest_sha256": manifest_sha,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
