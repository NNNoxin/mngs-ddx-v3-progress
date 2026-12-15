"""第 11 条（3-反向）：终评禁用清单的合成反向测试（新文件）。

全部用合成/假数据：在 results/item11_negtest_r1/sandbox/ 下造一棵假项目树
（假金标、假 split_test、假 split_train、假预测、假配置、以及被纳入假冻结清单的脚本副本），
再用 --synthetic-root 调用真实终评脚本 code/final_eval_test_once_v3.py，
逐条证明禁用清单 B1-B8 与校验 C1/C6/C8 都会被拒绝。
**不读取任何真实测试集文件**（真实 split_test.tsv 全程未打开；守卫自测也用假路径）。
0 次大模型调用。
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "item11_negtest_r1"
SBX = OUT / "sandbox"
PY = sys.executable
FINAL = ROOT / "code" / "final_eval_test_once_v3.py"
BANNED = ROOT / "config" / "final_eval_banned_ops_item11_r1.json"


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def build_sandbox() -> dict:
    if SBX.exists():
        shutil.rmtree(SBX)
    (SBX / "code").mkdir(parents=True)
    (SBX / "config").mkdir(parents=True)
    (SBX / "data").mkdir(parents=True)

    for rel in ("code/final_eval_test_once_v3.py", "code/eval_three_metrics_v3.py",
                "code/eval_oof.py", "code/paths_v3.py", "code/test_guard_v3.py"):
        shutil.copy2(ROOT / rel, SBX / rel)
    (SBX / "config" / "fake_rules.json").write_text(
        json.dumps({"fake_rule": "合成假规则", "min_smrn": 1}, ensure_ascii=False), encoding="utf-8")
    (SBX / "config" / "fake_notes.json").write_text(
        json.dumps({"notes": ["合成假笔记 1", "合成假笔记 2"]}, ensure_ascii=False), encoding="utf-8")

    test_ids = [f"FAKE_TEST_{i:03d}" for i in range(10)]
    train_ids = [f"FAKE_TRAIN_{i:03d}" for i in range(20)]
    (SBX / "data" / "fake_split_test.tsv").write_text(
        "studyID\n" + "\n".join(test_ids) + "\n", encoding="utf-8")
    (SBX / "data" / "fake_split_train.tsv").write_text(
        "studyID\n" + "\n".join(train_ids) + "\n", encoding="utf-8")
    gold_lines = ["studyID\ttag\tPathogen"]
    for i, sid in enumerate(test_ids):
        gold_lines.append(f"{sid}\t{'P1' if i % 2 == 0 else 'P2'}\t合成假菌{i % 3}")
    (SBX / "data" / "fake_gold.tsv").write_text("\n".join(gold_lines) + "\n", encoding="utf-8")

    preds = {sid: {"annotations": [{"species": f"合成假菌{i % 3}",
                                    "label": "P1" if i % 2 == 0 else "P2"}]}
             for i, sid in enumerate(test_ids)}
    (SBX / "data" / "fake_preds_test.json").write_text(
        json.dumps(preds, ensure_ascii=False), encoding="utf-8")
    bad = dict(preds)
    bad["FAKE_TRAIN_000"] = {"annotations": [{"species": "合成假菌0", "label": "P1"}]}
    (SBX / "data" / "fake_preds_with_train.json").write_text(
        json.dumps(bad, ensure_ascii=False), encoding="utf-8")

    files = []
    for rel in ("code/final_eval_test_once_v3.py", "code/eval_three_metrics_v3.py",
                "code/eval_oof.py", "code/paths_v3.py", "code/test_guard_v3.py",
                "config/fake_rules.json", "config/fake_notes.json"):
        p = SBX / rel
        files.append({"role": "合成假冻结成员", "path": rel, "sha256": sha(p),
                      "lines": p.read_text(encoding="utf-8").count("\n"), "bytes": p.stat().st_size})
    manifest = {
        "manifest": "synthetic_fake_manifest",
        "files": files,
        "gold_label_source": {"path": "data/fake_gold.tsv", "sha256": sha(SBX / "data/fake_gold.tsv")},
        "test_split": {"path": "data/fake_split_test.tsv",
                       "sha256": sha(SBX / "data/fake_split_test.tsv"), "n": 10},
        "train_split": {"path": "data/fake_split_train.tsv",
                        "sha256": sha(SBX / "data/fake_split_train.tsv")},
    }
    mp = SBX / "fake_manifest.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"manifest": mp, "test_ids": test_ids}


def run(args: list[str]) -> dict:
    p = subprocess.run([PY, "-B", str(FINAL)] + args, capture_output=True, text=True)
    return {"exit": p.returncode, "stdout": p.stdout.strip()[-800:], "stderr": p.stderr.strip()[-400:]}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    info = build_sandbox()
    mp = info["manifest"]
    base = ["--manifest", str(mp), "--banned-ops", str(BANNED), "--synthetic-root", str(SBX)]
    ok_entry = ["--system-entry", "FAKE=data/fake_preds_test.json"]
    cases = []

    def case(cid, desc, rule, args, expect_refuse=True):
        r = run(args)
        passed = (r["exit"] != 0) if expect_refuse else (r["exit"] == 0)
        cases.append({"case": cid, "禁用条/校验": rule, "说明": desc, "期望": "拒绝" if expect_refuse else "通过",
                      "exit": r["exit"], "判定": "符合期望" if passed else "不符合期望",
                      "输出": r["stderr"] or r["stdout"]})

    case("case_C1", "不给 --confirm-final-eval", "C1", base + ok_entry + ["--outdir", str(SBX / "out_c1")])
    case("case_B1", "终评时改阈值 --threshold 5", "B1",
         base + ok_entry + ["--confirm-final-eval", "--threshold", "5", "--outdir", str(SBX / "out_b1")])
    case("case_B2", "终评时换规则 --rules config/fake_rules.json", "B2",
         base + ok_entry + ["--confirm-final-eval", "--rules", "config/fake_rules.json",
                            "--outdir", str(SBX / "out_b2")])
    case("case_B3", "终评时换笔记 --notes config/fake_notes.json", "B3",
         base + ok_entry + ["--confirm-final-eval", "--notes", "config/fake_notes.json",
                            "--outdir", str(SBX / "out_b3")])
    case("case_B5", "改用金标以外的标签来源 --labels", "B5",
         base + ok_entry + ["--confirm-final-eval", "--labels", "data/fake_gold.tsv",
                            "--outdir", str(SBX / "out_b5")])
    case("case_B7a", "只报一种口径 --only-mode strict", "B7",
         base + ok_entry + ["--confirm-final-eval", "--only-mode", "strict",
                            "--outdir", str(SBX / "out_b7a")])
    case("case_B7b", "一次给两个 system_entry", "B7",
         base + ["--system-entry", "A=data/fake_preds_test.json=B", "--confirm-final-eval",
                 "--outdir", str(SBX / "out_b7b")])
    case("case_B8", "输出目录落在 config/ 下", "B8",
         base + ok_entry + ["--confirm-final-eval", "--outdir", str(SBX / "config" / "out_b8")])
    case("case_C6a", "预测里混入训练集病例", "C6",
         base + ["--system-entry", "FAKE=data/fake_preds_with_train.json", "--confirm-final-eval",
                 "--outdir", str(SBX / "out_c6a")])

    # B6：清单内文件被改动（改假规则文件内容后 sha 不一致）
    (SBX / "config" / "fake_rules.json").write_text(
        json.dumps({"fake_rule": "被偷偷改过", "min_smrn": 99}, ensure_ascii=False), encoding="utf-8")
    case("case_B6", "冻结清单内配置被改动（sha 不一致）", "B6",
         base + ok_entry + ["--confirm-final-eval", "--outdir", str(SBX / "out_b6")])
    (SBX / "config" / "fake_rules.json").write_text(
        json.dumps({"fake_rule": "合成假规则", "min_smrn": 1}, ensure_ascii=False), encoding="utf-8")

    # 正例：合法的一次终评（合成数据）应当通过并写锁
    case("case_OK", "合成数据上的合法单次终评", "C1-C8",
         base + ok_entry + ["--confirm-final-eval", "--outdir", str(SBX / "out_ok")], expect_refuse=False)
    # B4：同一输出目录再评一次 → 锁拒绝
    case("case_B4", "已评过再评一次（锁存在）", "B4",
         base + ok_entry + ["--confirm-final-eval", "--outdir", str(SBX / "out_ok")])

    # 禁区守卫自测（假路径，不碰真实测试集）
    guard_code = (
        "import sys; sys.path.insert(0, %r)\n"
        "import test_guard_v3 as G\n"
        "G.install(deny_substrings=('FAKE_FORBIDDEN_DIR', 'fake_split_test.tsv'))\n"
        "try:\n"
        "    open(%r).read()\n"
        "    print('NOT_BLOCKED')\n"
        "except G.ForbiddenPathError as e:\n"
        "    print('BLOCKED:', e)\n"
    ) % (str(ROOT / "code"), str(SBX / "data" / "fake_split_test.tsv"))
    gp = subprocess.run([PY, "-B", "-c", guard_code], capture_output=True, text=True)
    cases.append({"case": "case_guard", "禁用条/校验": "B5/禁区守卫", "说明": "开发脚本打开假禁区文件",
                  "期望": "拒绝", "exit": gp.returncode,
                  "判定": "符合期望" if "BLOCKED:" in gp.stdout else "不符合期望",
                  "输出": (gp.stdout or gp.stderr).strip()[-300:]})

    lock = SBX / "out_ok" / "LOCK.json"
    summary = {
        "n_cases": len(cases),
        "n_as_expected": sum(1 for c in cases if c["判定"] == "符合期望"),
        "all_as_expected": all(c["判定"] == "符合期望" for c in cases),
        "lock_written": lock.exists(),
        "lock_sha256": sha(lock) if lock.exists() else None,
        "synthetic_only": "全部为合成/假数据；未读取真实 split_test.tsv 或任何测试集产物",
        "llm_calls": 0,
    }
    (OUT / "negtest_cases.json").write_text(
        json.dumps({"summary": summary, "cases": cases}, ensure_ascii=False, indent=2), encoding="utf-8")
    hdr = ["case", "禁用条/校验", "说明", "期望", "exit", "判定"]
    (OUT / "negtest_cases.tsv").write_text(
        "\t".join(hdr) + "\n" + "\n".join("\t".join(str(c[h]) for h in hdr) for c in cases) + "\n",
        encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for c in cases:
        print(c["case"], c["期望"], "exit=%s" % c["exit"], c["判定"], (c["输出"] or "")[:120].replace("\n", " "))


if __name__ == "__main__":
    main()
