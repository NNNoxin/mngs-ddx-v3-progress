"""统计骨架 r14 = r13 + 医学审核意见：笔记 N-A-a332f78db8（结核复合群 vs 背景）去掉 CRP 条件。

医学依据（mNGS医学审核 2026-12-16 定稿）：结核常常 CRP 正常或仅轻度升高，CRP 不能用来区分结核与其他病原，
更不能用来排除结核；与 med_r3「结核不按炎症处理」一致。
改动仅限：在送入骨架流程前，对该笔记原文做两处删除（不改原笔记池文件，只在内存副本上改）：
  1) decision_rule.text：「（如CRP、ESR、IL-6等）」→「（如ESR、IL-6等）」
  2) interaction_rules[1].if：删除「（如CRP>10mg/L）」
其余逻辑与 r13 完全相同（检测前 24h 近窗，diff_hours<=0）。只读训练集；不调用大模型；不覆盖已有文件。
---- 以下为 r13 原说明 ----
统计骨架与文字分离 v3（优化第 4 条第二轮修正）。

针对 v2 遗留的两处缺口：
缺口 1：v2 把「无对应训练集字段」的数字（阈值、阈值范围、比值参照、倍数、未分类）一律删除并留
        「[待核对数字已删除]」，出现「序列数≥[待核对数字已删除]」这类残缺比较。
        v3：在 v2 结果之上，把每个被删数字按其上下文判定指标，用训练集原始数据计算「训练集推导值」回填：
        - SMRN / 序列数 / 读段：两侧样本（该笔记鉴别对的 side_A / side_B）上的 Youden J 最优切点；
          同一字段同一指标出现两个不同阈值（低阈值/高阈值，含范围两端）时，低阈值 ← 较低一侧的中位数，
          高阈值 ← 较高一侧的中位数（训练集两侧中位数构成的区间），不再凭空删掉。
        - SMRN/NC 比值（ratio_p1=(SMRN+1)/(NC+1)）：同上。
        - 「比值接近 1」「比值≤1」：1 是 SMRN=NC 的定义参照，不是统计估计，原样恢复并标注。
        - 「NC 为 0」「NC>0」：0 表示阴性对照未检出，定义值，原样恢复并标注。
        - 检验指标 CRP / PCT / IL-6 / 中性粒细胞：按该笔记鉴别对两侧病例的近窗检验值算 Youden 切点；
          「正常上限 N 倍」用训练集中该项目 status=正常 的最大值作为正常上限。
        - 轴 R「>N 种」：病例候选报告单位数；「>N%」：病例内最大单位 SMRN 占全部候选 SMRN 的比例。
        - 轴 L 的 mNGS 数字：两侧没有一声金标准定义，无法推导 → 不回填数字，改写为不残缺的文字
          「[训练集无法推导：轴L两侧无一声金标准定义]」，并记录。
        每个回填值都记录：指标、口径、两侧 n、两侧中位数、切点方法、Youden J、训练内平衡准确率。
缺口 2：结核笔记 N-C-a332f78db8 样本级规则「若样本SMRN<X，倾向P1侧（低载量…）；若SMRN>X，倾向P2侧（高载量…）」
        隐含 P1 低载量，与训练集（P1 中位 82，P2 中位 5）相反，v2 只记录不改写。
        v3：当样本级规则方向与训练集 cand_smrn 方向相反时，按训练集方向改写两侧归属和载量描述词，
        并把该规则里的两个阈值换成训练集两侧中位数（低分支 ← 较低侧中位数，高分支 ← 较高侧中位数）。
        同理改写分开写的 interaction_rules 低/高分支（条件与结论里的侧别与载量词）。
只读训练集；不读测试集；不调用大模型；不覆盖已有文件。
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa: E402
import stats_skeleton_v2 as SK2  # noqa: E402
import train_stats_skeleton as TSS  # noqa: E402

MARK = "[待核对数字已删除]"
LABS = P.MNGS1200 / "labs.parquet"


def safe_write(path: Path, text: str):
    if path.exists():
        raise SystemExit(f"拒绝覆盖已有文件：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def fmt(v) -> str:
    return SK2.fmt(v)


# ---------------------------------------------------------------- 两侧原始取值
def _pairs_metrics(td, pairs):
    smrn, nc, ratio = [], [], []
    for s, u in pairs:
        v = td.cand.get((s, u))
        if v is None:
            continue
        smrn.append(v[0]); nc.append(v[1]); ratio.append((v[0] + 1) / (v[1] + 1))
    return {"cand_smrn": smrn, "cand_nc": nc, "ratio_p1": ratio}


def _case_max(td, sids):
    out = []
    for s in sids:
        us = td.units_by_case.get(s) or set()
        out.append(max((td.cand[(s, u)][0] for u in us), default=0.0))
    return out


def _case_nunits(td, sids):
    return [float(len(td.units_by_case.get(s) or set())) for s in sids]


def _case_top_share(td, sids):
    out = []
    for s in sids:
        us = td.units_by_case.get(s) or set()
        vals = [td.cand[(s, u)][0] for u in us]
        tot = sum(vals)
        out.append(100.0 * max(vals) / tot if tot > 0 else 0.0)
    return out


def side_cases(note: dict, td) -> dict | None:
    """返回 {side_A: [sid], side_B: [sid]} 以及条目级 pairs；轴 L 返回 None。"""
    axis = note.get("axis")
    sa = note.get("side_A") or {}
    sb = note.get("side_B") or {}
    if axis == "C":
        unit = sa.get("unit")
        A = [s for s in td.train_ids if unit in td.gold[s]["P1"]]
        B = [s for s in td.train_ids if unit in td.gold[s]["P2"]]
        return {"cases": {"side_A": A, "side_B": B},
                "pairs": {"side_A": [(s, unit) for s in A], "side_B": [(s, unit) for s in B]},
                "labels": {"side_A": "P1", "side_B": "P2"}}
    if axis == "A":
        unit = sa.get("unit")
        det = sorted(td.cases_by_unit.get(unit) or [])
        A = [s for s in det if td.is_gold(s, unit)]
        B = [s for s in det if not td.is_gold(s, unit)]
        return {"cases": {"side_A": A, "side_B": B},
                "pairs": {"side_A": [(s, unit) for s in A], "side_B": [(s, unit) for s in B]},
                "labels": {"side_A": "真", "side_B": "背景"}}
    if axis == "E":
        A = [s for s in td.train_ids if td.case_pattern[s] == "negative"]
        B = [s for s in td.train_ids if td.case_pattern[s] == "P2_only"]
        return {"cases": {"side_A": A, "side_B": B}, "pairs": None,
                "labels": {"side_A": "negative", "side_B": "P2_only"}}
    if axis == "R":
        la, lb = sa.get("label"), sb.get("label")
        A = [s for s in td.train_ids if td.case_pattern[s] == la]
        B = [s for s in td.train_ids if td.case_pattern[s] == lb]
        return {"cases": {"side_A": A, "side_B": B}, "pairs": None,
                "labels": {"side_A": str(la), "side_B": str(lb)}}
    if axis == "B":
        ua, ub = sa.get("unit"), sb.get("unit")
        both = sorted((td.cases_by_unit.get(ua) or set()) & (td.cases_by_unit.get(ub) or set()))
        return {"cases": {"side_A": both, "side_B": both},
                "pairs": {"side_A": [(s, ua) for s in both], "side_B": [(s, ub) for s in both]},
                "labels": {"side_A": str(ua), "side_B": str(ub)}}
    return None


def metric_values(note, td, sides, metric) -> dict | None:
    if sides is None:
        return None
    axis = note.get("axis")
    out = {}
    for sd in ("side_A", "side_B"):
        if metric in ("cand_smrn", "cand_nc", "ratio_p1"):
            if sides["pairs"] is not None:
                out[sd] = _pairs_metrics(td, sides["pairs"][sd])[metric]
            elif metric == "cand_smrn":
                out[sd] = _case_max(td, sides["cases"][sd])  # 病例级：病例内最大候选 SMRN
            else:
                return None
        elif metric == "n_units":
            out[sd] = _case_nunits(td, sides["cases"][sd])
        elif metric == "top_share":
            out[sd] = _case_top_share(td, sides["cases"][sd])
        elif metric.startswith("lab:"):
            item = metric[4:]
            out[sd] = [LABV[item][s] for s in sides["cases"][sd] if s in LABV.get(item, {})]
        else:
            return None
    return out


LABV: dict = {}
LAB_ULN: dict = {}
WINDOW_HOURS = 24.0  # 近窗上限（小时），由 --window-hours 覆盖
LAB_FILTER_STATS: dict = {}


def load_labs(td):
    import pandas as pd
    l = pd.read_parquet(LABS)
    l = l[l.study_id.isin(td.train_ids)].copy()

    def num(v):
        v = str(v).strip()
        m = re.match(r"^[<>≤≥]?\s*(\d+(?:\.\d+)?)$", v)
        if not m:
            return None
        x = float(m.group(1))
        return x / 2 if v.startswith("<") else x  # 低于检出限：记检出限的一半
    l["v"] = l["value"].map(num)
    l = l[l.v.notna()]
    # r13：只取检测前近窗 [-WINDOW_HOURS, 0] 内的读数（diff_hours<=0，负值=检测前）。
    # 检测后（diff_hours>0）的读数不得用于倒推检测当时的判断；窗口外或缺失视为「未知」，不进入统计。
    # 同一病例同一项目窗口内多条时取最接近检测时刻（diff_hours 最大，即最接近 0）的一条。
    LAB_FILTER_STATS["rows_before_window"] = int(len(l))
    LAB_FILTER_STATS["rows_post_test_dropped"] = int((l.diff_hours > 0).sum())
    LAB_FILTER_STATS["rows_older_than_window_dropped"] = int((l.diff_hours < -WINDOW_HOURS).sum())
    l = l[(l.diff_hours <= 0) & (l.diff_hours >= -WINDOW_HOURS)]
    LAB_FILTER_STATS["rows_kept"] = int(len(l))
    l = l.sort_values("diff_hours", ascending=False)
    for item, g in l.groupby("item"):
        d = {}
        for s, v in zip(g.study_id, g.v):
            d.setdefault(s, float(v))
        LABV[item] = d
        normal = g[g.status == "正常"]["v"]
        LAB_ULN[item] = float(normal.max()) if len(normal) else None


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    if n == 0:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def quantile(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def youden(A, B):
    """在两侧取值上找使 Youden J 最大的切点。返回 dict。方向由两侧中位数决定。"""
    if not A or not B:
        return None
    mA, mB = median(A), median(B)
    high_is_A = mA >= mB
    vals = sorted(set(A) | set(B))
    if len(vals) < 2:
        return {"cut": vals[0], "J": 0.0, "bacc": 0.5, "median_A": mA, "median_B": mB,
                "n_A": len(A), "n_B": len(B), "rule": "取值只有一个，无法区分"}
    cands = [(vals[i] + vals[i + 1]) / 2 for i in range(len(vals) - 1)]
    best = None
    for t in cands:
        if high_is_A:
            sens = sum(1 for x in A if x >= t) / len(A)   # A 判为高侧
            spec = sum(1 for x in B if x < t) / len(B)
        else:
            sens = sum(1 for x in A if x < t) / len(A)
            spec = sum(1 for x in B if x >= t) / len(B)
        J = sens + spec - 1
        if best is None or J > best[0] + 1e-12:
            best = (J, t, (sens + spec) / 2)
    J, t, bacc = best
    return {"cut": round(t, 3), "J": round(J, 4), "bacc": round(bacc, 4), "median_A": mA, "median_B": mB,
            "n_A": len(A), "n_B": len(B),
            "high_side": "side_A" if high_is_A else "side_B",
            "rule": ("≥切点 判 side_A" if high_is_A else "<切点 判 side_A")}


# ---------------------------------------------------------------- 上下文 → 指标
LAB_PATTERNS = [
    (re.compile(r"CRP|C反应蛋白|C-反应蛋白"), "C反应蛋白"),
    (re.compile(r"PCT|降钙素原"), "降钙素原测定(快速法)"),
    (re.compile(r"IL-6|白细胞介素"), "白细胞介素-6检测(快速法)"),
    (re.compile(r"中性粒"), "中性粒细胞百分率"),
]


def nearest_lab(text, s, e):
    """数字前最近的检验项目名（同一分句内）。"""
    lo = max([text.rfind(ch, 0, s) for ch in "。；;\n"] + [-1])
    seg = text[lo + 1:s]
    best = None
    for rx, item in LAB_PATTERNS:
        for m in rx.finditer(seg):
            if best is None or m.start() > best[0]:
                best = (m.start(), item)
    # 数字后面紧跟单位也算
    post = text[e:e + 8]
    if best is None:
        return None
    # 若该项目名之后出现了「比值」等 mNGS 词，且项目名只是举例括号，仍视为检验
    return best[1]


def classify_metric(note, text, tok):
    s, e = tok["start"], tok["end"]
    axis = note.get("axis")
    pre = text[max(0, s - 24):s]
    post = text[e:e + 8]
    lo = max([text.rfind(ch, 0, s) for ch in "。；;\n，,"] + [-1])
    clause_pre = text[lo + 1:s]
    raw = tok["raw"]
    # 定义值
    if raw == "0" and re.search(r"NC\s*(?:为|可能为|[<>≤≥])\s*$", pre):
        return "definitional_zero"
    if raw == "1" and re.search(r"(?:比值|ratio)\s*(?:接近|约|≤|>=|≥|<|>|低于|高于)?\s*$|(?:低于|高于)\s*$", pre, re.I) \
            and re.search(r"比值|ratio", text[max(0, s - 30):s], re.I):
        return "definitional_ratio_one"
    # 倍数正常上限
    if re.search(r"倍正常上限|正常上限", text[max(0, s - 20):e + 8]):
        return "lab_fold_uln"
    lab = nearest_lab(text, s, e)
    if lab and (re.search(r"mg/L|%|％", post) or re.search(r"(?:CRP|PCT|IL-6|中性粒\w*)\s*[<>≤≥]\s*$", pre)):
        return "lab:" + lab
    if axis == "R":
        if post.startswith("种"):
            return "n_units"
        if post.startswith("%") or post.startswith("％"):
            return "top_share"
    if axis == "C" and re.search(r"(?:(?:P[12]\s*/\s*P[12]\s*比值|比值在)\s*(?:[<>≤≥]\s*)?|比值在\s*\d+(?:\.\d+)?\s*[-~～]\s*)$", text[max(0, s - 30):s]) \
            and not re.search(r"SMRN/NC", text[max(0, s - 30):s]):
        return "side_ratio_def"
    if re.search(r"比值|ratio", clause_pre, re.I) or re.search(r"比值|ratio", pre[-12:], re.I):
        return "ratio_p1"
    if re.search(r"NC", clause_pre) and not re.search(r"SMRN", clause_pre.split("NC")[-1]):
        # 「NC 显著升高（假设>10×10^9/L）」之类：NC 是阴性对照序列数
        if "×10" in post or "10^" in post:
            return "lab_unit_expression"
        return "cand_nc"
    if re.search(r"SMRN|序列数|读段|载量|丰度", clause_pre):
        return "cand_smrn"
    if re.search(r"差异超过|差异", clause_pre):
        return "cand_smrn_diff"
    if axis in ("E", "R", "C", "A"):
        return "cand_smrn"
    return "unknown"


# ---------------------------------------------------------------- 主处理
def process_note(n2: dict, orig: dict, td) -> dict:
    note = orig
    sides = side_cases(note, td)
    axis = note.get("axis")
    rendered = dict(n2["text_rendered_from_train_skeleton_v2"])
    records = []
    cache = {}

    def stats_for(metric):
        if metric not in cache:
            vals = metric_values(note, td, sides, metric)
            cache[metric] = (vals, youden(vals["side_A"], vals["side_B"]) if vals else None)
        return cache[metric]

    texts = dict(SK2.iter_text_fields(note))
    by_f = collections.OrderedDict()
    for t in n2["number_tokens_v2"]:
        if t["action"] == "remove_unverified":
            t = dict(t)
            t["_metric"] = classify_metric(note, texts[t["field"]], t)
            by_f.setdefault(t["field"], []).append(t)
    # 同一条笔记、同一指标的不同原始阈值（跨字段也算：如 interaction_rules[0] 的 <5 与 [1] 的 >15）
    distinct = collections.defaultdict(set)
    for ts in by_f.values():
        for t in ts:
            distinct[t["_metric"]].add(t["raw"])
    for field, toks in by_f.items():
        otext = texts[field]
        toks.sort(key=lambda t: t["start"])
        for t in toks:
            m = t["_metric"]
            rec = {"note_id": note["note_id"], "axis": axis, "field": field, "raw": t["raw"],
                   "role_v2": t.get("role"), "context": t["context"], "metric": m}
            if m == "definitional_zero":
                rec.update(action="restore_definitional", value="0", 依据="0 表示阴性对照未检出，是定义值，不是统计估计")
            elif m == "definitional_ratio_one":
                rec.update(action="restore_definitional", value="1", 依据="比值=1 表示 SMRN 与 NC 相等，是定义参照，不是统计估计")
            elif m == "side_ratio_def":
                rec.update(action="restore_definitional", value=t["raw"],
                           依据="轴 C 中 P1 与 P2 两侧 SMRN 的比值：「接近」的区间（如 0.5-2）和「显著低于」的倍数是比值的定义性参照，不是 SMRN/NC 比值，也不由训练集两侧分布估计")
            elif m == "lab_fold_uln":
                item = nearest_lab(otext, t["start"], t["end"]) or "白细胞介素-6检测(快速法)"
                uln = LAB_ULN.get(item)
                if uln is None and item == "白细胞介素-6检测(快速法)":
                    uln = LAB_ULN.get("C反应蛋白")
                # 「正常上限 N 倍」里的 N 是倍数，换成绝对值会变成「19.64倍」。保留倍数，并在字段末尾注明训练集正常上限。
                rec.update(action="restore_fold_with_train_uln", value=t["raw"], metric="lab_fold_uln",
                           uln_item=item, train_uln=uln,
                           依据=f"倍数本身保留原文；正常上限由训练集给出：labs.parquet「{item}」status=正常 的最大值 = {uln}")
            elif sides is None:
                rec.update(action="rewrite_no_number", value=None,
                           依据="轴 L 两侧（炎症支持 vs 炎症弱）没有一声金标准定义，无法从训练集推导切点")
            else:
                mm = "cand_smrn" if m == "cand_smrn_diff" else m
                if mm in ("unknown", "lab_unit_expression"):
                    mm = "cand_nc" if mm == "lab_unit_expression" else "cand_smrn"
                vals, yd = stats_for(mm)
                near = otext[max(0, t["start"] - 14):t["end"] + 6]
                if not yd:
                    rec.update(action="rewrite_no_number", value=None, 依据=f"训练集中该鉴别对指标 {mm} 至少一侧无样本")
                elif re.match(r"\s*倍", otext[t["end"]:t["end"] + 3]) or \
                        re.match(r"\s*[-~～]\s*\d+(?:\.\d+)?\s*倍", otext[t["end"]:t["end"] + 8]) or \
                        (re.search(r"\d\s*[-~～]\s*$", otext[max(0, t["start"] - 3):t["start"]]) and otext[t["end"]:t["end"] + 2].lstrip().startswith("倍")):
                    lo_m, hi_m = min(yd["median_A"], yd["median_B"]), max(yd["median_A"], yd["median_B"])
                    if lo_m and lo_m > 0:
                        v = hi_m / lo_m
                        rec.update(action="fill_train_derived", value=fmt(round(v, 2)),
                                   method="倍数：训练集较高一侧中位数 / 较低一侧中位数", metric=mm,
                                   n_A=yd["n_A"], n_B=yd["n_B"], median_A=yd["median_A"], median_B=yd["median_B"],
                                   side_A_label=sides["labels"]["side_A"], side_B_label=sides["labels"]["side_B"],
                                   口径=_kou(mm, axis) + "；倍数 = 较高侧中位数 / 较低侧中位数")
                    else:
                        rec.update(action="restore_definitional", value=t["raw"],
                                   依据="较低一侧中位数为 0，倍数无法由训练集计算，保留原文倍数")
                elif re.search(r"接近\s*$", otext[max(0, t["start"] - 4):t["start"]]) or \
                        re.search(r"跨越\s*$", otext[max(0, t["start"] - 4):t["start"]]) or \
                        re.search(r"跨越\s*\d+(?:\.\d+)?\s*和\s*$", otext[max(0, t["start"] - 16):t["start"]]):
                    # 「接近/跨越」是某一侧的示例值，不是两侧分离切点：较低一侧示例 ← 较低侧中位数，较高一侧示例 ← 较高侧中位数
                    pre16 = otext[max(0, t["start"] - 16):t["start"]]
                    if re.search(r"跨越\s*\d+(?:\.\d+)?\s*和\s*$", pre16):
                        which = "high"
                    elif re.search(r"跨越\s*$", pre16):
                        which = "low"
                    else:
                        ctx = otext[max(0, t["start"] - 20):t["start"]]
                        which = "low" if "较低" in ctx or "低" in ctx else ("high" if "较高" in ctx or "高" in ctx else "low")
                    lo_m, hi_m = min(yd["median_A"], yd["median_B"]), max(yd["median_A"], yd["median_B"])
                    v = lo_m if which == "low" else hi_m
                    rec.update(action="fill_train_derived", value=fmt(v),
                               method=f"示例值：{'较低' if which=='low' else '较高'}一侧中位数", metric=mm,
                               n_A=yd["n_A"], n_B=yd["n_B"], median_A=yd["median_A"], median_B=yd["median_B"],
                               side_A_label=sides["labels"]["side_A"], side_B_label=sides["labels"]["side_B"], 口径=_kou(mm, axis))
                elif re.search(r"仅", otext[max(0, t["start"] - 3):t["start"]]) or re.search(r"极低", near):
                    # 描述性「很低」示例：取训练集较低一侧的低分位，而不是两侧分离切点
                    low_side = "side_A" if yd["median_A"] <= yd["median_B"] else "side_B"
                    is_range = t.get("role") == "threshold_range" or bool(re.search(r"\d\s*-\s*$", otext[max(0, t["start"] - 3):t["start"]])) \
                        or bool(re.match(r"\s*-\s*\d", otext[t["end"]:t["end"] + 3]))
                    if is_range:
                        left = not re.search(r"\d\s*-\s*$", otext[max(0, t["start"] - 3):t["start"]])
                        q = 0.10 if left else 0.25
                    else:
                        q = 0.25
                    v = quantile(vals[low_side], q)
                    rec.update(action="fill_train_derived", value=fmt(round(v, 2)),
                               method=f"描述性低值示例：较低一侧（{sides['labels'][low_side]}）的 {int(q*100)}% 分位数",
                               metric=mm, n_A=yd["n_A"], n_B=yd["n_B"], median_A=yd["median_A"], median_B=yd["median_B"],
                               side_A_label=sides["labels"]["side_A"], side_B_label=sides["labels"]["side_B"], 口径=_kou(mm, axis))
                else:
                    # 区间（a-b）按位置定左右端：左端←较低一侧中位数，右端←较高一侧中位数；
                    # 两侧中位数相等时改用合并样本 25% / 75% 分位。
                    # 「2-3倍」是倍数区间，不是两侧区间，两端都用 Youden 切点。
                    # 其余单一阈值一律用 Youden 切点。
                    pre3 = otext[max(0, t["start"] - 4):t["start"]]
                    post3 = otext[t["end"]:t["end"] + 4]
                    right_end = bool(re.search(r"\d\s*[-~～]\s*$", pre3))
                    left_end = bool(re.match(r"\s*[-~～]\s*\d", post3))
                    fold_range = bool(re.match(r"\s*[-~～]\s*\d+(?:\.\d+)?\s*倍", post3)) or \
                        (right_end and post3.lstrip().startswith("倍"))
                    if (left_end or right_end) and not fold_range:
                        lo_med = min(yd["median_A"], yd["median_B"])
                        hi_med = max(yd["median_A"], yd["median_B"])
                        if lo_med == hi_med:
                            pooled = vals["side_A"] + vals["side_B"]
                            v = quantile(pooled, 0.75 if right_end else 0.25)
                            method = "区间两端，两侧中位数相等：左端←合并样本 25% 分位，右端←75% 分位"
                        else:
                            v = hi_med if right_end else lo_med
                            method = "区间两端：左端←较低一侧中位数，右端←较高一侧中位数"
                    else:
                        v = yd["cut"]
                        method = "Youden J 最优切点" + ("（倍数区间）" if fold_range else "")
                    labels = sides["labels"]
                    rec.update(action="fill_train_derived", value=fmt(v), method=method, metric=mm,
                               n_A=yd["n_A"], n_B=yd["n_B"], median_A=yd["median_A"], median_B=yd["median_B"],
                               side_A_label=labels["side_A"], side_B_label=labels["side_B"],
                               youden_cut=yd["cut"], youden_J=yd["J"], train_balanced_acc=yd["bacc"],
                               口径=_kou(mm, axis))
            records.append(rec)

    semantic_changes = semantic_audit(records, {note['note_id']: texts}, note, td)

    # 重新渲染：按字段把 v2 的 MARK 依序替换
    by_field = collections.defaultdict(list)
    for r in records:
        by_field[r["field"]].append(r)
    for field, rs in by_field.items():
        text = rendered[field]
        parts = text.split(MARK)
        if len(parts) - 1 != len(rs):
            raise SystemExit(f"标记数与删除数不一致 {note['note_id']} {field}: {len(parts)-1} vs {len(rs)}")
        out = parts[0]
        for p, r in zip(parts[1:], rs):
            if r["action"] in ("fill_train_derived", "restore_definitional", "restore_fold_with_train_uln"):
                out += r["value"]
            else:
                out += "[训练集无法推导]"
            out += p
        rendered[field] = out
    for field, rs in by_field.items():
        folds = [r for r in rs if r["action"] == "restore_fold_with_train_uln"]
        if folds:
            ul = "；".join(sorted({f"「{r['uln_item']}」正常上限={fmt(r['train_uln'])}" for r in folds}))
            rendered[field] = rendered[field] + f"（训练集检验正常上限：{ul}；正常上限取该项目 status=正常 的最大值）"
    for field, rs in by_field.items():
        if any(r.get("unit_suffix_drop") for r in rs):
            rendered[field] = re.sub(r"(×10\^9/L|x10\^9/L)", "", rendered[field])
    # 无法推导处若前面是比较符，改写成不残缺的描述
    for field, text in list(rendered.items()):
        rendered[field] = re.sub(r"\s*[<>≤≥]\s*\[训练集无法推导\]", "达到训练集可推导的水平[训练集无法推导：轴L两侧无一声金标准定义]", text)
        rendered[field] = rendered[field].replace("[训练集无法推导]", "[训练集无法推导：轴L两侧无一声金标准定义]")
    return rendered, records, sides


def _kou(metric, axis):
    if metric == "cand_smrn" and axis in ("E", "R"):
        return "病例内所有候选报告单位 SMRN 的最大值（无候选记 0）"
    return {
        "cand_smrn": "候选表按报告单位聚合的 SMRN（MTBC 合并成员）",
        "cand_nc": "候选表按报告单位聚合的 NC_SMRN（阴性对照序列数）",
        "ratio_p1": "(SMRN+1)/(NC+1)",
        "n_units": "病例候选报告单位个数",
        "top_share": "病例内最大单位 SMRN 占全部候选 SMRN 的百分比",
    }.get(metric, f"训练集 labs.parquet 检测前近窗（diff_hours<=0 且不早于检测前 {WINDOW_HOURS:g} 小时，取最接近检测时刻的一次）检验值；低于检出限记检出限一半" if metric.startswith("lab:") else metric)


# ---------------------------------------------------------------- 方向改写
LOW_WORDS = {"低载量": "高载量", "低丰度": "高丰度", "低值": "高值"}
HIGH_WORDS = {"高载量": "低载量", "高丰度": "低丰度", "高值": "低值"}



def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def semantic_audit(records, texts_by_note, note=None, td=None):
    """按原句语义检查每个程序回填值。只改 fill_train_derived。
    1) 倍数示例：保留原文举例倍数，不换成两侧中位数之比。
    2) 种类数（n_units）保持整数。
    3) 「低 / 低于 / 均低」若填成高于两侧中位数的较大者，改为较低一侧中位数；
       「升高 / 高于 / 较高 / 占优」若填成低于两侧中位数的较小者，改为两侧中位数的中点。
    4) 同一笔记、同一指标，原文高侧阈值与低侧阈值不同，却被填成同一个数时，
       低侧改为较低一侧中位数，使「低」的阈值低于「升高」的阈值。
    """
    changes = []

    def ctx_of(r):
        texts = texts_by_note.get(r["note_id"], {})
        return texts.get(r["field"], "") or r.get("context", "")

    # locate token occurrence by matching raw inside context is unreliable; use context string stored
    for r in records:
        if r.get("action") != "fill_train_derived":
            continue
        method = r.get("method") or ""
        if method.startswith("倍数"):
            before = r["value"]
            r["value"] = r["raw"]
            r["example_fold_kept"] = True
            r["method"] = "倍数示例保留原文举例，不换成两侧中位数之比"
            r["semantic_before"] = before
            changes.append({"note_id": r["note_id"], "field": r["field"], "raw": r["raw"],
                            "before": before, "after": r["value"], "rule": "倍数示例保留原文"})

    for r in records:
        if r.get("action") != "fill_train_derived" or r.get("metric") != "n_units":
            continue
        v = _num(r["value"])
        if v is not None and abs(v - round(v)) > 1e-9:
            before = r["value"]
            r["value"] = str(int(v + 0.5))
            r["method"] = (r.get("method") or "") + "；种类数取整"
            changes.append({"note_id": r["note_id"], "field": r["field"], "raw": r["raw"],
                            "before": before, "after": r["value"], "rule": "种类数保持整数"})

    def role(r):
        c = r.get("context") or ""
        raw = str(r["raw"])
        i = c.find(raw)
        left = c[:i] if i >= 0 else c
        right = c[i + len(raw):] if i >= 0 else ""
        window = left[-12:]
        if "倍" in right[:3]:
            return "fold"
        if re.search(r"[-~～]\s*$", left) or re.match(r"\s*[-~～]", right):
            return "range"
        if re.search(r"均低|极低|较低|偏低|低于|低（|低\(|序列数低|比值低|低值", window) or re.search(r"[<≤＜]\s*$", left):
            if re.search(r"[>≥＞]\s*$", left) and not re.search(r"低", window):
                return "high"
            return "low"
        if re.search(r"升高|高于|较高|占优|显著高|高（|高\(", window) or re.search(r"[>≥＞]\s*$", left):
            return "high"
        if re.search(r"[<≤＜]\s*$", left):
            return "low"
        return "other"

    for r in records:
        if r.get("action") != "fill_train_derived":
            continue
        if r.get("median_A") is None or r.get("median_B") is None:
            continue
        rl = role(r)
        r["semantic_role"] = rl
        v = _num(r["value"])
        if v is None or rl in ("fold", "range"):
            continue
        lo = min(r["median_A"], r["median_B"])
        hi = max(r["median_A"], r["median_B"])
        if rl == "low" and v > hi:
            before = r["value"]
            r["value"] = fmt(lo)
            r["method"] = (r.get("method") or "") + f"；语义修正：「低」不能高于两侧中位数的较大者 {fmt(hi)}，改为较低一侧中位数 {fmt(lo)}"
            changes.append({"note_id": r["note_id"], "field": r["field"], "raw": r["raw"],
                            "before": before, "after": r["value"], "rule": "低侧不超过两侧中位数"})
        elif rl == "high" and v < lo:
            before = r["value"]
            mid = (lo + hi) / 2
            r["value"] = fmt(round(mid, 2))
            r["method"] = (r.get("method") or "") + f"；语义修正：「升高/占优」不能低于两侧中位数的较小者 {fmt(lo)}，改为两侧中位数中点"
            changes.append({"note_id": r["note_id"], "field": r["field"], "raw": r["raw"],
                            "before": before, "after": r["value"], "rule": "升高侧不低于两侧中位数"})

    # 同一笔记同一指标：高、低两侧原文不同，填成同一个数
    groups = collections.defaultdict(list)
    for r in records:
        if r.get("action") == "fill_train_derived" and r.get("semantic_role") in ("high", "low"):
            groups[(r["note_id"], r.get("metric"))].append(r)
    for (nid, metric), rs in groups.items():
        highs = [r for r in rs if r["semantic_role"] == "high"]
        lows = [r for r in rs if r["semantic_role"] == "low"]
        if not highs or not lows:
            continue
        raw_high = {r["raw"] for r in highs}
        raw_low = {r["raw"] for r in lows}
        if raw_high == raw_low:
            continue  # 原文就是同一个分界
        if not (raw_high - raw_low or raw_low - raw_high):
            continue
        for r in lows:
            same = [h for h in highs if h["value"] == r["value"]]
            if not same:
                continue
            if r.get("median_A") is None:
                continue
            lo = min(r["median_A"], r["median_B"])
            if _num(r["value"]) is not None and abs(_num(r["value"]) - lo) < 1e-9:
                continue
            before = r["value"]
            r["value"] = fmt(lo)
            r["method"] = (r.get("method") or "") + f"；语义修正：原文高侧与低侧阈值不同，低侧改为较低一侧中位数 {fmt(lo)}"
            changes.append({"note_id": nid, "field": r["field"], "raw": r["raw"],
                            "before": before, "after": r["value"], "rule": "高低阈值分开"})
    # 原文高、低两侧用的是同一个分界时，修正后仍应是同一个分界；
    # 若该分界落在两侧中位数之外，且两侧中位数不同，改用两侧中位数的中点。
    for (nid, metric), rs in groups.items():
        highs = [r for r in rs if r["semantic_role"] == "high"]
        lows = [r for r in rs if r["semantic_role"] == "low"]
        if not highs or not lows:
            continue
        if {r["raw"] for r in highs} != {r["raw"] for r in lows}:
            continue
        target = highs[0]["value"]
        ref = highs[0]
        if ref.get("median_A") is not None and ref.get("median_B") is not None:
            lo = min(ref["median_A"], ref["median_B"])
            hi = max(ref["median_A"], ref["median_B"])
            tv = _num(target)
            if tv is not None and hi > lo and (tv > hi or tv < lo):
                target = fmt(round((lo + hi) / 2, 2))
        for r in highs + lows:
            if r["value"] != target:
                before = r["value"]
                r["value"] = target
                r["method"] = (r.get("method") or "") + f"；语义修正：原文高、低两侧是同一个分界，统一为 {target}"
                changes.append({"note_id": nid, "field": r["field"], "raw": r["raw"],
                                "before": before, "after": target, "rule": "同一分界保持一致"})
    # 单位与「极高 / 显著占优」：不能只看是否落在两侧中位数之间。
    sides = side_cases(note, td) if note is not None and td is not None else None
    for r in records:
        if r.get("action") != "fill_train_derived":
            continue
        ctx = r.get("context") or ""
        if r.get("metric") == "cand_nc" and ("极高" in ctx or "显著升高" in ctx):
            vals = metric_values(note, td, sides, "cand_nc") if sides is not None else None
            pool = []
            if vals:
                pool = list(vals.get("side_A") or []) + list(vals.get("side_B") or [])
            if not pool and td is not None:
                pool = [v[1] for v in td.cand.values()]
            q = quantile(pool, 0.95) if pool else None
            if q is not None:
                before = r["value"]
                r["value"] = fmt(round(q, 2))
                r["unit_suffix_drop"] = "×10^9/L"
                r["method"] = (r.get("method") or "") + f"；语义修正：「极高/显著升高」的 NC 取本条两侧阴性对照序列数 NC_SMRN 的 95% 分位 {r['value']}，不是分离切点，并去掉血细胞计数单位 ×10^9/L"
                changes.append({"note_id": r["note_id"], "field": r["field"], "raw": r["raw"],
                                "before": before, "after": r["value"], "rule": "NC极高取高分位并核对单位"})
        if r.get("metric") == "top_share" and "占优" in ctx:
            vals = metric_values(note, td, sides, "top_share") if sides is not None else None
            pool = []
            if vals:
                pool = list(vals.get("side_A") or []) + list(vals.get("side_B") or [])
            q = quantile(pool, 0.90) if pool else None
            if q is not None:
                before = r["value"]
                r["value"] = fmt(round(q, 2))
                r["method"] = (r.get("method") or "") + f"；语义修正：「显著占优」取本条两侧最大单位占比的 90% 分位 {r['value']}%，不用两侧中位数的中点"
                changes.append({"note_id": r["note_id"], "field": r["field"], "raw": r["raw"],
                                "before": before, "after": r["value"], "rule": "显著占优取高分位"})
    return changes


def rewrite_tb_rules(note, rendered, sides, td):
    """样本级规则方向与训练集相反时改写。只处理轴 C。"""
    changes = []
    if note.get("axis") != "C" or sides is None:
        return rendered, changes
    sk = TSS.build_note_skeleton(note, td)
    tdir = None
    A = sk["sides"]["side_A"]["metrics"]["cand_smrn"]
    B = sk["sides"]["side_B"]["metrics"]["cand_smrn"]
    tdir = TSS._direction(A, B)
    if tdir != "A_gt_B":
        return rendered, changes  # 只在训练集 P1 高于 P2 时，原文「低→P1」才相反；其他方向不在本轮发现范围内
    med = {"P1": A.get("median"), "P2": B.get("median")}
    low_side = "P2" if med["P2"] < med["P1"] else "P1"
    high_side = "P1" if low_side == "P2" else "P2"
    lo_v, hi_v = fmt(min(med["P1"], med["P2"])), fmt(max(med["P1"], med["P2"]))

    # 1) 成对规则
    pair_re = re.compile(
        r"若(?P<pre1>样本)?SMRN\s*(?P<op1>[<＜])\s*(?P<n1>\d+(?:\.\d+)?|\[待核对数字已删除\])\s*[，,]\s*倾向P(?P<s1>[12])侧(?P<par1>（[^）]*）)?\s*[；;]\s*"
        r"若(?P<pre2>样本)?SMRN\s*(?P<op2>[>＞])\s*(?P<n2>\d+(?:\.\d+)?|\[待核对数字已删除\])\s*[，,]\s*倾向P(?P<s2>[12])侧(?P<par2>（[^）]*）)?")
    for field, text in list(rendered.items()):
        def sub(m):
            if m.group("s1") == low_side:
                return m.group(0)
            # 低值分支仍是低载量、高值分支仍是高载量，只改侧别归属
            par1 = m.group("par1") or ""
            par2 = m.group("par2") or ""
            new = (f"若{m.group('pre1') or ''}SMRN{m.group('op1')}{lo_v}，倾向P{low_side[1]}侧{par1}；"
                   f"若{m.group('pre2') or ''}SMRN{m.group('op2')}{hi_v}，倾向P{high_side[1]}侧{par2}")
            changes.append({"field": field, "before": m.group(0), "after": new,
                            "reason": f"训练集 cand_smrn 中位 P1={fmt(med['P1'])}、P2={fmt(med['P2'])}，P1 高于 P2；原文低值分支指向 P{m.group('s1')}，相反",
                            "thresholds": f"低分支阈值←较低侧（{low_side}）中位数 {lo_v}；高分支阈值←较高侧（{high_side}）中位数 {hi_v}"})
            return new
        rendered[field] = pair_re.sub(sub, text)

    # 2) 分开写的 interaction_rules：条件低 → then 指向 P1；条件高 → then 指向 P2
    f_if0, f_then0 = "interaction_rules[0].if", "interaction_rules[0].then"
    f_if1, f_then1 = "interaction_rules[1].if", "interaction_rules[1].then"
    if f_if0 in rendered and f_if1 in rendered:
        low_if = re.search(r"SMRN(?:中位数)?\s*[<＜]\s*(\d+(?:\.\d+)?)", rendered[f_if0])
        high_if = re.search(r"SMRN(?:中位数)?\s*[>＞]\s*(\d+(?:\.\d+)?)", rendered[f_if1])
        t0 = rendered.get(f_then0, "")
        t1 = rendered.get(f_then1, "")
        if low_if and high_if and "P1侧" in t0 and "P2侧" in t1 and low_side == "P2":
            before = {k: rendered[k] for k in (f_if0, f_then0, f_if1, f_then1)}
            rendered[f_if0] = rendered[f_if0][:low_if.start(1)] + lo_v + rendered[f_if0][low_if.end(1):]
            rendered[f_if1] = rendered[f_if1][:high_if.start(1)] + hi_v + rendered[f_if1][high_if.end(1):]
            # 低 SMRN 分支仍描述低载量，只把侧别从 P1 改为训练集中的低载量侧 P2；高分支反之
            rendered[f_then0] = t0.replace("P1侧", "P2侧")
            rendered[f_then1] = t1.replace("P2侧", "P1侧")
            changes.append({"field": "interaction_rules[0]/[1]", "before": before,
                            "after": {k: rendered[k] for k in (f_if0, f_then0, f_if1, f_then1)},
                            "reason": f"低 SMRN 分支原指向 P1，高 SMRN 分支原指向 P2；训练集 P1 中位 {fmt(med['P1'])} > P2 中位 {fmt(med['P2'])}",
                            "thresholds": f"低分支←{lo_v}（{low_side} 侧中位），高分支←{hi_v}（{high_side} 侧中位）"})
    # 3) 同一笔记里其余把 P1 说成低丰度、把 P2 说成高/活动的叙述
    narrative = [
        ("可能将低丰度样本（P1）误判为高丰度（P2），或反之",
         "可能将高丰度样本（P1）误判为低丰度（P2），或反之"),
        ("P1侧可能对应潜伏感染或治疗有效期，P2侧对应活动性排菌期",
         "按训练集载量，P1侧对应较高载量（cand_smrn 中位 82.0），P2侧对应较低载量（cand_smrn 中位 5.0）；原文把 P1 写成潜伏/低载量、P2 写成活动性排菌/高载量，与训练集方向相反"),
    ]
    if note.get("note_id") == "N-C-a332f78db8":
        for field, text in list(rendered.items()):
            for a, b in narrative:
                if a in text:
                    rendered[field] = text.replace(a, b)
                    changes.append({"field": field, "before": a, "after": b,
                                    "reason": f"训练集 cand_smrn 中位 P1={fmt(med['P1'])} > P2={fmt(med['P2'])}，原文把 P1 写成低丰度/潜伏"})
                    text = rendered[field]
    return rendered, changes


def count_marks(notes_rendered):
    c = 0
    broken = 0
    for r in notes_rendered:
        for v in r.values():
            c += v.count(MARK)
            broken += len(re.findall(r"[<>≤≥]\s*" + re.escape(MARK), v))
    return c, broken



R14_TARGET = "N-A-a332f78db8"
R14_EDITS = [
    ("decision_rule.text", "（如CRP、ESR、IL-6等）", "（如ESR、IL-6等）"),
    ("interaction_rules[1].if", "（如CRP>10mg/L）", ""),
]
R14_LOG = []


def r14_strip_crp(pool):
    out = []
    for n in pool:
        if n.get("note_id") != R14_TARGET:
            out.append(n)
            continue
        n = copy.deepcopy(n)
        for field, old, new in R14_EDITS:
            if field == "decision_rule.text":
                holder, key = n["decision_rule"], "text"
            else:
                holder, key = n["interaction_rules"][1], "if"
            before = holder[key]
            if old not in before:
                raise SystemExit("r14: 未找到待删片段 " + field)
            holder[key] = before.replace(old, new)
            R14_LOG.append({"note_id": R14_TARGET, "field": field, "before": before, "after": holder[key]})
        out.append(n)
    if len(R14_LOG) != len(R14_EDITS):
        raise SystemExit("r14: 目标笔记未找到")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, required=True)
    ap.add_argument("--window-hours", type=float, default=24.0, help="检测前近窗上限，默认 24（敏感性用 48）")
    args = ap.parse_args()
    global WINDOW_HOURS
    WINDOW_HOURS = float(args.window_hours)
    td = TSS.TrainData()
    load_labs(td)
    pool = SK2._as_notes(json.loads(P.NOTES_POOL80.read_text(encoding="utf-8")))
    pool = r14_strip_crp(pool)
    acc = SK2._as_notes(json.loads(P.NOTES_ACCEPTED11.read_text(encoding="utf-8")))
    acc_ids = {n["note_id"] for n in acc}

    out = []
    all_recs = []
    all_changes = []
    before_marks = []
    for orig in pool:
        sk = TSS.build_note_skeleton(orig, td)
        sk["fields"] = TSS.flat_fields(sk)
        n2 = SK2.skeletonize_note_v2(orig, sk)
        before_marks.append(n2["text_rendered_from_train_skeleton_v2"])
        rendered, recs, sides = process_note(n2, orig, td)
        # collapse fold: 倍数区间两端若都落在同一个训练集中位数比值，写成单一倍数，避免 2.25-2.25倍
        for field in list(rendered):
            rendered[field] = re.sub(r"(\d+(?:\.\d+)?)\s*[-~～]\s*\1\s*倍", r"\1倍", rendered[field])
        rendered, changes = rewrite_tb_rules(orig, rendered, sides, td)
        for c in changes:
            c["note_id"] = orig["note_id"]
        all_changes.extend(changes)
        all_recs.extend(recs)
        out.append({"note_id": orig["note_id"], "axis": orig.get("axis"),
                    "differential_pair": orig.get("differential_pair"),
                    "accepted11": orig["note_id"] in acc_ids,
                    "text_rendered_v2": n2["text_rendered_from_train_skeleton_v2"],
                    "text_rendered_v3": rendered,
                    "direction_rewrites_v3": changes,
                    "fills_v3": recs})

    def summ(ids=None):
        rs = [r for r in all_recs if ids is None or r["note_id"] in ids]
        bm = [m for m, o in zip(before_marks, pool) if ids is None or o["note_id"] in ids]
        am = [n["text_rendered_v3"] for n in out if ids is None or n["note_id"] in ids]
        b_c, b_b = count_marks(bm)
        a_c, a_b = count_marks(am)
        left_un = sum(v.count("[训练集无法推导") for r in am for v in r.values())
        return {
            "n_removed_in_v2": len(rs),
            "by_action": dict(collections.Counter(r["action"] for r in rs)),
            "by_metric": dict(collections.Counter(r["metric"] for r in rs)),
            "filled_by_metric": dict(collections.Counter(r["metric"] for r in rs if r["action"] == "fill_train_derived")),
            "v2_markers_left": b_c, "v2_broken_comparisons": b_b,
            "v3_markers_left": a_c, "v3_broken_comparisons": a_b,
            "v3_cannot_derive_markers": left_un,
            "notes_with_v2_markers": sum(1 for m in bm if any(MARK in v for v in m.values())),
        }

    summary = {
        "pool80": summ(),
        "accepted11": summ(acc_ids),
        "direction_rewrites": all_changes,
        "lab_normal_upper": {k: LAB_ULN.get(k) for k in ("C反应蛋白", "降钙素原测定(快速法)", "白细胞介素-6检测(快速法)", "中性粒细胞百分率")},
        "api_calls": 0,
        "r14_crp_edits": R14_LOG,
        "lab_window_hours": [-WINDOW_HOURS, 0.0],
        "lab_filter_stats": LAB_FILTER_STATS,
        "lab_missing_policy": "窗口内无读数=未知，不进入切点统计，不当作正常",
        "test_split_read": False,
        "prediction_level_comparison": "未做：门禁与骨架尚未接入推断，预测层面的训练集折外前后对比留到第 5 条",
    }
    args.outdir.mkdir(parents=True, exist_ok=True)
    safe_write(args.outdir / "notes_pool80_skeleton_v3.json", json.dumps({"n_notes": len(out), "notes": out}, ensure_ascii=False, indent=1))
    safe_write(args.outdir / "fills_v3.json", json.dumps(all_recs, ensure_ascii=False, indent=1))
    safe_write(args.outdir / "skeleton_v3_summary.json", json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps({k: v for k, v in summary.items() if k != "direction_rewrites"}, ensure_ascii=False, indent=1))
    print("rewrites", len(all_changes))


if __name__ == "__main__":
    main()
