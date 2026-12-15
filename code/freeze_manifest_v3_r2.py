"""第 11 条 r2：冻结清单生成器（新文件；r1 的 freeze_manifest_v3.py 保留不改）。

相对 r1 的改动：
1. 测试集划分 split_test.tsv、训练集划分、金标准、E1 phase1 折外预测这四类文件，sha 只从
   v3优化_交接/文件清单_sha256.txt 取（记清单第几行），**不打开原文件**（record 里 opened=false）；例数来自交接文档（记行号）。
2. 其余成员（代码、配置、笔记门禁产物、fills）逐个打开计 sha256/行数/字节/mtime，与 r1 相同。
3. 清单状态仍为候选冻结：第 1 条真跑与第 5 条给/不给对照未完成。
4. 守卫：构建器本身不 import 守卫（需要读 v3优化_交接 清单），但禁区子串仍代码级拒绝收录。
0 次大模型调用。
"""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAKEOVER = Path("/workspace/mngs-takeover")
CHECKLIST = TAKEOVER / "v3优化_交接" / "文件清单_sha256.txt"
HANDOFF = TAKEOVER / "v3优化_交接" / "交接文档_v3优化.md"
FORBIDDEN_OPEN = ("DDx_v2_实验/results", "DDx_v2_实验/raw_llm", "split_test.tsv")
TZ = dt.timezone(dt.timedelta(hours=8))
V2PH = "./new-chat/outputs/coco接管_20261210/DDx_v2_实验/results/phase1/"


def load_checklist():
    d = {}
    for i, ln in enumerate(CHECKLIST.read_text(encoding="utf-8").split("\n"), 1):
        if "  " in ln:
            sha, path = ln.split("  ", 1)
            d.setdefault(path.strip(), (sha.strip(), i))
    return d


def from_checklist(cl, rel, role, **extra):
    if rel not in cl:
        raise SystemExit(f"[清单中找不到] {rel}")
    sha, line = cl[rel]
    return {"role": role, "path": str(TAKEOVER / rel[2:]), "sha256": sha,
            "sha_source": f"v3优化_交接/文件清单_sha256.txt 第 {line} 行", "opened": False, **extra}


def file_record(rel, p, role):
    s = str(p.resolve())
    for bad in FORBIDDEN_OPEN:
        if bad in s:
            raise SystemExit(f"[禁区拒绝] 不打开：{s}（命中 {bad}）")
    b = p.read_bytes()
    try:
        n = b.decode("utf-8").count("\n") + (0 if b.endswith(b"\n") or not b else 1)
    except UnicodeDecodeError:
        n = None
    return {"role": role, "path": rel, "sha256": hashlib.sha256(b).hexdigest(), "lines": n, "bytes": len(b),
            "mtime_asia_shanghai": dt.datetime.fromtimestamp(p.stat().st_mtime, TZ).strftime("%Y-%m-%d %H:%M:%S"),
            "opened": True}


def handoff_line(substr):
    for i, ln in enumerate(HANDOFF.read_text(encoding="utf-8").split("\n"), 1):
        if substr in ln:
            return i
    raise SystemExit(f"[交接文档找不到] {substr}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scope", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--tag", required=True)
    a = ap.parse_args()
    scope_path = ROOT / a.scope
    scope = json.loads(scope_path.read_text(encoding="utf-8"))
    outdir = ROOT / a.outdir
    outdir.mkdir(parents=True, exist_ok=True)

    recs, missing = [], []
    for m in scope["members"]:
        p = ROOT / m["path"]
        if p.is_dir():
            kids = sorted(x for x in p.rglob("*") if x.is_file())
            if not kids:
                missing.append(m["path"])
            for k in kids:
                recs.append(file_record(str(k.relative_to(ROOT)), k, m["role"]))
        elif p.is_file():
            recs.append(file_record(m["path"], p, m["role"]))
        else:
            missing.append(m["path"])

    cl = load_checklist()
    l_split = handoff_line("官方划分 train 1000 / test 200")
    gold = from_checklist(cl, "./mac_inputs2/mngs1200/sample_results_de_20250720.tsv", "金标准（唯一标签来源，一声 P1/P2）")
    test = from_checklist(cl, "./mac_inputs2/mngs1200/split_test.tsv", "测试集划分（终评才读）", n=200,
                          n_source=f"v3优化_交接/交接文档_v3优化.md 第 {l_split} 行『train 1000 / test 200』（清单只有 sha，没有例数）")
    train = from_checklist(cl, "./mac_inputs2/mngs1200/split_train.tsv", "训练集划分", n=1000,
                           n_source=f"v3优化_交接/交接文档_v3优化.md 第 {l_split} 行")
    refs = [from_checklist(cl, V2PH + f"e1_preds_fold{k}.json", f"E1 phase1 折{k}外预测（仅登记；终评不读）",
                           n={0: 501, 1: 499}[k],
                           n_source="results/eval_oof/e1_baseline_2fold.json 的 source.verify.file_fold%d_n（v3 内文件，非禁区）" % k,
                           verified_by_final_script=False) for k in (0, 1)]
    blob = {
        "manifest": f"item11_freeze_manifest_{a.tag}",
        "generated_at_asia_shanghai": dt.datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "status": scope.get("status"),
        "scope_file": a.scope,
        "scope_file_sha256": hashlib.sha256(scope_path.read_bytes()).hexdigest(),
        "checklist_file": {"path": str(CHECKLIST), "sha256": hashlib.sha256(CHECKLIST.read_bytes()).hexdigest()},
        "gold_label_source": gold,
        "test_split": test,
        "train_split": train,
        "reference_from_checklist": refs,
        "n_files": len(recs),
        "files": recs,
        "missing": missing,
        "pending_not_frozen": scope.get("pending_not_frozen", []),
        "llm_calls": 0,
    }
    out = outdir / f"freeze_manifest_{a.tag}_{dt.datetime.now(TZ).strftime('%Y%m%d_%H%M%S')}.json"
    if out.exists():
        raise SystemExit(f"[拒绝覆盖] {out}")
    out.write_text(json.dumps(blob, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"wrote": str(out), "manifest_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
                      "n_files": len(recs), "missing": missing}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
