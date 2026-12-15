"""第 11 条 r2 补充反向测试：绕开「启动扫描」，单独证明 os.open(O_CREAT|O_EXCL) 原子锁本身有效（新文件，合成数据）。

做法：在子进程里把 final_eval_test_once_v3_r2.scan_existing 替换成恒返回 []（模拟「扫描被绕过/并发时两个进程同时通过扫描」），
再调用真实 main()：
  E1 沙盒里预先放一个假锁文件 → main() 必须因 O_EXCL 的 FileExistsError 拒绝（消息含「全局锁 … 已存在」）；
  E2 另一个沙盒，4 个进程同时（扫描都被替换成 []）发起终评 → 恰好 1 个成功，其余 3 个都必须是 O_EXCL 拒绝。
输出 results/item11_negtest_r2/excl_probe_results_r2f.json
"""
import json, os, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "code"
sys.path.insert(0, str(CODE))
import final_eval_negtest_v3_r2 as N  # 复用沙盒构造（只 import，不执行 main）

OUT = ROOT / "results" / "item11_negtest_r2f"
RUNNER = (
    "import sys; sys.path.insert(0, %r); import final_eval_test_once_v3_r2 as F; "
    "F.scan_existing = lambda root: []; sys.argv = ['x'] + %r; F.main()"
)


def run_main(d):
    argv = N.cmd(d)[3:]  # 去掉 [PY, -B, FINAL]
    return subprocess.Popen([sys.executable, "-B", "-c", RUNNER % (str(CODE), argv)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def main():
    res = {}
    d1 = N.sandbox("excl_prelock")
    (d1 / "FINAL_EVAL_LOCK.json").write_text(json.dumps({"state": "started", "note": "合成：预先放置的假锁"}), encoding="utf-8")
    p = run_main(d1); o, e = p.communicate()
    res["E1_prelocked_scan_bypassed"] = {"exit": p.returncode, "stderr原文": e.strip()[-400:],
                                         "判定": "符合期望" if p.returncode != 0 and "全局锁" in e and "已存在" in e and not (d1 / "results" / "final_eval_test_output").exists() else "不符合期望"}
    d2 = N.sandbox("excl_race")
    procs = [run_main(d2) for _ in range(4)]
    outs = [(p.communicate(), p.returncode) for p in procs]
    exits = [rc for _, rc in outs]
    losers = [o[1].strip() for o, rc in outs if rc != 0]
    done = (d2 / "FINAL_EVAL_LOCK_DONE.jsonl").read_text(encoding="utf-8").splitlines() if (d2 / "FINAL_EVAL_LOCK_DONE.jsonl").exists() else []
    res["E2_race_scan_bypassed"] = {"exits": exits, "losers_all_O_EXCL_refusal": all("全局锁" in l and "已存在" in l for l in losers),
                                    "n_losers": len(losers), "done_lines": [json.loads(x)["state"] for x in done],
                                    "loser_stderr_sample": losers[0][-300:] if losers else "",
                                    "判定": "符合期望" if exits.count(0) == 1 and len(losers) == 3 and all("全局锁" in l and "已存在" in l for l in losers) and len(done) == 1 else "不符合期望"}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "excl_probe_results_r2f.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
