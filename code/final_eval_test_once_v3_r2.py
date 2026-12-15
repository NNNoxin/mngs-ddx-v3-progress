"""第 11 条 r2：唯一的、带全局锁的测试集单次终评脚本（新文件；r1 的 final_eval_test_once_v3.py 保留不改，已作废）。

相对 r1 的改动（监督员硬伤 1 + 两条加验）：
H1 全局锁：锁路径固定为 <根>/FINAL_EVAL_LOCK.json，与输出目录无关；输出目录也固定为 <根>/results/final_eval_test_output，
   不允许自选（--outdir 若给出，必须正好是这个固定路径，否则 B8 拒绝）。换新 outdir 再评不可能绕过。
H2 启动即扫描：开跑前扫 <根>/FINAL_EVAL_LOCK*、<根>/results/ 下任何终评产物（名字以 FINAL_EVAL / final_eval_test_output 开头，或叫
   final_eval_metrics.json / LOCK.json；r1 合成沙盒 results/item11_negtest_r1/ 为已知合成产物，唯一豁免），有则拒跑（C0）。
H3 锁要在读测试集之前拿到并且原子创建：os.open(..., O_CREAT|O_EXCL|O_WRONLY)，立刻写「开始」记录并 fsync；
   此后才允许打开测试集划分与金标准。并发时只有一个进程能创建成功，其余 C0 拒绝。
H4 开始/完成分离：锁文件只写一次（「开始」），不再覆盖；跑完把「完成」追加为一行到新文件 FINAL_EVAL_LOCK_DONE.jsonl
   （O_APPEND）；锁之后任何异常（含 SystemExit）追加一行「中止」后重新抛出。锁已创建就不再释放：中途失败后重跑必被 C0 拒绝，
   这是有意的（宁可烧掉一次终评，也不给「看一眼再来」的机会）。
H5 为了不让无关错误烧掉终评，凡不需要读测试集/金标的校验都放在拿锁之前：禁用参数、--confirm-final-eval、冻结清单逐文件 sha、
   预测文件解析、预测例数=清单声明测试集例数、预测与训练集划分无交集。拿锁之后才读：测试集划分（sha、例数、ID 集合）与金标准。
校验清单（任何一项不过即拒跑）：
  C0 已有终评锁/产物（全局，与 outdir 无关）；C1 显式 --confirm-final-eval；C3/C4 冻结清单逐文件 sha（含本脚本、评测脚本、守卫）；
  C5 标签只从清单声明的金标文件读，sha 一致；C6 评的是测试集且与训练集无交集；C7 strict+alias 同出，只许一个 system_entry；
  C8 输出目录固定。
  C9 清单状态含「候选」即拒（本轮 r2 清单仍是候选冻结，因此即使用真实清单也会在读任何文件前被拒）。
--synthetic-root DIR：合成演练，所有路径按 DIR 重基；本轮只做合成演练，不对真实测试集运行。0 次大模型调用。
本脚本不装开发守卫（它必须能写终评目录与锁）；开发脚本的守卫见 test_guard_v3_r2.py。
"""
import argparse
import collections
import csv
import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_oof as E  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TZ = dt.timezone(dt.timedelta(hours=8))
SELF_REL = "code/final_eval_test_once_v3_r2.py"
REQUIRED_IN_MANIFEST = (SELF_REL, "code/eval_three_metrics_v3_r2.py", "code/test_guard_v3_r2.py")
LOCK_NAME = "FINAL_EVAL_LOCK.json"
DONE_NAME = "FINAL_EVAL_LOCK_DONE.jsonl"
OUT_REL = "results/final_eval_test_output"
LEGACY_SYNTHETIC_PREFIX = "results/item11_negtest_r1/"
REQUIRED_BANNED = tuple(f"B{i}" for i in range(1, 12))


class Refused(SystemExit):
    def __init__(self, rule: str, msg: str):
        super().__init__(f"[终评拒绝 {rule}] {msg}")


def now() -> str:
    return dt.datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")


