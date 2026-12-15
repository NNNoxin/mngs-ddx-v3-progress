"""r3d：两种门禁口径的干跑对比（零调用）。
口径 A（r3b 现状）：白名单 = 门禁 pool80 中 pass==true 的 58 条（去掉医学排除的 N-L）。
口径 B（「门禁通过 6 条」）：白名单 = 上述 58 条 ∩ 原采纳 11 条（notes_for_test 的 11 条），即原采纳且事实门禁通过的 6 条。
不打开 DDx_v2_实验/results/：折划分由训练集重建，E1 折外分数由另一折重拟合得到；原采纳 11 条的 id 取本项目
results/skeleton/notes_accepted11_skeletonized.json。
"""
from __future__ import annotations
import argparse, collections, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa
import cda_infer_v3 as OLD  # noqa
import cda_infer_v3_notesgate as NEW  # noqa
import notes_v3 as N3  # noqa
import notesgate_dryrun_r3b as D  # noqa
import eval_oof as EO  # noqa
from evidence import EvidenceModel  # noqa
from notes_v2 import retrieve_notes_v2  # noqa

ACC = P.RESULTS / "skeleton" / "notes_accepted11_skeletonized.json"


def accepted11_ids():
    d = json.loads(ACC.read_text(encoding="utf-8"))
    ns = d["notes"] if isinstance(d, dict) else d
    return {n["note_id"] for n in ns}


class ScopeSystem(NEW.CDASystemV3):
    scope = None  # frozenset

    def build_request(self, sid, base_pred):
        # 复制父类逻辑不可行，改为临时替换检索函数
        return super().build_request(sid, base_pred)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--outdir", type=Path, required=True); a = ap.parse_args()
    if a.outdir.exists(): raise SystemExit("拒绝覆盖")
    a.outdir.mkdir(parents=True)
    acc = accepted11_ids()
    wlA = N3.WHITELIST
    wlB = frozenset(wlA & acc)
    train_ids = EO.read_train_ids()
    folds = D.rebuild_folds(train_ids)
    rows = []
    fold_meta = {}
    orig_retr = NEW.N3.retrieve_notes_v3
    for k in (0, 1):
        held = list(folds[k]); dev = [s for s in train_ids if s not in set(held)]
        evf = EvidenceModel().fit(dev)
        base, _ = evf.predict_cases(held)
        blob = D.rendered_blob(k)
        s_old = OLD.CDASystemV3(evf, blob, client=None, use_notes=True)
        s_new = NEW.CDASystemV3(evf, blob, client=None, use_notes=True)
        need = OLD.route_need(s_old, base, held)
        assert need == NEW.route_need(s_new, base, held)
        nc = 0
        for sid in need:
            ro = s_old.build_request(sid, base[sid])
            if not ro["need_call"]:
                continue
            nc += 1
            res = {"sid": sid, "fold": k, "old": ro["note_ids"]}
            for tag, wl in (("A58", wlA), ("B6", wlB)):
                NEW.N3.retrieve_notes_v3 = (lambda w: (lambda blob_, keys, top_k=8, axes=None: orig_retr(blob_, keys, top_k=top_k, axes=axes, whitelist=w)))(wl)
                try:
                    rn = s_new.build_request(sid, base[sid])
                    s_new.messages(rn)
                finally:
                    NEW.N3.retrieve_notes_v3 = orig_retr
                assert set(rn["note_ids"]) <= wl
                res[tag] = rn["note_ids"]
            rows.append(res)
        fold_meta[k] = {"n_held": len(held), "routed": len(need), "need_call": nc}

    def dist(key):
        return {str(n): c for n, c in sorted(collections.Counter(len(r[key]) for r in rows).items())}
    def cov(key):
        return dict(collections.Counter(n for r in rows for n in r[key]).most_common())
    out = {
        "api_calls": 0, "test_split_read": False,
        "accepted11_n": len(acc), "accepted11_ids": sorted(acc),
        "scopeA_whitelist_n": len(wlA), "scopeB_whitelist_n": len(wlB), "scopeB_ids": sorted(wlB),
        "fold_meta": {str(k): v for k, v in fold_meta.items()},
        "need_call_total": sum(v["need_call"] for v in fold_meta.values()),
        "n_cases": len(rows),
        "notes_per_case": {k: {"dist": dist(k), "mean": sum(len(r[k]) for r in rows) / len(rows),
                               "min": min(len(r[k]) for r in rows), "max": max(len(r[k]) for r in rows)} for k in ("old", "A58", "B6")},
        "notes_per_case_by_fold": {k: {str(f): {str(n): c for n, c in sorted(collections.Counter(len(r[k]) for r in rows if r["fold"] == f).items())} for f in (0, 1)} for k in ("A58", "B6")},
        "coverage": {k: cov(k) for k in ("old", "A58", "B6")},
    }
    (a.outdir / "scope_compare.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    (a.outdir / "scope_compare_per_case.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
