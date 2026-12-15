"""第 11 条（1）：冻结清单生成器（新文件，不覆盖任何已有文件）。

读取 config/freeze_scope_item11_r1.json 声明的成员，对每个文件记录
  相对路径 / 绝对路径 / sha256 / 行数 / 字节数 / mtime(Asia/Shanghai)
目录成员展开为目录下全部文件（排序后逐个记）。
输出 freeze_manifest_<日期时间>.json，并打印清单自身 sha256。

硬约束：只记录 DDx_v3_优化/ 与允许的输入路径；拒绝把 DDx_v2_实验/results、raw_llm、
split_test.tsv 写进清单（禁区）。0 次大模型调用。
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_SUBSTR = ("DDx_v2_实验/results", "DDx_v2_实验/raw_llm", "split_test.tsv")
TZ = dt.timezone(dt.timedelta(hours=8))


def check_allowed(p: Path) -> None:
    s = str(p.resolve())
    for bad in FORBIDDEN_SUBSTR:
        if bad in s:
            raise SystemExit(f"[禁区拒绝] 冻结清单不收录禁区路径：{s}（命中 {bad}）")


def file_record(rel: str, p: Path, role: str) -> dict:
    check_allowed(p)
    b = p.read_bytes()
    try:
        n_lines = b.decode("utf-8").count("\n") + (0 if b.endswith(b"\n") or not b else 1)
    except UnicodeDecodeError:
        n_lines = None
    return {
        "role": role,
        "path": rel,
        "abspath": str(p),
        "sha256": hashlib.sha256(b).hexdigest(),
        "lines": n_lines,
        "bytes": len(b),
        "mtime_asia_shanghai": dt.datetime.fromtimestamp(p.stat().st_mtime, TZ).strftime("%Y-%m-%d %H:%M:%S"),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scope", default="config/freeze_scope_item11_r1.json")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--tag", default="r1")
    args = ap.parse_args()

    scope_path = ROOT / args.scope if not Path(args.scope).is_absolute() else Path(args.scope)
    scope = json.loads(scope_path.read_text(encoding="utf-8"))

    outdir = ROOT / args.outdir if not Path(args.outdir).is_absolute() else Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    records, missing = [], []
    for m in scope["members"]:
        p = ROOT / m["path"]
        if p.is_dir():
            kids = sorted(x for x in p.rglob("*") if x.is_file())
            if not kids:
                missing.append(m["path"])
            for k in kids:
                records.append(file_record(str(k.relative_to(ROOT)), k, m["role"]))
        elif p.is_file():
            records.append(file_record(m["path"], p, m["role"]))
        else:
            missing.append(m["path"])

    gold = Path("/workspace/mngs-takeover/mac_inputs2/mngs1200/sample_results_de_20250720.tsv")
    gold_rec = file_record(str(gold), gold, "金标准标签（唯一标签来源，一声 P1/P2）")

    stamp = dt.datetime.now(TZ).strftime("%Y%m%d_%H%M%S")
    blob = {
        "manifest": f"item11_freeze_manifest_{args.tag}",
        "generated_at_asia_shanghai": dt.datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "scope_file": args.scope,
        "scope_file_sha256": hashlib.sha256(scope_path.read_bytes()).hexdigest(),
        "status": scope.get("status"),
        "gold_label_source": gold_rec,
        "n_files": len(records),
        "files": records,
        "missing": missing,
        "pending_not_frozen": scope.get("pending_not_frozen", []),
        "forbidden_substrings_enforced": list(FORBIDDEN_SUBSTR),
        "llm_calls": 0,
    }
    out = outdir / f"freeze_manifest_{args.tag}_{stamp}.json"
    if out.exists():
        raise SystemExit(f"[拒绝覆盖] {out}")
    txt = json.dumps(blob, ensure_ascii=False, indent=2)
    out.write_text(txt, encoding="utf-8")
    print(json.dumps({
        "wrote": str(out),
        "manifest_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        "n_files": len(records),
        "missing": missing,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