def sha256_of(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read_ids(path: Path) -> list[str]:
    ids = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("study"):
            ids.append(s)
    return ids


def load_gold_from(path: Path, allow: set[str]) -> dict:
    g = collections.defaultdict(lambda: {"P1": set(), "P2": set()})
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            sid = r["studyID"]
            if sid in allow and r["tag"] in ("P1", "P2"):
                g[sid][r["tag"]].add(r["Pathogen"].strip())
    for sid in allow:
        _ = g[sid]
    return g


def scan_existing(root: Path) -> list[str]:
    """H2：扫根目录锁文件与 results/ 下任何终评产物；返回命中的相对路径。"""
    hits = [n for n in (LOCK_NAME, DONE_NAME) if (root / n).exists()]
    res = root / "results"
    if res.is_dir():
        for dirpath, dirnames, filenames in os.walk(res):
            for nm in list(dirnames) + list(filenames):
                p = Path(dirpath) / nm
                rel = p.relative_to(root).as_posix()
                if rel.startswith(LEGACY_SYNTHETIC_PREFIX):
                    continue
                if nm.startswith(("FINAL_EVAL", "final_eval_test_output")) or nm in ("final_eval_metrics.json", "LOCK.json"):
                    hits.append(rel)
    return hits


def append_done(root: Path, rec: dict) -> None:
    fd = os.open(str(root / DONE_NAME), os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o644)
    try:
        os.write(fd, (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)


def main() -> None:
    ap = argparse.ArgumentParser(description="测试集单次终评（唯一入口，全局原子锁）")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--banned-ops", required=True)
    ap.add_argument("--system-entry", required=True, help="名称=测试集预测文件路径（只能给一个）")
    ap.add_argument("--outdir", default=None, help="若给出必须等于固定终评输出目录，否则 B8 拒绝")
    ap.add_argument("--confirm-final-eval", action="store_true")
    ap.add_argument("--synthetic-root", default=None)
    # 禁用操作诱饵参数：给了就按禁用清单拒跑
    for opt in ("--threshold", "--rules", "--notes", "--labels", "--only-mode", "--unlock", "--lock-path"):
        ap.add_argument(opt, default=None)
    ap.add_argument("--again", action="store_true")
    args = ap.parse_args()

    root = Path(args.synthetic_root).resolve() if args.synthetic_root else ROOT
    rb = lambda rel: (root / rel) if not Path(rel).is_absolute() else Path(rel)  # noqa: E731
    lock = root / LOCK_NAME
    fixed_out = root / OUT_REL

    # ---- C0：全局锁与已有产物（与 outdir 无关），最先检查 ----
    hits = scan_existing(root)
    if hits:
        raise Refused("C0", f"已存在终评全局锁或终评产物（与 --outdir 无关），测试集只许评一次，拒绝再跑：{hits[:6]}")

    # ---- 禁用参数（B1-B9） ----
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
    if args.unlock is not None or args.lock_path is not None:
        raise Refused("B9", "锁路径固定且不可选/不可解锁（--unlock/--lock-path）")
    if not args.confirm_final_eval:
        raise Refused("C1", "必须显式 --confirm-final-eval")
    if args.outdir is not None and Path(args.outdir).resolve() != fixed_out.resolve():
        raise Refused("B8", f"终评输出目录固定为 {fixed_out}，不允许自选：{args.outdir}")

    banned = json.loads(Path(args.banned_ops).read_text(encoding="utf-8"))
    banned_ids = {o["id"] for o in banned["ops"]}
    miss_b = [b for b in REQUIRED_BANNED if b not in banned_ids]
    if miss_b:
        raise Refused("B0", f"禁用清单缺少 {miss_b}，拒绝终评")

    # ---- 冻结清单逐文件 sha（不含测试集/金标） ----
    mpath = Path(args.manifest)
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    manifest_sha = sha256_of(mpath)
    if "候选" in str(manifest.get("status", "")):
        raise Refused("C9", "冻结清单状态仍为「候选冻结」，不得用于终评；第 1 条真跑与第 5 条对照完成后须出状态为正式冻结的清单")
    mism, miss, in_manifest = [], [], {}
    for rec in manifest["files"]:
        in_manifest[rec["path"]] = rec["sha256"]
        p = rb(rec["path"])
        if not p.is_file():
            miss.append(rec["path"])
        elif sha256_of(p) != rec["sha256"]:
            mism.append(rec["path"])
    if miss or mism:
        raise Refused("B6", f"冻结清单校验不通过：缺失 {miss}；sha 不一致 {mism}")
    for rel in REQUIRED_IN_MANIFEST:
        if rel not in in_manifest:
            raise Refused("B6", f"{rel} 不在冻结清单内，拒绝终评")

    # ---- 预测文件（不是测试集/金标）校验 ----
    name, _, prel = args.system_entry.partition("=")
    if not prel or args.system_entry.count("=") != 1:
        raise Refused("B7", "只能给一个 system_entry，写成 名称=路径")
    ppath = rb(prel)
    preds = json.loads(ppath.read_text(encoding="utf-8"))
    tsrec, grec, trrec = manifest.get("test_split"), manifest.get("gold_label_source"), manifest.get("train_split")
    if not (tsrec and grec and trrec):
        raise Refused("C6", "冻结清单缺少 test_split / gold_label_source / train_split 声明，无法确认评的是测试集")
    if tsrec.get("n") and len(preds) != tsrec["n"]:
        raise Refused("C6", f"预测例数 {len(preds)} 与清单声明测试集例数 {tsrec['n']} 不一致")
    trpath = rb(trrec["path"]) if args.synthetic_root else Path(trrec["path"])
    if sha256_of(trpath) != trrec["sha256"]:
        raise Refused("C6", f"训练集划分 sha 与清单不一致：{trpath}")
    train_ids = set(read_ids(trpath))
    if set(preds) & train_ids:
        raise Refused("C6", "预测里混入了训练集病例，终评只评测试集")

    # ---- H3：原子拿锁，之后才许读测试集划分与金标 ----
    started = {"state": "started", "started_at_asia_shanghai": now(), "manifest_sha256": manifest_sha,
               "system": name, "preds_sha256": sha256_of(ppath), "pid": os.getpid(),
               "synthetic": bool(args.synthetic_root)}
    try:
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o444)
    except FileExistsError:
        raise Refused("C0", f"全局锁 {lock} 已存在（并发或此前已评过），拒绝")
    try:
        os.write(fd, json.dumps(started, ensure_ascii=False, indent=2).encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)

    try:
        tpath = rb(tsrec["path"]) if args.synthetic_root else Path(tsrec["path"])
        if sha256_of(tpath) != tsrec["sha256"]:
            raise Refused("C6", f"测试集划分文件 sha 与清单不一致：{tpath}")
        test_ids = read_ids(tpath)
        if tsrec.get("n") and len(test_ids) != tsrec["n"]:
            raise Refused("C6", f"测试集例数 {len(test_ids)} 与清单声明 {tsrec['n']} 不一致")
        if set(preds) != set(test_ids):
            raise Refused("C6", f"预测病例集合与测试集不一致（预测 {len(preds)}，测试集 {len(test_ids)}）")
        gpath = rb(grec["path"]) if args.synthetic_root else Path(grec["path"])
        if sha256_of(gpath) != grec["sha256"]:
            raise Refused("B5", f"金标文件 sha 与清单不一致：{gpath}")
        gold = load_gold_from(gpath, set(test_ids))
        metrics = E.evaluate_preds(preds, gold, test_ids, modes=("strict", "alias"))

        fixed_out.mkdir(parents=True, exist_ok=False)
        mp = fixed_out / "final_eval_metrics.json"
        mp.write_text(json.dumps({
            "split": "test_once", "system": name, "preds_path": str(ppath), "preds_sha256": sha256_of(ppath),
            "n_test": len(test_ids), "manifest": str(mpath), "manifest_sha256": manifest_sha,
            "metrics_strict_and_alias": metrics, "llm_calls_this_script": 0}, ensure_ascii=False, indent=2),
            encoding="utf-8")
        append_done(root, {"state": "completed", "completed_at_asia_shanghai": now(), "manifest_sha256": manifest_sha,
                           "system": name, "output_sha256": {mp.name: sha256_of(mp)},
                           "lock_sha256": sha256_of(lock), "synthetic": bool(args.synthetic_root)})
    except BaseException as e:  # 含 SystemExit：锁已拿到，一律记「中止」，锁不释放
        append_done(root, {"state": "aborted", "aborted_at_asia_shanghai": now(), "manifest_sha256": manifest_sha,
                           "system": name, "error_type": type(e).__name__, "error": str(e)[:300],
                           "note": "锁已创建且不释放：重跑必被 C0 拒绝"})
        raise

    print(json.dumps({"ok": True, "system": name, "n_test": len(test_ids),
                      "strict_4class": metrics["strict"]["case_4class"]["accuracy"],
                      "alias_4class": metrics["alias"]["case_4class"]["accuracy"],
                      "lock": str(lock), "manifest_sha256": manifest_sha}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
