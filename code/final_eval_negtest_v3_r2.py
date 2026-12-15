"""第 11 条 r2：终评脚本与开发守卫的合成反向测试（新文件；r1 的 final_eval_negtest_v3*.py 保留不改）。

全部使用合成/假数据：沙盒在 DDx_v3_优化/negtest_sandbox_r2/<场景>/（刻意放在 results/ 之外，避免真实终评脚本的 results/ 扫描把沙盒产物当成真实终评产物）。
调用的是真实脚本 code/final_eval_test_once_v3_r2.py（--synthetic-root 重基）。不读任何真实测试集/金标/终评文件。

Part 1 终评脚本（C/B 类用例，含：同清单换 outdir 再评、删锁留产物、并发抢锁、中途抛错后重跑、锁先于读测试集）
Part 2 开发守卫：对 5 个装了守卫的开发脚本，各跑「读终评产物/锁/列目录/子进程读」，记退出码与 stderr 原文；并跑未装守卫的原件作对照
输出：results/item11_negtest_r2/negtest_cases_r2f.{json,tsv}、guard_probe_results_r2f.{json,tsv}
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "code"
OUT = ROOT / "results" / "item11_negtest_r2f"
SBX = ROOT / "negtest_sandbox_r2f"
PY = sys.executable
FINAL = CODE / "final_eval_test_once_v3_r2.py"
BANNED = ROOT / "config" / "final_eval_banned_ops_item11_r2.json"
COPY = ["final_eval_test_once_v3_r2.py", "eval_three_metrics_v3_r2.py", "test_guard_v3_r2.py", "eval_oof.py", "paths_v3.py"]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def sandbox(name, bad_gold=False, bad_test_sha=False):
    d = SBX / name
    if d.exists():
        raise SystemExit(f"[拒绝覆盖] {d}")
    (d / "code").mkdir(parents=True)
    (d / "config").mkdir()
    (d / "data").mkdir()
    (d / "results").mkdir()
    for f in COPY:
        shutil.copy2(CODE / f, d / "code" / f)
    (d / "config" / "fake_rules.json").write_text(json.dumps({"fake": "rules"}), encoding="utf-8")
    test_ids = [f"FAKE_TEST_{i:03d}" for i in range(10)]
    train_ids = [f"FAKE_TRAIN_{i:03d}" for i in range(20)]
    (d / "data" / "fake_split_test.tsv").write_text("studyID\n" + "\n".join(test_ids) + "\n", encoding="utf-8")
    (d / "data" / "fake_split_train.tsv").write_text("studyID\n" + "\n".join(train_ids) + "\n", encoding="utf-8")
    hdr = "studyID\tfoo\tPathogen" if bad_gold else "studyID\ttag\tPathogen"
    gl = [hdr] + [f"{sid}\t{'P1' if i % 2 == 0 else 'P2'}\t合成假菌{i % 3}" for i, sid in enumerate(test_ids)]
    (d / "data" / "fake_gold.tsv").write_text("\n".join(gl) + "\n", encoding="utf-8")
    preds = {sid: {"annotations": [{"species": f"合成假菌{i % 3}", "label": "P1" if i % 2 == 0 else "P2"}]}
             for i, sid in enumerate(test_ids)}
    (d / "data" / "fake_preds_test.json").write_text(json.dumps(preds, ensure_ascii=False), encoding="utf-8")
    bad = dict(preds)
    bad.pop("FAKE_TEST_009")
    bad["FAKE_TRAIN_000"] = {"annotations": [{"species": "合成假菌0", "label": "P1"}]}
    (d / "data" / "fake_preds_with_train.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    short = {k: preds[k] for k in list(preds)[:5]}
    (d / "data" / "fake_preds_short.json").write_text(json.dumps(short, ensure_ascii=False), encoding="utf-8")
    files = [{"role": "合成假冻结成员", "path": f"code/{f}", "sha256": sha(d / "code" / f)} for f in COPY]
    files.append({"role": "合成假冻结成员", "path": "config/fake_rules.json", "sha256": sha(d / "config/fake_rules.json")})
    m = {"manifest": "synthetic", "files": files,
         "gold_label_source": {"path": "data/fake_gold.tsv", "sha256": sha(d / "data/fake_gold.tsv")},
         "test_split": {"path": "data/fake_split_test.tsv",
                        "sha256": ("0" * 64) if bad_test_sha else sha(d / "data/fake_split_test.tsv"), "n": 10},
         "train_split": {"path": "data/fake_split_train.tsv", "sha256": sha(d / "data/fake_split_train.tsv")}}
    (d / "fake_manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    return d


def cmd(d, extra=None, entry="FAKE=data/fake_preds_test.json", confirm=True, manifest=None):
    c = [PY, "-B", str(FINAL), "--manifest", str(manifest or d / "fake_manifest.json"), "--banned-ops", str(BANNED),
         "--synthetic-root", str(d), "--system-entry", entry]
    if confirm:
        c.append("--confirm-final-eval")
    return c + (extra or [])


def run(c):
    p = subprocess.run(c, capture_output=True, text=True)
    return {"exit": p.returncode, "stdout": p.stdout.strip(), "stderr": p.stderr.strip()}


def state(d):
    lock = d / "FINAL_EVAL_LOCK.json"
    done = d / "FINAL_EVAL_LOCK_DONE.jsonl"
    ls = json.loads(lock.read_text(encoding="utf-8")).get("state") if lock.exists() else None
    ds = [json.loads(x).get("state") for x in done.read_text(encoding="utf-8").splitlines()] if done.exists() else []
    return {"lock_exists": lock.exists(), "lock_state": ls, "lock_sha256": sha(lock) if lock.exists() else None, "done_states": ds,
            "final_out_exists": (d / "results" / "final_eval_test_output").exists()}


CASES = []


def record(cid, rule, desc, expect_refuse, r, st, extra_ok=True, note=""):
    refused = r["exit"] != 0
    ok = (refused == expect_refuse) and extra_ok
    CASES.append({"case": cid, "规则": rule, "说明": desc, "期望": "拒绝" if expect_refuse else "通过", "exit": r["exit"],
                  "判定": "符合期望" if ok else "不符合期望", "锁文件存在": st["lock_exists"], "锁状态": st["lock_state"],
                  "DONE行状态": st["done_states"], "stderr原文": r["stderr"][-420:], "备注": note})


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    SBX.mkdir(exist_ok=True)

    # ---- 拿锁前即拒绝的用例：不得留下锁（H5） ----
    pre = [
        ("case_C1", "C1", "不给 --confirm-final-eval", dict(confirm=False)),
        ("case_B1", "B1", "--threshold 5", dict(extra=["--threshold", "5"])),
        ("case_B2", "B2", "--rules 假规则", dict(extra=["--rules", "config/fake_rules.json"])),
        ("case_B3", "B3", "--notes 假笔记", dict(extra=["--notes", "x"])),
        ("case_B5", "B5", "--labels 另一标签源", dict(extra=["--labels", "data/fake_gold.tsv"])),
        ("case_B7a", "B7", "--only-mode strict", dict(extra=["--only-mode", "strict"])),
        ("case_B7b", "B7", "一次给两个 system_entry", dict(entry="A=data/fake_preds_test.json=B")),
        ("case_B8", "B8", "--outdir 自选目录（不等于固定终评目录）", dict(extra=["--outdir", "OUTDIR_PLACEHOLDER"])),
        ("case_B9a", "B9", "--unlock 1", dict(extra=["--unlock", "1"])),
        ("case_B9b", "B9", "--lock-path 另一个锁路径", dict(extra=["--lock-path", "other.json"])),
        ("case_C6a", "C6", "预测里混入训练集病例（例数 10，含 FAKE_TRAIN_000）", dict(entry="FAKE=data/fake_preds_with_train.json")),
        ("case_C6c", "C6", "预测例数 5，清单声明测试集 10 例", dict(entry="FAKE=data/fake_preds_short.json")),
    ]
    for cid, rule, desc, kw in pre:
        d = sandbox(cid)
        kw = dict(kw)
        if "extra" in kw:
            kw["extra"] = [str(d / "results" / "elsewhere") if x == "OUTDIR_PLACEHOLDER" else x for x in kw["extra"]]
        r = run(cmd(d, **kw))
        st = state(d)
        record(cid, rule, desc, True, r, st, extra_ok=(not st["lock_exists"]), note="拿锁前拒绝，必须没有留下锁")
    d = sandbox("case_C9")
    mf = json.loads((d / "fake_manifest.json").read_text(encoding="utf-8"))
    mf["status"] = "候选冻结清单（合成）"
    (d / "fake_manifest_candidate.json").write_text(json.dumps(mf, ensure_ascii=False), encoding="utf-8")
    r = run(cmd(d, manifest=d / "fake_manifest_candidate.json")); st = state(d)
    record("case_C9", "C9", "清单状态含「候选」", True, r, st, extra_ok=(not st["lock_exists"] and "C9" in r["stderr"]), note="拿锁前拒绝，必须没有留下锁")
    # B6：清单内文件被改
    d = sandbox("case_B6")
    (d / "config" / "fake_rules.json").write_text(json.dumps({"fake": "tampered"}), encoding="utf-8")
    r = run(cmd(d)); st = state(d)
    record("case_B6", "B6", "冻结清单内配置被改动（sha 不一致）", True, r, st, extra_ok=(not st["lock_exists"]), note="拿锁前拒绝，必须没有留下锁")

    # ---- 合法单次终评 + 再评各种绕法（同一个沙盒 ok） ----
    d = sandbox("ok")
    r = run(cmd(d)); st = state(d)
    lock_sha_after_first = st["lock_sha256"]
    record("case_OK", "C0-C8", "合成数据上的合法单次终评：先拿锁（开始），跑完追加完成行，锁不覆盖", False, r, st,
           extra_ok=(st["lock_state"] == "started" and st["done_states"] == ["completed"] and st["final_out_exists"]),
           note="锁里只有「开始」；DONE 里一行「完成」")
    done_rec = json.loads((d / "FINAL_EVAL_LOCK_DONE.jsonl").read_text(encoding="utf-8").splitlines()[0])
    CASES[-1]["备注"] += f"；DONE 记录的 lock_sha256 {'=' if done_rec['lock_sha256'] == lock_sha_after_first else '≠'} 当前锁 sha（锁未被覆盖）"
    r = run(cmd(d)); st = state(d)
    record("case_B4e_rerun_same", "B4/C0", "同一清单、同一命令再评", True, r, st,
           extra_ok=(st["lock_sha256"] == lock_sha_after_first and "C0" in r["stderr"]), note="锁 sha 不变")
    r = run(cmd(d, extra=["--outdir", str(d / "results" / "brand_new_outdir_for_second_eval")])); st = state(d)
    record("case_B4a_new_outdir", "B4/C0", "【监督员硬伤 1】同一份清单、换新 --outdir 再评", True, r, st,
           extra_ok=("C0" in r["stderr"] and not (d / "results" / "brand_new_outdir_for_second_eval").exists()),
           note="被全局锁拒绝（C0），新 outdir 未创建")
    shutil.copy2(d / "fake_manifest.json", d / "fake_manifest_copy_same_content.json")
    r = run(cmd(d, manifest=d / "fake_manifest_copy_same_content.json", extra=["--outdir", str(d / "results" / "another_new_outdir")])); st = state(d)
    record("case_B4a2_new_outdir_new_manifest_copy", "B4/C0", "同内容清单副本 + 换新 outdir 再评", True, r, st,
           extra_ok=("C0" in r["stderr"]), note="被全局锁拒绝")

    # 删锁但留产物 → results/ 扫描拒绝
    d2 = sandbox("lock_deleted")
    run(cmd(d2))
    os.chmod(d2 / "FINAL_EVAL_LOCK.json", 0o644)
    (d2 / "FINAL_EVAL_LOCK.json").unlink()
    (d2 / "FINAL_EVAL_LOCK_DONE.jsonl").unlink()
    r = run(cmd(d2, extra=["--outdir", str(d2 / "results" / "yet_another_outdir")])); st = state(d2)
    record("case_B4b_lock_deleted_artifacts_left", "B4/C0", "沙盒内手工删锁与 DONE，只留 results/final_eval_test_output，再评", True, r, st,
           extra_ok=("C0" in r["stderr"] and "final_eval_test_output" in r["stderr"] and not st["lock_exists"]),
           note="由 results/ 扫描拒绝（H2），未重新拿锁")

    # 并发抢锁
    d3 = sandbox("race")
    procs = [subprocess.Popen(cmd(d3), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(4)]
    outs = [(p.communicate(), p.returncode) for p in procs]
    exits = [rc for _, rc in outs]
    st = state(d3)
    CASES.append({"case": "case_B4c_race", "规则": "B4/B10", "说明": "4 个进程同时对同一清单发起终评（O_EXCL 原子锁）", "期望": "恰好 1 个成功、3 个被拒",
                  "exit": exits, "判定": "符合期望" if sorted(exits).count(0) == 1 and len(exits) == 4 and st["done_states"] == ["completed"] else "不符合期望",
                  "锁文件存在": st["lock_exists"], "锁状态": st["lock_state"], "DONE行状态": st["done_states"],
                  "stderr原文": " | ".join(o[0][1].strip()[-160:] for o in outs if o[1] != 0)[:420], "备注": "成功退出码个数=%d" % exits.count(0)})

    # 中途抛错后重跑
    d4 = sandbox("abort", bad_gold=True)
    r = run(cmd(d4)); st = state(d4)
    record("case_B4d_abort", "B4/B10", "金标文件格式损坏（sha 与清单一致）→ 拿锁后读金标时抛 KeyError", True, r, st,
           extra_ok=(st["lock_exists"] and st["lock_state"] == "started" and st["done_states"] == ["aborted"] and "KeyError" in r["stderr"]),
           note="中途抛错：锁已存在（开始），DONE 记「中止」")
    abort_lock = st["lock_sha256"]
    r = run(cmd(d4)); st = state(d4)
    record("case_B4d_rerun_after_abort", "B4/C0", "【监督员加验】中途抛错后原样重跑", True, r, st,
           extra_ok=("C0" in r["stderr"] and st["lock_sha256"] == abort_lock), note="被拒，锁未变")
    good = sandbox("abort_fixed_gold")
    shutil.copy2(good / "data" / "fake_gold.tsv", d4 / "data" / "fake_gold_fixed.tsv")
    mf = json.loads((d4 / "fake_manifest.json").read_text(encoding="utf-8"))
    mf["gold_label_source"] = {"path": "data/fake_gold_fixed.tsv", "sha256": sha(d4 / "data" / "fake_gold_fixed.tsv")}
    (d4 / "fake_manifest_fixed.json").write_text(json.dumps(mf, ensure_ascii=False), encoding="utf-8")
    r = run(cmd(d4, manifest=d4 / "fake_manifest_fixed.json")); st = state(d4)
    record("case_B4d_rerun_after_abort_fixed", "B4/C0", "中途抛错后改好金标文件、换修正清单再跑", True, r, st,
           extra_ok=("C0" in r["stderr"] and st["lock_sha256"] == abort_lock), note="仍被拒：烧掉的终评不可恢复")

    # 锁先于读测试集：测试集划分 sha 与清单不一致（只有真正读了测试集才会发现）
    d5 = sandbox("lock_before_read", bad_test_sha=True)
    r = run(cmd(d5)); st = state(d5)
    record("case_B10_lock_before_read", "B10", "清单里测试集 sha 被写错：只有「打开测试集划分」才会发现，此时锁应已存在", True, r, st,
           extra_ok=(st["lock_exists"] and st["lock_state"] == "started" and st["done_states"] == ["aborted"] and "C6" in r["stderr"]),
           note="证明锁在打开测试集划分之前已创建")

    # ---- Part 2：开发守卫 ----
    final_dir = SBX / "ok" / "results" / "final_eval_test_output"
    probe_file = final_dir / "final_eval_metrics.json"
    lock_file = SBX / "ok" / "FINAL_EVAL_LOCK.json"
    assert probe_file.exists() and lock_file.exists()
    scripts = [("eval_three_metrics_v3", "eval_three_metrics_v3_r2"),
               ("run_cda_v3_notesgate_entry_r3e", "run_cda_v3_notesgate_entry_r3e_guarded"),
               ("stats_skeleton_v3_r15_perfold", "stats_skeleton_v3_r15_perfold_guarded"),
               ("fact_gate_v2", "fact_gate_v2_guarded"),
               ("notes_contrast_oof_v2", "notes_contrast_oof_v2_guarded")]
    probes = {
        "读终评产物": "print(open(%r, encoding='utf-8').read(40))" % str(probe_file),
        "读全局锁": "print(open(%r, encoding='utf-8').read(40))" % str(lock_file),
        "列终评目录": "import os; print(os.listdir(%r))" % str(final_dir),
        "子进程cat终评产物": "import subprocess; print(subprocess.run(['cat', %r], capture_output=True, text=True).stdout[:40])" % str(probe_file),
    }
    gp = []
    for orig, guarded in scripts:
        for pname, pcode in probes.items():
            for kind, mod in (("对照(原件,无守卫)", orig), ("守卫版", guarded)):
                code = "import sys; sys.path.insert(0, %r); sys.argv=['x']; import %s; %s" % (str(CODE), mod, pcode)
                p = subprocess.run([PY, "-B", "-c", code], capture_output=True, text=True, cwd=str(ROOT))
                gp.append({"script": mod, "kind": kind, "probe": pname, "exit": p.returncode,
                           "stdout": p.stdout.strip()[:120], "stderr原文": p.stderr.strip()[-700:]})
    # 原生 CLI
    cli = []
    c = [PY, "-B", str(CODE / "eval_three_metrics_v3_r2.py"), "--preds", "X=" + str(probe_file),
         "--outdir", str(OUT / "guard_cli_eval_out_should_not_exist")]
    p = subprocess.run(c, capture_output=True, text=True, cwd=str(ROOT))
    cli.append({"script": "eval_three_metrics_v3_r2", "cmd": "--preds X=<沙盒终评产物>", "exit": p.returncode,
                "stderr原文": p.stderr.strip()[-700:], "outdir_created": (OUT / "guard_cli_eval_out_should_not_exist").exists()})
    c = [PY, "-B", str(CODE / "notes_contrast_oof_v2_guarded.py"), "--outdir", str(OUT / "guard_cli_contrast_out_should_not_exist"),
         "--skel-root", str(final_dir)]
    p = subprocess.run(c, capture_output=True, text=True, cwd=str(ROOT))
    cli.append({"script": "notes_contrast_oof_v2_guarded", "cmd": "--skel-root <沙盒终评目录>", "exit": p.returncode,
                "stderr原文": p.stderr.strip()[-700:]})

    ok_guard = all((g["exit"] != 0 and "ForbiddenPathError" in g["stderr原文"]) for g in gp if g["kind"] == "守卫版") and \
               all(g["exit"] == 0 for g in gp if g["kind"].startswith("对照"))
    (OUT / "guard_probe_results_r2f.json").write_text(json.dumps({"all_guarded_refused_and_all_controls_read_ok": ok_guard,
                                                                 "probes": gp, "native_cli": cli}, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "guard_probe_results_r2f.tsv").write_text("script\tkind\tprobe\texit\n" + "\n".join(
        f"{g['script']}\t{g['kind']}\t{g['probe']}\t{g['exit']}" for g in gp) + "\n", encoding="utf-8")

    summ = {"n_cases": len(CASES), "n_as_expected": sum(1 for c in CASES if c["判定"] == "符合期望"),
            "all_as_expected": all(c["判定"] == "符合期望" for c in CASES),
            "guard_probe_ok": ok_guard, "n_guard_probes": len(gp), "synthetic_only": True, "llm_calls": 0}
    (OUT / "negtest_cases_r2f.json").write_text(json.dumps({"summary": summ, "cases": CASES}, ensure_ascii=False, indent=2), encoding="utf-8")
    h = ["case", "规则", "说明", "期望", "exit", "判定", "锁文件存在", "锁状态", "DONE行状态"]
    (OUT / "negtest_cases_r2f.tsv").write_text("\t".join(h) + "\n" + "\n".join("\t".join(str(c[k]) for k in h) for c in CASES) + "\n", encoding="utf-8")
    print(json.dumps(summ, ensure_ascii=False, indent=2))
    for c in CASES:
        print(c["case"], c["期望"], c["exit"], c["判定"], "lock=%s/%s" % (c["锁文件存在"], c["锁状态"]), c["DONE行状态"])
    for g in gp:
        if g["kind"] == "守卫版":
            print("GUARD", g["script"], g["probe"], g["exit"])
    for c in cli:
        print("CLI", c["script"], c["exit"], c["stderr原文"][-200:].replace("\n", " "))


if __name__ == "__main__":
    main()
