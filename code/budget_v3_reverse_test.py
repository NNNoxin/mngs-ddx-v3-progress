"""budget_v3 停止线反向测试（合成数据，零调用，不读任何 v2 results/raw_llm）。"""
import argparse, json, sys, threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import budget_v3 as B  # noqa: E402


def run_until_stop(start, n_requests):
    b = B.BudgetV3(start)
    done = 0
    stop_at = None
    for i in range(n_requests):
        try:
            b.charge(1)
            done += 1
        except B.BudgetStopLine:
            stop_at = i  # 第 i 个合成请求被拒（0 起）
            break
    return b, done, stop_at


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--outdir", type=Path, required=True); a = ap.parse_args()
    if a.outdir.exists():
        raise SystemExit("拒绝覆盖")
    res = {"synthetic": True, "api_calls": 0, "tests": []}
    def t(name, ok, **kw): res["tests"].append({"name": name, "pass": bool(ok), **kw})

    t("常量", B.STOP_LINE == 3320 and B.CALL_BUDGET == 3600 and B.EFFECTIVE_LIMIT == 3320,
      STOP_LINE=B.STOP_LINE, EFFECTIVE_LIMIT=B.EFFECTIVE_LIMIT)
    # 1 从 2515 起，逐次 +1，应在累计 3320 时用满，第 806 次请求被拒
    b, done, stop_at = run_until_stop(2515, 2000)
    t("从2515起逐次计数，停在3320", b.used == 3320 and done == 805 and stop_at == 805, used=b.used, granted=done, first_refused_index=stop_at)
    # 2 边界：3319 时 +1 允许到 3320；3320 时 +1 拒绝
    b2 = B.BudgetV3(3319); ok1 = b2.charge(1) == 3320
    try:
        b2.charge(1); ok2 = False
    except B.BudgetStopLine:
        ok2 = True
    t("边界 3319→3320 允许，3320→3321 拒绝", ok1 and ok2 and b2.used == 3320, used=b2.used)
    # 3 一次请求 +2 越过线也拒绝
    b3 = B.BudgetV3(3319)
    try:
        b3.charge(2); ok3 = False
    except B.BudgetStopLine:
        ok3 = True
    t("3319 时一次 +2 越过 3320 被拒", ok3 and b3.used == 3319)
    # 4 停止线上限低于总上限：即使 CALL_BUDGET 更大也按 3320
    t("有效上限取 min", B.BudgetV3(0, call_budget=9999, stop_line=3320).limit == 3320 and B.BudgetV3(0, call_budget=3000, stop_line=3320).limit == 3000)
    # 5 并发：8 线程各请求 500 次，最终不超过 3320
    b5 = B.BudgetV3(2515); granted = [0]
    lk = threading.Lock()
    def worker():
        for _ in range(500):
            try:
                b5.charge(1)
                with lk: granted[0] += 1
            except B.BudgetStopLine:
                pass
    ths = [threading.Thread(target=worker) for _ in range(8)]
    [x.start() for x in ths]; [x.join() for x in ths]
    t("并发下不越过 3320", b5.used == 3320 and granted[0] == 805, used=b5.used, granted=granted[0])
    # 6 反向：若没有停止线（上限=3600），同样流程会继续到 3600，证明停止确实来自停止线
    b6 = B.BudgetV3(2515, call_budget=3600, stop_line=3600)
    n6 = 0
    for _ in range(2000):
        try:
            b6.charge(1); n6 += 1
        except B.BudgetStopLine:
            break
    t("对照：无停止线时停在 3600", b6.used == 3600 and n6 == 1085, used=b6.used)
    res["all_pass"] = all(x["pass"] for x in res["tests"])
    a.outdir.mkdir(parents=True)
    (a.outdir / "budget_reverse_test.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
