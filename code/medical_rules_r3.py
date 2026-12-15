"""r3 医学规则工具（新文件）：读取冻结的 medical_rules*.json，提供名单匹配与近窗炎症判定。
不由训练集生成任何阈值；不调用大模型；不读测试集。"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pandas as pd

import paths_v3 as P

ROOT = Path(__file__).resolve().parents[1]
INFL_ITEMS = {"C反应蛋白": "crp", "降钙素原测定(快速法)": "pct", "白细胞介素-6检测(快速法)": "il6"}
GENUS_EXTRA_STEMS = {"布鲁氏菌属": ["布鲁氏菌", "布鲁菌"]}


def load_rules(path):
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    return json.loads(p.read_text(encoding="utf-8"))


def _stems(entry):
    if entry.endswith("属"):
        return GENUS_EXTRA_STEMS.get(entry, [entry[:-1]])
    return None


def match_entry(name, entry, canon):
    st = _stems(entry)
    if st is None:
        return name == entry or canon(name) == canon(entry)
    return any(name.endswith(s) or canon(name).endswith(s) for s in st)


def build_alias_map(rules, names, canon):
    """返回 {list_kind: {entry: [数据中匹配到的菌名...]}} 与 name->标记。"""
    lists = {"never_drop_species_cn": {"never_drop_species_cn": rules["never_drop_species_cn"]}}
    lists["colonizer_or_reagent_cn"] = rules["colonizer_or_reagent_cn"]
    amap, flags = {}, defaultdict(dict)
    for top, groups in lists.items():
        amap[top] = {}
        for grp, entries in groups.items():
            for e in entries:
                hits = sorted(n for n in names if match_entry(n, e, canon))
                amap[top][e] = {"group": grp, "matched_data_names": hits}
                for n in hits:
                    flags[n][top] = f"{grp}:{e}"
    return amap, flags


def lab_num(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip()
    if s[:1] in "<>＜＞≤≥":
        try:
            x = float(s[1:].strip())
        except ValueError:
            return None
        return x / 2 if s[0] in "<＜≤" else x
    try:
        return float(s)
    except ValueError:
        return None


def load_inflammation(ids, rules, window=None):
    """窗口内（含 0，默认 rules.inflam_window_hours）取最接近检测的一次。
    返回 sid -> {crp,pct,il6,status in support/not_support/unknown,...}"""
    lo, hi = window or rules["inflam_window_hours"]
    th = rules["inflam_thresholds"]
    labs = pd.read_parquet(P.MNGS1200 / "labs.parquet")
    labs = labs[labs["study_id"].isin(set(ids))]
    best = defaultdict(dict)
    for sid, item, val, h in zip(labs["study_id"], labs["item"], labs["value"], labs["diff_hours"]):
        k = INFL_ITEMS.get(item)
        if not k or pd.isna(h):
            continue
        h = float(h)
        if h > hi or h < lo:
            continue
        x = lab_num(val)
        if x is None:
            continue
        prev = best[sid].get(k)
        if prev is None or h > prev[1]:
            best[sid][k] = (x, h)
    out = {}
    for sid in ids:
        d = best.get(sid, {})
        crp = d.get("crp", (None,))[0]
        pct = d.get("pct", (None,))[0]
        il6 = d.get("il6", (None,))[0]
        met = [crp is not None and crp > th["crp_mg_L"],
               pct is not None and pct >= th["pct_ng_mL_pair"],
               il6 is not None and il6 > th["il6_pg_mL"]]
        miss = [crp is None, pct is None, il6 is None]
        if pct is not None and pct >= th["pct_ng_mL_single"]:
            st = "support"
        elif sum(met) >= 2:
            st = "support"
        elif pct is None or sum(met) + sum(miss) >= 2:
            st = "unknown"  # 缺失项可能改变结论：按定稿缺失=未知
        else:
            st = "not_support"
        out[sid] = {"crp": crp, "pct": pct, "il6": il6, "status": st,
                    "hours": {k: v[1] for k, v in d.items()}}
    return out


def stratum_of(name, typ, gram_by, canon):
    cn = canon(name)
    if typ == "mtbc" or name in P.MTBC_CN_MEMBERS or cn == P.MTBC_CN:
        return "mtbc"
    if typ in ("fungi", "virus", "ntm", "parasite"):
        return typ
    if typ == "bacteria":
        g = gram_by.get(name, "")
        if g == "G+":
            return "bacteria_G+"
        if g in ("G-", "类似G-"):
            return "bacteria_G-"
        return "bacteria_other"
    return "other"


def load_gram():
    sp = pd.read_csv(P.SPECIES, sep="\t")
    return {str(r["Chinese"]): str(r["Gram"]) for _, r in sp.iterrows()}
