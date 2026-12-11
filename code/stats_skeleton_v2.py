"""统计骨架与文字分离 v2（优化第 4 条修正版）。

与 v1（stats_skeleton.py）的区别：
1. 骨架只来自 train_stats_skeleton.py（训练集原始数据：一声金标、候选表、E1 折外错误记录）；
   笔记自带的 discriminators.threshold / factor_snapshot / support_n 不再当作骨架，只作为「待核对数字」。
2. 数字识别先分类：列表编号、字母-数字名称（IL-6 / ESAT-6 / 16S）、病原名中的「N型」、病例编号 FDMS…、
   时间窗（48小时 / 48-72小时 / 近7天）、科学计数法 → 非统计数字，原样保留；
   其余数字再按上下文角色分为：中位数声称 / 阈值 / 错误计数 / 例数 / 百分比 / 倍数 / 未定。
3. 占位符按「角色 + 该笔记鉴别对」绑定到训练集字段，而不是按数值相等匹配：
   - 轴 C 中位数声称「P1侧中位SMRN=x」→ {{train.side_A.cand_smrn.median}}
   - 轴 A 错误计数「漏报x/误报y」→ {{train.errors.n_miss_real}} / {{train.errors.n_false_alarm}}
   - 轴 E「整例阴/阳错共x例」→ {{train.errors.n_error_records}}
   - 阈值、百分比、倍数、未定 → 无对应训练集字段 → 从渲染文本删除并标记「待核对（无训练集字段）」
4. 渲染文本附「训练集统计（程序填入）」行；方向词（低值/高值、低载量/高载量）与训练集方向冲突时改正并记录。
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
import train_stats_skeleton as TSS  # noqa: E402

OUT_DIR = P.RESULTS / "skeleton_v2"
V1_SKEL = P.RESULTS / "skeleton"

NUM = re.compile(r"(?<![A-Za-z0-9_/.])(?:\d+(?:\.\d+)?|None(?![A-Za-z]))")
CLAUSE_BREAK = "。；;\n"


def iter_text_fields(note: dict):
    dr = note.get("decision_rule") or {}
    yield "decision_rule.text", str(dr.get("text") or "")
    yield "llm_why", str(note.get("llm_why") or "")
    for i, s in enumerate(note.get("shared_similarities") or []):
        yield f"shared_similarities[{i}]", str(s)
    for i, r in enumerate(note.get("interaction_rules") or []):
        if isinstance(r, dict):
            yield f"interaction_rules[{i}].if", str(r.get("if") or "")
            yield f"interaction_rules[{i}].then", str(r.get("then") or "")
        else:
            yield f"interaction_rules[{i}]", str(r)


def _is_ascii_alnum(ch: str) -> bool:
    return bool(ch) and ch.isascii() and ch.isalnum()


def classify_nonstat(text: str, s: int, e: int) -> str | None:
    """返回非统计类别名；统计候选返回 None。"""
    b1 = text[s - 1] if s > 0 else ""
    b2 = text[s - 2] if s > 1 else ""
    a1 = text[e] if e < len(text) else ""
    a2 = text[e + 1] if e + 1 < len(text) else ""
    # 病例编号
    if re.search(r"FDMS$", text[max(0, s - 4):s]):
        return "case_id"
    # 字母-数字名称：IL-6、ESAT-6、CFP-10、TNF-α 类
    if b1 == "-" and _is_ascii_alnum(b2) and not b2.isdigit():
        return "alnum_name"
    if a1 == "-" and _is_ascii_alnum(a2) and a2.isalpha():
        return "alnum_name"
    # 数字后紧跟字母：16S、6A型、10mg/L —— mg/L 是单位，仍算统计；16S / 6B型 是名称
    if a1.isascii() and a1.isalpha():
        tail = text[e:e + 4]
        if re.match(r"S(?![A-Za-z0-9_])", tail) or re.match(r"[AB]型", tail):
            return "alnum_name"
    # 病原名中的「N型」：人副肠孤病毒3型、细环病毒16型
    if re.search(r"[\u4e00-\u9fff]$", b1) and a1 == "型":
        return "pathogen_type_name"
    # 科学计数法 10×10^9/L
    if b1 == "^" or (b1 in "×x*" and b2.isdigit()) or a1 == "^":
        return "sci_notation"
    # 列表编号：行首或 冒号/句号/分号/换行 之后的「数字）」
    if a1 == "）" and (b1 == "" or b1 in "：:。；;\n"):
        return "list_number"
    # 时间窗：数字 + 小时/天；或范围 48-72小时
    if a1 and a1 in "小时天":
        return "time_window"
    if a1 == "-" and re.match(r"-\d+(?:\.\d+)?\s*(?:小时|天)", text[e:e + 12]):
        return "time_window"
    if b1 == "-" and b2.isdigit():
        # 范围右端：看右端后面是否时间单位
        if re.match(r"\s*(?:小时|天)", text[e:e + 4]):
            return "time_window"
    return None


def _clause(text: str, s: int, e: int) -> tuple[int, int, str]:
    a = s
    while a > 0 and text[a - 1] not in CLAUSE_BREAK:
        a -= 1
    b = e
    while b < len(text) and text[b] not in CLAUSE_BREAK:
        b += 1
    return a, b, text[a:b]


def role_of(text: str, s: int, e: int, axis: str) -> dict:
    """统计数字的角色识别。返回 {role, side?, metric?}"""
    pre = text[max(0, s - 30):s]
    post = text[e:e + 12]
    ca, cb, clause = _clause(text, s, e)
    rel = s - ca  # 数字在 clause 中的位置
    # 1) 轴 C：P1/P2 中位数声称（含字面 None）
    if axis == "C" and re.search(r"中位|SMRN", clause):
        side = None
        # 直接前缀：P1侧中位SMRN= / P1侧中位SMRN为 / （标准化…）为 / P2侧= / P2侧为 / P2侧的 / P1= / P2=
        if re.search(r"P1侧(?:中位)?SMRN\s*(?:（[^）]*）)?\s*(?:=|为)\s*$", pre):
            side = "side_A"
        elif re.search(r"P2侧(?:中位SMRN)?\s*(?:=|为|的)\s*$", pre):
            side = "side_B"
        elif re.search(r"(?<![A-Za-z0-9])P1\s*=\s*$", pre):
            side = "side_A"
        elif re.search(r"(?<![A-Za-z0-9])P2\s*=\s*$", pre):
            side = "side_B"
        elif re.search(r"如P1侧$", pre):
            side = "side_A"
        elif re.search(r"如P2侧$", pre):
            side = "side_B"
        elif re.search(r"P1侧（$", pre):
            side = "side_A"
        elif re.search(r"P2侧(?:SMRN中位数)?（$", pre):
            side = "side_B"
        else:
            # 「（A vs B）」：左侧数字属于句中先出现的那一侧
            in_paren_vs = re.search(r"[（(][^（）()]*$", pre) is not None
            if in_paren_vs and re.search(r"差异\s*[（(]\s*$", pre):
                p1pos = clause.find("P1")
                p2pos = clause.find("P2")
                side = "side_B" if (p2pos != -1 and (p1pos == -1 or p2pos < p1pos)) else "side_A"
            elif in_paren_vs and re.search(r"\d(?:\.\d+)?\s*vs\s*$|None\s*vs\s*$", pre):
                # 右端：与左端相反
                left_pre = re.split(r"vs", pre)[0]
                p1pos = clause.find("P1")
                p2pos = clause.find("P2")
                left_is_p2 = p2pos != -1 and (p1pos == -1 or p2pos < p1pos)
                side = "side_A" if left_is_p2 else "side_B"
        if side:
            return {"role": "median_claim", "side": side, "metric": "cand_smrn"}
    # 2) 轴 A：漏报 / 误报计数
    if axis == "A":
        if re.search(r"漏报\s*(?:（|\()?\s*$", pre) and re.match(r"\s*(?:例|次|/)", post):
            return {"role": "error_count", "kind": "miss_real", "field": "train.errors.n_miss_real"}
        if re.search(r"(?:误报|假阳性)\s*(?:（|\()?(?:本案例(?:中)?|如)?\s*$", pre):
            return {"role": "error_count", "kind": "false_alarm", "field": "train.errors.n_false_alarm"}
        if re.search(r"漏报和误报各\s*$", pre):
            return {"role": "error_count", "kind": "miss_eq_fa", "field": "train.errors.n_miss_real"}
    # 3) 轴 E：整例阴/阳错共 x 例
    if axis == "E" and re.search(r"阴/阳错共\s*$", pre):
        return {"role": "error_count", "kind": "axisE", "field": "train.errors.n_error_records"}
    # 4) 轴 R / 其他错误例数
    if re.search(r"(?:在|共)\s*$", pre) and re.match(r"\s*(?:例|个)错误", post):
        return {"role": "error_count", "kind": "axis_errors", "field": "train.errors.n_error_records"}
    if re.search(r"[:：]\s*错\s*$", pre):
        return {"role": "error_count", "kind": "axis_errors", "field": "train.errors.n_error_records"}
    if re.search(r"E1\s*错\s*$", pre) and re.match(r"\s*次", post):
        return {"role": "error_count", "kind": "axis_errors", "field": "train.errors.n_error_records"}
    # 4b) 轴 B：真凶频次 dict
    if axis == "B" and re.search(r"真凶频次\s*\{", clause):
        names = re.findall(r"'([^']+)':\s*$", pre)
        if names:
            return {"role": "culprit_count", "culprit_name": names[-1]}
    # 5) 阈值
    if re.search(r"(?:[<>≤≥]=?|＞|＜)\s*$", pre):
        return {"role": "threshold"}
    if re.search(r"阈值\s*(?:为|=)?\s*$", pre):
        return {"role": "threshold"}
    if re.search(r"介于\s*$", pre) or (b_is_range_right(text, s)):
        return {"role": "threshold_range"}
    if re.search(r"(?:假设|例如|如)\s*$", pre) and re.match(r"\s*(?:-|倍)", post):
        return {"role": "threshold_range"}
    # 6) 百分比 / 倍数
    if post.startswith("%") or post.startswith("％"):
        return {"role": "percent"}
    if re.match(r"\s*倍", post) or re.search(r"\d\s*-\s*$", pre) and re.match(r"\s*倍", text[e:e + 6]):
        return {"role": "fold"}
    # 7) 比值接近 1
    if re.search(r"(?:比值|ratio)\s*(?:接近|约)\s*$", pre, flags=re.IGNORECASE):
        return {"role": "ratio_reference"}
    if re.search(r"NC\s*(?:为|可能为)\s*$", pre):
        return {"role": "nc_value_example"}
    return {"role": "unclassified"}


def b_is_range_right(text: str, s: int) -> bool:
    b1 = text[s - 1] if s > 0 else ""
    b2 = text[s - 2] if s > 1 else ""
    return b1 == "-" and b2.isdigit() or (b1 == "-" and b2 == "." ) or bool(re.search(r"\d\s*-\s*$", text[max(0, s - 3):s]))


def fmt(v) -> str:
    if v is None:
        return "NA"
    if isinstance(v, float):
        if v == int(v):
            return f"{v:.1f}"
        return f"{round(v, 2)}"
    return str(v)


def process_text(field: str, text: str, note: dict, sk: dict, fields: dict) -> dict:
    axis = note.get("axis")
    tokens = []
    for m in NUM.finditer(text):
        s, e = m.start(), m.end()
        ns = classify_nonstat(text, s, e)
        if m.group(0) == "None":
            pre_ = text[max(0, s - 30):s]
            if axis == "C" and re.search(r"(?:中位SMRN|中位数差异（P1|P1)\s*(?:=|为)\s*$", pre_):
                ns = None
            else:
                ns = "none_literal_other"
        tok = {"field": field, "start": s, "end": e, "raw": m.group(0),
               "context": text[max(0, s - 16):e + 12].replace("\n", "⏎")}
        if ns:
            tok.update({"category": "non_stat", "nonstat_type": ns, "action": "keep"})
        else:
            r = role_of(text, s, e, axis)
            tok.update({"category": "stat_candidate", **r})
            bound = None
            if r["role"] == "median_claim" and sk.get("computable"):
                key = f"train.{r['side']}.cand_smrn.median"
                if key in fields and fields[key]["value"] is not None:
                    bound = key
            elif r["role"] == "culprit_count":
                sides = sk.get("sides") or {}
                for sd, kk in (("side_A", "train.culprit.A_gold_any"), ("side_B", "train.culprit.B_gold_any")):
                    lab = (sides.get(sd) or {}).get("label")
                    if lab == r.get("culprit_name") and kk in fields:
                        bound = kk
            elif r["role"] == "error_count":
                key = r.get("field")
                if key in fields and fields[key]["value"] is not None:
                    if r.get("kind") == "miss_eq_fa":
                        k2 = "train.errors.n_false_alarm"
                        if k2 in fields and fields[k2]["value"] == fields[key]["value"]:
                            bound = key
                    else:
                        bound = key
            if bound:
                tv = fields[bound]["value"]
                tok["bound_field"] = bound
                tok["train_value"] = tv
                try:
                    same = abs(float(tok["raw"]) - float(tv)) < 1e-9
                except ValueError:
                    same = False
                tok["check"] = "一致" if same else "不一致"
                tok["action"] = "bind_placeholder"
            else:
                tok["check"] = "无对应训练集字段"
                tok["action"] = "remove_unverified"
        tokens.append(tok)
    return {"field": field, "tokens": tokens}


def render_field(text: str, tokens: list[dict], fields: dict, removals: list) -> tuple[str, str]:
    """返回 (template, rendered)。"""
    tmpl_parts, rend_parts = [], []
    last = 0
    for t in sorted(tokens, key=lambda x: x["start"]):
        tmpl_parts.append(text[last:t["start"]])
        rend_parts.append(text[last:t["start"]])
        if t["action"] == "keep":
            tmpl_parts.append(t["raw"])
            rend_parts.append(t["raw"])
        elif t["action"] == "bind_placeholder":
            ph = "{{" + t["bound_field"] + "}}"
            tmpl_parts.append(ph)
            rend_parts.append(fmt(fields[t["bound_field"]]["value"]))
        else:
            tmpl_parts.append("{{UNVERIFIED_NUM}}")
            rend_parts.append("[待核对数字已删除]")
            removals.append(t)
        last = t["end"]
    tmpl_parts.append(text[last:])
    rend_parts.append(text[last:])
    tmpl = "".join(tmpl_parts)
    rend = "".join(rend_parts)
    return tmpl, rend


SIDE_A_RE = re.compile(r"P1侧|低丰度样本（P1）|(?<![A-Za-z0-9_])P1(?![A-Za-z0-9_]|侧)")
SIDE_B_RE = re.compile(r"P2侧|高丰度样本（P2）|(?<![A-Za-z0-9_])P2(?![A-Za-z0-9_]|侧)")
COND_RE = re.compile(r"若|如果|当.{0,20}时|则|跨越")
DIR_HI_RE = re.compile(r"(?<![低偏])高(?:于|值|载量|丰度)|较高|偏高|升高")
DIR_LO_RE = re.compile(r"(?<![高偏])低(?:于|值|载量|丰度)|较低|偏低")
FLIP = {"高值": "低值", "低值": "高值", "较高": "较低", "较低": "较高", "高于": "低于", "低于": "高于",
        "高载量": "低载量", "低载量": "高载量", "高丰度": "低丰度", "低丰度": "高丰度", "偏高": "偏低", "偏低": "偏高",
        "升高": "降低"}


def _seg_dir(seg: str):
    hi = bool(DIR_HI_RE.search(seg))
    lo = bool(DIR_LO_RE.search(seg))
    if hi and not lo:
        return "high"
    if lo and not hi:
        return "low"
    return None


def _mentions(sent: str):
    """返回 [(pos, side)] 按位置排序的 P1/P2 提及。"""
    ms = [(m.start(), "A") for m in SIDE_A_RE.finditer(sent)]
    ms += [(m.start(), "B") for m in SIDE_B_RE.finditer(sent)]
    return sorted(ms)


_OPP = {"A": "B", "B": "A"}


def _other_side_after(cl: str, pos: int):
    for m in _mentions(cl[pos:]):
        return m[1]
    return None


def _clause_claims(sent: str):
    """返回方向声称列表 {side, dir, clause, word, claim_type}。side 为声称描述的那一侧（A=P1，B=P2）。
    claim_type：描述性声称 / 条件分支 / 错判叙述。"""
    out = []
    clauses = re.split(r"(?<=[，,])", sent)
    prev_subj = None
    sent_has_cond = bool(COND_RE.search(sent))
    sent_err_narr = bool(re.search(r"误判|错判|误报|误认为", sent))
    for cl in clauses:
        mentions = _mentions(cl)
        dm_list = sorted([(m.start(), m.end(), "high", m.group(0)) for m in DIR_HI_RE.finditer(cl)] +
                         [(m.start(), m.end(), "low", m.group(0)) for m in DIR_LO_RE.finditer(cl)])
        for ds, de, d, word in dm_list:
            before = [m for m in mentions if m[0] <= ds]
            after = [m for m in mentions if m[0] >= de]
            side = None
            if before:
                side = before[-1][1]
                obj = _other_side_after(cl, de)
                # 「X 高于/低于 Y」：声称属于主语 X
                if word in ("高于", "低于") and obj and obj != side and re.search(r"(高于|低于)\s*(?:P[12]侧?|低丰度样本（P1）|高丰度样本（P2）)", cl[ds:]):
                    pass
            elif after:
                # 「显著高于P2侧的121.5」：主语在前一小句
                obj = after[0][1]
                if word in ("高于", "低于") and prev_subj and prev_subj != obj:
                    side = prev_subj
                elif sent_has_cond:
                    side = obj  # 「若样本SMRN<5，倾向P1侧（低载量）」
                else:
                    side = obj
            if side is None:
                continue
            if sent_err_narr:
                ctype = "错判叙述"
            elif re.search(r"缺失|未检出", cl):
                ctype = "缺失值解释"
            elif word in ("升高", "降低") and not re.search(r"中位|序列数|SMRN|载量|丰度", cl):
                ctype = "非载量指标方向"
            elif sent_has_cond or re.search(r"interaction", "") :
                ctype = "条件分支"
            else:
                ctype = "描述性声称"
            out.append({"side": side, "dir": d, "clause": cl, "word": word, "claim_type": ctype})
        if mentions:
            prev_subj = mentions[0][1]
    return out


SAMPLE_RULE_RE = re.compile(
    r"若(?:样本)?SMRN\s*(?P<op1>[<>≤≥])\s*(?:\d+(?:\.\d+)?|\{\{[^}]*\}\}|\[待核对数字已删除\])\s*[，,]\s*倾向(?:判定为|判为)?P(?P<s1>[12])侧"
    r"[^；;。]*[；;]\s*若(?:样本)?SMRN\s*(?P<op2>[<>≤≥])\s*(?:\d+(?:\.\d+)?|\{\{[^}]*\}\}|\[待核对数字已删除\])\s*[，,]\s*倾向(?:判定为|判为)?P(?P<s2>[12])侧")


def check_sample_rule_direction(text: str, train_dir: str, field: str = ""):
    """「若样本SMRN<X，倾向P1侧；若SMRN>X，倾向P2侧」型成对规则：低值分支指向的一侧即规则认为的低载量侧。"""
    out = []
    if train_dir not in ("A_gt_B", "A_lt_B"):
        return out
    for m in SAMPLE_RULE_RE.finditer(text):
        op1, s1, op2, s2 = m.group("op1"), m.group("s1"), m.group("op2"), m.group("s2")
        if s1 == s2 or op1[0] == op2[0] or {op1[0], op2[0]} & {"≤", "≥"} and op1[0] == op2[0]:
            continue
        low_side = s1 if op1 in ("<", "≤") else s2
        claimed = "A_lt_B" if low_side == "1" else "A_gt_B"  # 低值分支指向 P1 ⇒ 声称 P1 低
        out.append({"field": field, "sentence": m.group(0), "clause": m.group(0), "side": f"P{low_side}",
                    "word": "低值分支", "claimed_direction": claimed, "train_direction": train_dir,
                    "verdict": "一致" if claimed == train_dir else "不一致", "claim_type": "样本级规则（成对）", "fixed": False})
    return out


def check_direction_claims(text: str, train_dir: str, allow_fix: bool = True, field: str = ""):
    """对轴 C 文本中的 P1/P2 方向性描述，与训练集 cand_smrn 方向比对。
    只自动改正「描述性声称」；条件分支与错判叙述只记录，不改写。"""
    checks = []
    if train_dir not in ("A_gt_B", "A_lt_B"):
        return text, checks
    is_rule_field = field.startswith("interaction_rules")
    out = []
    for sent in re.split(r"(?<=[。；;\n])", text):
        mentions = {m[1] for m in _mentions(sent)}
        new_sent = sent
        if len(mentions) == 2:
            for c in _clause_claims(sent):
                implied_p1 = c["dir"] if c["side"] == "A" else ("low" if c["dir"] == "high" else "high")
                claimed = "A_gt_B" if implied_p1 == "high" else "A_lt_B"
                verdict = "一致" if claimed == train_dir else "不一致"
                ctype = c["claim_type"]
                if is_rule_field and ctype == "描述性声称":
                    ctype = "条件分支"
                rec = {"sentence": sent.strip(), "clause": c["clause"].strip(), "side": "P1" if c["side"] == "A" else "P2",
                       "word": c["word"], "claimed_direction": claimed, "train_direction": train_dir, "verdict": verdict,
                       "claim_type": ctype, "fixed": False}
                if verdict == "不一致" and allow_fix and ctype == "描述性声称":
                    fw = FLIP.get(c["word"])
                    if fw and new_sent.count(c["clause"]) == 1 and c["clause"].count(c["word"]) == 1:
                        new_sent = new_sent.replace(c["clause"], c["clause"].replace(c["word"], fw))
                        rec["fixed"] = True
                        rec["fixed_word"] = fw
                checks.append(rec)
        out.append(new_sent)
    return "".join(out), checks


def stats_line(sk: dict) -> str:
    if not sk.get("computable"):
        return "【无可计算骨架】" + (sk.get("reason_if_not_computable") or "")
    A = sk["sides"]["side_A"]
    B = sk["sides"]["side_B"]
    def part(sd):
        ms = []
        for metric in ("cand_smrn", "gold_reads", "ratio_p1", "case_max_cand_smrn"):
            m = sd["metrics"].get(metric)
            if isinstance(m, dict) and m.get("n"):
                ms.append(f"{metric}中位={fmt(m['median'])}（n={m['n']}）")
        if "n_cases" in sd:
            ms.append(f"病例数={sd['n_cases']}")
        return f"{sd['label']}：" + "，".join(ms)
    dirs = "；".join(f"{k}:{v}" for k, v in sk.get("directions", {}).items())
    er = sk.get("error_records") or {}
    ers = f"E1折外错误记录={er.get('n_error_records')}"
    for k, lab in (("n_miss_real", "漏报"), ("n_false_alarm", "误报")):
        if k in er:
            ers += f"，{lab}={er[k]}"
    return f"【训练集统计（程序从训练集计算填入）】{part(A)}；{part(B)}；方向 {dirs}；{ers}"


def skeletonize_note_v2(note: dict, sk: dict) -> dict:
    n = copy.deepcopy(note)
    fields = sk.get("fields") or {}
    templates, rendered, all_tokens = {}, {}, []
    removals = []
    dir_fixes = []
    dir_unresolved = []
    dir_checks_all = []
    train_dir = (sk.get("directions") or {}).get("cand_smrn")
    for field, text in iter_text_fields(note):
        if not text:
            templates[field] = text
            rendered[field] = text
            continue
        res = process_text(field, text, note, sk, fields)
        tmpl, rend = render_field(text, res["tokens"], fields, removals)
        if note.get("axis") == "C" and train_dir:
            rend, checks = check_direction_claims(rend, train_dir, allow_fix=True, field=field)
            for c in checks:
                c["field"] = field
                c["stage"] = "rendered"
                if c["fixed"]:
                    dir_fixes.append(c)
            # 原文方向声称（数字替换前），供门禁比对
            _, ochecks = check_direction_claims(text, train_dir, allow_fix=False, field=field)
            ochecks += check_sample_rule_direction(text, train_dir, field)
            for c in checks:
                pass
            rchecks = check_sample_rule_direction(rend, train_dir, field)
            dir_unresolved.extend(rchecks and [c for c in rchecks if c["verdict"] == "不一致"] or [])
            for c in ochecks:
                c["field"] = field
                c["stage"] = "original"
            dir_checks_all.extend(ochecks)
            dir_unresolved.extend([c for c in checks if c["verdict"] == "不一致" and not c["fixed"]])
        templates[field] = tmpl
        rendered[field] = rend
        all_tokens.extend(res["tokens"])
    # 训练集统计行（附在 decision_rule.text 渲染后）
    line = stats_line(sk)
    rendered["decision_rule.text"] = (rendered.get("decision_rule.text") or "") + "\n" + line
    # 笔记自带结构化数字 → 待核对
    pending_struct = []
    def walk(obj, prefix):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in ("threshold", "n_support") and isinstance(v, (int, float)) and not isinstance(v, bool):
                    pending_struct.append({"path": f"{prefix}.{k}", "value": v})
                else:
                    walk(v, f"{prefix}.{k}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, f"{prefix}[{i}]")
    walk(note.get("discriminators") or {}, "discriminators")
    n["stats_skeleton_train_v2"] = sk
    n["number_tokens_v2"] = all_tokens
    n["text_templates_v2"] = templates
    n["text_rendered_from_train_skeleton_v2"] = rendered
    n["pending_check_numbers_structured"] = pending_struct
    n["direction_word_fixes"] = dir_fixes
    n["direction_word_unresolved"] = dir_unresolved
    n["direction_checks_original_text"] = dir_checks_all
    return n


def v1_misfire_counts(v1_path: Path, orig_notes: dict) -> dict:
    """统计 v1 模板中的误伤：列表编号、字母-数字名称被替换为占位符。"""
    blob = json.loads(v1_path.read_text(encoding="utf-8"))
    notes = blob["notes"] if isinstance(blob, dict) else blob
    c = collections.Counter()
    examples = collections.defaultdict(list)
    for n in notes:
        o = orig_notes[n["note_id"]]
        for (f, t), (f2, t2) in zip(n["text_templates"].items(), iter_text_fields(o)):
            ph = list(re.finditer(r"\{\{([^}]*)\}\}", t))
            nums = list(NUM.finditer(t2))
            if len(ph) != len(nums):
                c["align_mismatch_fields"] += 1
                continue
            for p, q in zip(ph, nums):
                ns = classify_nonstat(t2, q.start(), q.end())
                if ns in ("list_number", "alnum_name"):
                    c[ns] += 1
                    examples[ns].append({"note_id": n["note_id"], "field": f, "placeholder": p.group(0),
                                         "context": t2[max(0, q.start() - 12):q.end() + 8]})
    return {"counts": dict(c), "examples": examples}


def safe_write(path: Path, text: str):
    if path.exists():
        raise SystemExit(f"拒绝覆盖已有文件：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _as_notes(blob):
    return blob["notes"] if isinstance(blob, dict) and "notes" in blob else blob


def summarize(notes: list[dict]) -> dict:
    c = collections.Counter()
    notes_with_unverified = set()
    notes_with_mismatch = set()
    for n in notes:
        for t in n["number_tokens_v2"]:
            if t["category"] == "non_stat":
                c["non_stat:" + t["nonstat_type"]] += 1
            else:
                c["stat_role:" + t.get("role", "?")] += 1
                if t["action"] == "bind_placeholder":
                    c["bound:" + t["check"]] += 1
                    if t["check"] == "不一致":
                        notes_with_mismatch.add(n["note_id"])
                else:
                    c["removed_unverified"] += 1
                    notes_with_unverified.add(n["note_id"])
    return {
        "n_notes": len(notes),
        "token_counts": dict(c),
        "n_notes_with_unverified_removed": len(notes_with_unverified),
        "n_notes_with_bound_mismatch": len(notes_with_mismatch),
        "notes_with_bound_mismatch": sorted(notes_with_mismatch),
        "n_notes_no_computable_skeleton": sum(1 for n in notes if not n["stats_skeleton_train_v2"].get("computable")),
        "direction_word_fixes": sum(len(n["direction_word_fixes"]) for n in notes),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", type=Path, default=OUT_DIR)
    args = ap.parse_args()
    td = TSS.TrainData()
    pool = _as_notes(json.loads(P.NOTES_POOL80.read_text(encoding="utf-8")))
    acc = _as_notes(json.loads(P.NOTES_ACCEPTED11.read_text(encoding="utf-8")))
    acc_ids = [n["note_id"] for n in acc]
    orig = {n["note_id"]: n for n in pool}

    out_pool = []
    for n in pool:
        sk = TSS.build_note_skeleton(n, td)
        sk["fields"] = TSS.flat_fields(sk)
        out_pool.append(skeletonize_note_v2(n, sk))
    out_acc = [n for n in out_pool if n["note_id"] in set(acc_ids)]

    v1_pool = v1_misfire_counts(V1_SKEL / "notes_pool80_skeletonized.json", orig)
    v1_acc = v1_misfire_counts(V1_SKEL / "notes_accepted11_skeletonized.json", orig)

    def v2_misfire(notes):
        c = collections.Counter()
        for n in notes:
            for t in n["number_tokens_v2"]:
                if t["category"] == "non_stat" and t["nonstat_type"] in ("list_number", "alnum_name") and t["action"] != "keep":
                    c[t["nonstat_type"]] += 1
        return {"list_number": c["list_number"], "alnum_name": c["alnum_name"]}

    summary = {
        "pool80": summarize(out_pool),
        "accepted11": summarize(out_acc),
        "misfire_before_after": {
            "definition": "误伤=列表编号（行首或冒号/句号/分号/换行后的「数字）」）或字母-数字名称（IL-6、ESAT-6、CFP-10）中的数字被替换成占位符",
            "v1_pool80": v1_pool["counts"],
            "v2_pool80": v2_misfire(out_pool),
            "v1_accepted11": v1_acc["counts"],
            "v2_accepted11": v2_misfire(out_acc),
        },
        "api_calls": 0,
        "test_split_read": False,
    }
    safe_write(args.outdir / "notes_pool80_skeleton_v2.json", json.dumps({"n_notes": len(out_pool), "notes": out_pool}, ensure_ascii=False, indent=1))
    safe_write(args.outdir / "notes_accepted11_skeleton_v2.json", json.dumps({"n_notes": len(out_acc), "notes": out_acc}, ensure_ascii=False, indent=1))
    # 待核对数字清单
    pend = []
    for n in out_pool:
        for t in n["number_tokens_v2"]:
            if t["category"] == "stat_candidate":
                pend.append({"note_id": n["note_id"], "axis": n.get("axis"), **{k: t.get(k) for k in (
                    "field", "raw", "context", "role", "side", "action", "bound_field", "train_value", "check")}})
        for p in n["pending_check_numbers_structured"]:
            pend.append({"note_id": n["note_id"], "axis": n.get("axis"), "field": p["path"], "raw": p["value"],
                         "role": "note_structured_threshold", "action": "pending_check_only"})
    safe_write(args.outdir / "pending_numbers_v2.json", json.dumps(pend, ensure_ascii=False, indent=1))
    safe_write(args.outdir / "misfire_v1_examples.json", json.dumps({"pool80": v1_pool["examples"], "accepted11": v1_acc["examples"]}, ensure_ascii=False, indent=1))
    safe_write(args.outdir / "skeleton_v2_summary.json", json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
