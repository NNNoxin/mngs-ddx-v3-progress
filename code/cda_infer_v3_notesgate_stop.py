"""DDx v3 第 1 条优化：严格输出格式 + 解析失败重试一次 + 失败单独记录 + 不再静默回退。

相对 DDx_v2_实验/code/cda_infer_v2.py（原件只读，不修改）的改动：
1. 严格输出约定：PROMPT 里写死必填键、类型、枚举值；validate_answer() 按约定校验。
   - 硬错误（不是单个 JSON 对象 / 缺必填键 / 键类型错）=> 判定解析失败，触发重试。
   - 软违规（单位不在任务里、枚举值越界、置信度越界、未询问的轴给了答案、引用了未提供的笔记）
     => 丢弃该条目并写入 schema_warnings，病例状态仍为 called_ok，但可审计。
2. 解析失败重试一次：第二次用更短、更强约束的系统提示 RETRY_SYS，并告知上一次失败原因，
   温度 0；仍经 v2 的 llm_client.LLMClient 发请求（每次 HTTP 请求单独计入预算）。
3. 失败单独记录：<outdir>/parse_failures.jsonl，每行含 sid、两次原始响应、两次失败原因。
4. 不再静默回退：每个病例有独立状态字段 llm_status：
   called_ok / skipped_by_design / parse_fail / call_error。
   parse_fail 与 call_error 仍保留 E1 结果作兜底预测，但 fallback="E1"、needs_review=True、
   summary 以 CDAv3_LLM_PARSE_FAIL / CDAv3_LLM_CALL_ERROR 开头，绝不写成成功。
   v2 把「按设计根本没调用」写成 CDAv2_PARSE_FAIL 的问题在这里改为 skipped_by_design。
5. 断点续跑只复用 called_ok / skipped_by_design 且 prompt_version 相同的记录；失败病例会重跑。

决策逻辑（轴 A/B/C 加权、轴 E 条件压弱 P2、轴 R）与 v2 完全一致，见 apply_answer()；
本条只改调用、解析与状态，不改临床判定规则。
API key 只经 v2 llm_client 从环境变量读取，本文件不读不打印 key。
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa: E402

sys.path.insert(0, str(P.V2_CODE))
from ontology import load_units, select_for_prompt, canonicalize, expand_aliases  # noqa: E402
from evidence import load_clin  # noqa: E402
from notes_v2 import render_notes_v2  # noqa: E402
import notes_v3 as N3  # noqa: E402  门禁白名单检索
import budget_v3 as BV3  # noqa: E402  停止线 3320
from lab_features import case_lab_temporal, render_lab_temporal  # noqa: E402
import math  # noqa: E402

# 以下 4 项逐字复制自 cda_infer_v2.py L14-56（不 import cda_infer_v2，避免离线重放时导入 openai/llm_client）
DEFAULT_WEIGHTS = {
    'A_real': 0.8, 'A_bg': 0.8,
    'C_P1': 1.0, 'C_P2': 0.3,
    'B_win': 0.6, 'B_lose': 0.4,
    'E_neg_suppress_P2': 0.0,  # replaced by conditional logic
}


def logit(p, eps=1e-6):
    p = min(max(p, eps), 1 - eps)
    return math.log(p / (1 - p))


def sigmoid(x):
    if x >= 0:
        z = math.exp(-x); return 1 / (1 + z)
    z = math.exp(x); return z / (1 + z)


def case_text_v2(sid, clin, units, use_clinical=True, use_lab=True):
    row = clin.get(sid, {}) if use_clinical else {}
    lines = [f"病例 {sid}"]
    if use_clinical:
        lines += [f"主诉: {(row.get('主诉') or '')[:400]}",
                  f"入院诊断: {(row.get('入院诊断-病程录') or '')[:600]}"]
    if use_lab:
        lines.append(render_lab_temporal(case_lab_temporal(sid)))
    lines.append("候选单位(按比值)：")
    for u in select_for_prompt(units, 30):
        lines.append(f"  {u.key}: SMRN={u.smrn:g} NC={u.nc:g} cov={u.cov:.3g} "
                     f"ratio={(u.smrn+1)/(u.nc+1):.2f} type={u.type}")
    return "\n".join(lines)

PROMPT_VERSION = "v3-strict-1"

# ---------------- 严格输出约定 ----------------
REQUIRED_KEYS = ("axis_A", "axis_C", "axis_B", "axis_E", "axis_R", "used_note_ids")
ENUM_A = {"real", "background"}
ENUM_C = {"P1", "P2"}
ENUM_B = {"A", "B"}
ENUM_E = {"negative", "weakpos"}
ENUM_R = {"P1_only", "P2_only", "P1+P2", "multi_P1", "negative"}

STRICT_SYS = """你是 mNGS 鉴别诊断助手，只做任务JSON里列出的对比判断，不写报告。
输出规则（违反任一条即视为无效输出）：
1) 只输出一个 JSON 对象，不要代码块标记、不要任何解释文字；
2) 必须且只能包含 6 个键：axis_A, axis_C, axis_B, axis_E, axis_R, used_note_ids；
3) axis_A/axis_C/axis_B 必须是数组；任务里该轴是 [] 时输出 []；只回答任务里列出的单位，unit 原样照抄；
4) axis_E/axis_R：任务里为 null 时输出 null；不为 null 时输出对象；
5) 枚举值只能取：axis_A.winner ∈ {real, background}；axis_C.winner ∈ {P1, P2}；
   axis_B.winner ∈ {A, B}；axis_E.winner ∈ {negative, weakpos}；
   axis_R.winner ∈ {P1_only, P2_only, P1+P2, multi_P1, negative}；
6) confidence 是 0 到 1 之间的数字；why_winner / why_not_other 各不超过 40 个汉字；
7) used_note_ids 是数组，只能含 available_note_ids 里的 note_id，可为空数组；
8) 不得编造候选表里没有的单位；临床判断须符合医学常识（定植/污染与感染要区分）。"""

RETRY_SYS = """上一次输出无效。只输出一个 JSON 对象，无代码块、无解释。
必含且仅含 6 个键：axis_A(数组), axis_C(数组), axis_B(数组), axis_E(对象或null), axis_R(对象或null), used_note_ids(数组)。
任务里为 [] 的轴输出 []，为 null 的轴输出 null。winner 只能取任务说明的枚举值；confidence 为 0-1 数字；
why_winner / why_not_other 可留空字符串以缩短输出。"""

SCHEMA_TEXT = (
    '{"axis_A":[{"unit":"<任务中的unit>","winner":"real|background","confidence":0.0,"why_winner":"","why_not_other":""}],'
    '"axis_C":[{"unit":"<任务中的unit>","winner":"P1|P2","confidence":0.0,"why_winner":"","why_not_other":""}],'
    '"axis_B":[{"A":"<unit>","B":"<unit>","winner":"A|B","confidence":0.0,"why_winner":"","why_not_other":""}],'
    '"axis_E":{"winner":"negative|weakpos","confidence":0.0,"why_winner":"","why_not_other":""} 或 null,'
    '"axis_R":{"winner":"P1_only|P2_only|P1+P2|multi_P1|negative","confidence":0.0} 或 null,'
    '"used_note_ids":[]}'
)


def strict_parse(txt):
    """返回 (obj 或 None, info)。只允许去掉首尾代码围栏；不做截断修补，不从文字中抠 JSON。"""
    info = {"fence_stripped": False, "error": None}
    if txt is None or not str(txt).strip():
        info["error"] = "empty_response"
        return None, info
    t = str(txt).strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
        info["fence_stripped"] = True
    try:
        obj = json.loads(t)
    except Exception as e:  # noqa: BLE001
        info["error"] = f"json_decode_error: {str(e)[:120]}"
        return None, info
    if not isinstance(obj, dict):
        info["error"] = f"top_level_not_object: {type(obj).__name__}"
        return None, info
    return obj, info


def _num(x):
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    return None


def validate_answer(ans: dict, tasks: dict):
    """返回 (hard_errors, warnings, clean)。hard_errors 非空 => 解析失败。"""
    hard, warn = [], []
    missing = [k for k in REQUIRED_KEYS if k not in ans]
    if missing:
        hard.append(f"missing_keys:{','.join(missing)}")
    for k in ("axis_A", "axis_C", "axis_B"):
        if k in ans and not isinstance(ans[k], list):
            hard.append(f"{k}_not_array:{type(ans[k]).__name__}")
    for k in ("axis_E", "axis_R"):
        if k in ans and not (ans[k] is None or isinstance(ans[k], dict)):
            hard.append(f"{k}_not_object_or_null:{type(ans[k]).__name__}")
    if "used_note_ids" in ans and not isinstance(ans["used_note_ids"], list):
        hard.append(f"used_note_ids_not_array:{type(ans['used_note_ids']).__name__}")
    extra = [k for k in ans if k not in REQUIRED_KEYS]
    if extra:
        warn.append(f"extra_keys_ignored:{','.join(extra)}")
    if hard:
        return hard, warn, None

    task_units_A = {r["unit"] for r in tasks.get("axis_A") or []}
    task_units_C = {r["unit"] for r in tasks.get("axis_C") or []}
    task_pairs = {(r["A"]["unit"], r["B"]["unit"]) for r in tasks.get("axis_B") or []}
    clean = {"axis_A": [], "axis_C": [], "axis_B": [], "axis_E": None, "axis_R": None, "used_note_ids": []}

    def conf_of(row, where):
        if "confidence" not in row or row.get("confidence") is None:
            warn.append(f"{where}:confidence_missing_default_0.5")
            return 0.5
        c = _num(row.get("confidence"))
        if c is None:
            warn.append(f"{where}:confidence_not_number_dropped")
            return None
        if not (0.0 <= c <= 1.0):
            warn.append(f"{where}:confidence_out_of_range_dropped:{c}")
            return None
        return c

    for axis, units, enum in (("axis_A", task_units_A, ENUM_A), ("axis_C", task_units_C, ENUM_C)):
        rows = ans[axis]
        if not units and rows:
            warn.append(f"{axis}:answered_but_not_asked_dropped:{len(rows)}")
            continue
        for i, row in enumerate(rows):
            w = f"{axis}[{i}]"
            if not isinstance(row, dict):
                warn.append(f"{w}:not_object_dropped"); continue
            if row.get("unit") not in units:
                warn.append(f"{w}:unit_not_in_task_dropped"); continue
            if row.get("winner") not in enum:
                warn.append(f"{w}:winner_not_in_enum_dropped:{row.get('winner')}"); continue
            c = conf_of(row, w)
            if c is None:
                continue
            clean[axis].append({**row, "confidence": c})
        asked_missing = units - {r["unit"] for r in clean[axis]}
        if asked_missing:
            warn.append(f"{axis}:asked_units_unanswered:{len(asked_missing)}")

    rows = ans["axis_B"]
    if not task_pairs and rows:
        warn.append(f"axis_B:answered_but_not_asked_dropped:{len(rows)}")
    else:
        for i, row in enumerate(rows):
            w = f"axis_B[{i}]"
            if not isinstance(row, dict):
                warn.append(f"{w}:not_object_dropped"); continue
            a, b = row.get("A"), row.get("B")
            if isinstance(a, dict): a = a.get("unit")
            if isinstance(b, dict): b = b.get("unit")
            if (a, b) not in task_pairs and (b, a) not in task_pairs:
                warn.append(f"{w}:pair_not_in_task_dropped"); continue
            if row.get("winner") not in ENUM_B:
                warn.append(f"{w}:winner_not_in_enum_dropped:{row.get('winner')}"); continue
            c = conf_of(row, w)
            if c is None:
                continue
            clean["axis_B"].append({**row, "A": a, "B": b, "confidence": c})

    for axis, enum in (("axis_E", ENUM_E), ("axis_R", ENUM_R)):
        asked = tasks.get(axis) is not None
        v = ans[axis]
        if v is None:
            if asked:
                warn.append(f"{axis}:asked_but_null")
            continue
        if not asked:
            warn.append(f"{axis}:answered_but_not_asked_dropped")
            continue
        if v.get("winner") not in enum:
            warn.append(f"{axis}:winner_not_in_enum_dropped:{v.get('winner')}")
            continue
        c = conf_of(v, axis)
        if c is None:
            continue
        clean[axis] = {**v, "confidence": c}

    offered = set(tasks.get("available_note_ids") or [])
    used = []
    for x in ans["used_note_ids"]:
        if isinstance(x, str) and x in offered:
            used.append(x)
        else:
            warn.append(f"used_note_ids:not_offered_dropped:{str(x)[:40]}")
    clean["used_note_ids"] = used
    return hard, warn, clean


class CDASystemV3:
    """路由、任务构造与 v2 相同；调用/解析/状态改为严格版本。"""

    def __init__(self, evidence, notes_blob, client=None, weights=None, gray_lo=None, gray_hi=None,
                 use_notes=True, use_clinical=True, use_lab=True, failure_log: Path | None = None,
                 budget=None, fold_of=None):
        self.ev = evidence
        self.notes = notes_blob
        self.client = client  # 离线重放 / 估算时为 None，绝不发请求
        self.w = dict(DEFAULT_WEIGHTS)
        if weights:
            self.w.update(weights)
        self.use_notes, self.use_clinical, self.use_lab = use_notes, use_clinical, use_lab
        t = evidence.t_p1
        self.gray_lo = gray_lo if gray_lo is not None else max(0.01, t * 0.4)
        self.gray_hi = gray_hi if gray_hi is not None else min(0.95, t * 2.5 + 0.15)
        self.alias = expand_aliases()
        self.clin = load_clin()
        self.call_log = []
        self.failure_log = failure_log
        self.budget = budget            # budget_v3.BudgetV3；None = 不启用停止线（仅离线/估算）
        self.fold_of = fold_of or {}
        self.stop_events = []
        self._stop_lock = threading.Lock()
        self._lock = threading.Lock()

    # ---------- 路由与任务（与 v2 predict_one 前半段逐行等价） ----------
    def build_request(self, sid, base_pred):
        units = load_units(sid, aggregate=True)
        score_map = base_pred["scores"]
        items = []
        for u in units:
            sc = score_map.get(u.key) or score_map.get(canonicalize(u.key, self.alias))
            p1 = float(sc["p_p1"]) if sc else 0.0
            pa = float(sc["p_any"]) if sc else 0.0
            items.append((u, p1, pa))
        gray, high = [], []
        for u, p1, pa in items:
            if self.gray_lo <= p1 <= self.gray_hi:
                gray.append((u, p1, pa))
            if p1 >= self.ev.t_p1:
                high.append((u, p1, pa))
        gray = sorted(gray, key=lambda x: -abs(x[1] - self.ev.t_p1))[:4]
        theta0 = {u.key: logit(p1) for u, p1, pa in items}
        high_keys = sorted({u.key for u, _, _ in high} | {u.key for u, _, _ in gray},
                           key=lambda k: -theta0.get(k, 0))[:4]
        umap = {u.key: u for u, _, _ in items}
        pairs_b = []
        for i in range(len(high_keys)):
            for j in range(i + 1, len(high_keys)):
                pairs_b.append((high_keys[i], high_keys[j]))
        pairs_b = pairs_b[:3]
        note_keys = [u.key for u, _, _ in gray] + [k for pr in pairs_b for k in pr]
        ns = N3.retrieve_notes_v3(self.notes, set(note_keys), top_k=8) if self.use_notes else []
        nt = render_notes_v2(ns) if self.use_notes else "（无笔记）"
        note_ids = [n["note_id"] for n in ns]
        N3.assert_notes_allowed(note_ids)  # 门禁断言：违反即抛 NoteGateViolation，不跳过
        max_p1 = max((p1 for _, p1, _ in items), default=0)
        max_any = max((pa for _, _, pa in items), default=0)
        ask_E = (max_p1 < self.ev.t_p1 * 1.2 and max_any < self.ev.t_any * 1.3)
        ask_R = ask_E or (sum(1 for _, p1, _ in items if p1 >= self.ev.t_p1) >= 2)
        tasks = {"axis_A": [], "axis_C": [], "axis_B": [], "axis_E": None, "axis_R": None,
                 "available_note_ids": note_ids}
        for u, p1, pa in gray:
            row = {"unit": u.key, "smrn": u.smrn, "nc": u.nc,
                   "ratio": round((u.smrn + 1) / (u.nc + 1), 3), "p_p1": round(p1, 4), "type": u.type}
            tasks["axis_A"].append(dict(row))
            tasks["axis_C"].append(dict(row))
        for a, b in pairs_b:
            ua, ub = umap[a], umap[b]
            tasks["axis_B"].append({
                "A": {"unit": a, "smrn": ua.smrn, "nc": ua.nc, "ratio": round((ua.smrn + 1) / (ua.nc + 1), 3), "type": ua.type},
                "B": {"unit": b, "smrn": ub.smrn, "nc": ub.nc, "ratio": round((ub.smrn + 1) / (ub.nc + 1), 3), "type": ub.type},
            })
        if ask_E:
            tasks["axis_E"] = {"question": "negative_or_weakpos"}
        if ask_R:
            tasks["axis_R"] = {"question": "P1_only|P2_only|P1+P2|multi_P1|negative"}
        need_call = bool(gray or pairs_b or ask_E or ask_R)
        ctxt = case_text_v2(sid, self.clin, units, self.use_clinical, self.use_lab) if need_call else None
        return {"sid": sid, "items": items, "gray": gray, "pairs_b": pairs_b, "ask_E": ask_E,
                "ask_R": ask_R, "tasks": tasks, "note_ids": note_ids, "nt": nt, "ctxt": ctxt,
                "need_call": need_call, "score_map": score_map}

    def messages(self, req, retry_reason=None):
        N3.assert_notes_allowed(list(req["note_ids"]) + list(req["tasks"].get("available_note_ids") or []))
        user = (f"{req['ctxt']}\n\n相关对比笔记（引用 note_id）：\n{req['nt']}\n\n"
                f"任务JSON：{json.dumps(req['tasks'], ensure_ascii=False)}\n"
                f"严格按此结构输出一个JSON：{SCHEMA_TEXT}")
        if retry_reason is None:
            return [{"role": "system", "content": STRICT_SYS}, {"role": "user", "content": user}]
        return [{"role": "system", "content": RETRY_SYS},
                {"role": "user", "content": f"上一次失败原因：{retry_reason}\n\n{user}"}]

    # ---------- 判定逻辑（与 v2 predict_one 后半段一致） ----------
    def apply_answer(self, req, ans):
        items = req["items"]
        theta = {u.key: logit(p1) for u, p1, pa in items}
        theta_any = {u.key: logit(pa) for u, p1, pa in items}
        w = self.w
        ans = ans or {}
        for row in ans.get("axis_A") or []:
            u = row.get("unit"); conf = float(row.get("confidence") or 0.5)
            if u not in theta: continue
            if row.get("winner") == "real":
                theta[u] += w["A_real"] * conf
                theta_any[u] = theta_any.get(u, 0) + 0.5 * conf
            elif row.get("winner") == "background":
                theta[u] -= w["A_bg"] * conf
                theta_any[u] = theta_any.get(u, 0) - 0.5 * conf
        for row in ans.get("axis_C") or []:
            u = row.get("unit"); conf = float(row.get("confidence") or 0.5)
            if u not in theta: continue
            if row.get("winner") == "P1":
                theta[u] += w["C_P1"] * conf
            elif row.get("winner") == "P2":
                theta[u] -= w["C_P2"] * conf
        for row in ans.get("axis_B") or []:
            a, b = row.get("A"), row.get("B")
            conf = float(row.get("confidence") or 0.5)
            if row.get("winner") == "A" and a in theta and b in theta:
                theta[a] += w["B_win"] * conf; theta[b] -= w["B_lose"] * conf
            elif row.get("winner") == "B" and a in theta and b in theta:
                theta[b] += w["B_win"] * conf; theta[a] -= w["B_lose"] * conf
        ae, ar = ans.get("axis_E"), ans.get("axis_R")
        case_gate_hint = ae.get("winner") if isinstance(ae, dict) else None
        pattern_hint = ar.get("winner") if isinstance(ar, dict) else None
        ann = []
        for u, p1, pa in items:
            th = theta.get(u.key, logit(p1))
            p_final = sigmoid(th)
            p_any_final = sigmoid(theta_any.get(u.key, logit(pa)))
            if p_final >= self.ev.t_p1:
                lab = "P1"
            elif p_any_final >= self.ev.t_any or pa >= self.ev.t_any:
                lab = "P2"
            else:
                continue
            if case_gate_hint == "negative" and lab == "P2":
                ratio = (u.smrn + 1) / (u.nc + 1)
                if p_final < self.ev.t_p1 and ratio < 8 and u.smrn < 30:
                    continue
            ann.append({"species": u.key, "label": lab, "confidence": p_final,
                        "rationale": f"CDAv3 theta={th:.2f} p={p_final:.3f} evP1={p1:.3f}",
                        "p_p1": p_final, "type": u.type, "smrn": u.smrn, "nc": u.nc})
        p1s = [a for a in ann if a["label"] == "P1"]
        p2s = [a for a in ann if a["label"] == "P2"]
        gate = "P1_positive" if p1s else ("P2_only" if p2s else "negative")
        if pattern_hint == "negative" and not p1s:
            strong_p2 = [a for a in ann if a["label"] == "P2" and a["confidence"] >= self.ev.t_p1 * 0.9]
            if not strong_p2:
                ann = [a for a in ann if a["label"] != "P2"]
                gate = "negative"
        return {"gate": gate, "annotations": ann, "E": case_gate_hint, "R": pattern_hint}

    # ---------- 调用：严格解析 + 重试一次 + 失败单独记录 ----------
    def _one_attempt(self, req, retry_reason, attempt):
        msg = self.messages(req, retry_reason)
        meta = {"sid": req["sid"], "attempt": attempt, "prompt_version": PROMPT_VERSION,
                "n_gray": len(req["gray"]), "n_B": len(req["pairs_b"]), "ask_E": req["ask_E"], "v3": True}
        # 走 v2 llm_client：json_mode=False => 不触发 llm_client 内部的「解析失败静默再请求」循环，
        # 解析与重试完全由本文件控制；网络 5xx/429 的传输重试仍由 llm_client 负责。
        if self.budget is not None:
            try:
                self.budget.charge(1)
            except BV3.BudgetStopLine as e:
                with self._stop_lock:
                    self.stop_events.append({
                        "sid": req["sid"], "fold": self.fold_of.get(req["sid"]), "attempt": attempt,
                        "budget_used": self.budget.used, "stop_line": self.budget.limit,
                        "time": time.strftime("%Y-%m-%d %H:%M:%S%z"), "reason": str(e)})
                raise
        txt = self.client.chat(msg, json_mode=False, temperature=(0.3 if attempt == 1 else 0.0),
                               max_tokens=3000 if attempt == 1 else 2000, meta=meta)
        obj, info = strict_parse(txt)
        if obj is None:
            return txt, None, [info["error"]], [], info
        hard, warn, clean = validate_answer(obj, req["tasks"])
        return txt, clean, hard, warn, info

    def _record_failure(self, rec):
        if self.failure_log is None:
            return
        with self._lock:
            self.failure_log.parent.mkdir(parents=True, exist_ok=True)
            with self.failure_log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def resolve(self, req, raw1=None, raw2=None, offline=False):
        """返回 (status, clean_ans, detail)。offline=True 时只用给定的原始响应，不发请求。"""
        if not req["need_call"]:
            return "skipped_by_design", None, {"skip_stage": "predict", "n_attempts": 0}
        attempts = []
        try:
            for attempt in (1, 2):
                reason = None if attempt == 1 else "; ".join(attempts[-1]["errors"])[:300]
                if offline:
                    raw = raw1 if attempt == 1 else raw2
                    if raw is None:
                        break
                    obj, info = strict_parse(raw)
                    if obj is None:
                        hard, warn, clean = [info["error"]], [], None
                    else:
                        hard, warn, clean = validate_answer(obj, req["tasks"])
                    txt = raw
                else:
                    txt, clean, hard, warn, info = self._one_attempt(req, reason, attempt)
                attempts.append({"attempt": attempt, "raw": txt, "errors": hard, "warnings": warn,
                                 "fence_stripped": info.get("fence_stripped")})
                if not hard:
                    return "called_ok", clean, {"n_attempts": attempt, "schema_warnings": warn,
                                                "fence_stripped": info.get("fence_stripped")}
        except Exception as e:  # noqa: BLE001
            if e.__class__.__name__ in ("BudgetExhausted", "BudgetStopLine"):
                raise
            rec = {"sid": req["sid"], "status": "call_error", "error": f"{type(e).__name__}: {str(e)[:300]}",
                   "attempts": attempts, "prompt_version": PROMPT_VERSION, "time": time.time()}
            self._record_failure(rec)
            return "call_error", None, {"n_attempts": len(attempts) + 1, "error": rec["error"]}
        rec = {"sid": req["sid"], "status": "parse_fail",
               "raw_attempt1": attempts[0]["raw"] if attempts else None,
               "raw_attempt2": attempts[1]["raw"] if len(attempts) > 1 else None,
               "errors_attempt1": attempts[0]["errors"] if attempts else None,
               "errors_attempt2": attempts[1]["errors"] if len(attempts) > 1 else None,
               "prompt_version": PROMPT_VERSION, "time": time.time()}
        self._record_failure(rec)
        return "parse_fail", None, {"n_attempts": len(attempts)}

    def finalize(self, req, status, clean, detail):
        res = self.apply_answer(req, clean)
        tr = {"gray": [u.key for u, _, _ in req["gray"]], "B": req["pairs_b"], "E": res["E"], "R": res["R"],
              "ask_E": req["ask_E"], "ask_R": req["ask_R"], "need_call": req["need_call"],
              "llm_ok": status == "called_ok", "offered_note_ids": req["note_ids"],
              "used_note_ids": (clean or {}).get("used_note_ids") or []}
        head = {"called_ok": "CDAv3", "skipped_by_design": "CDAv3_SKIPPED_BY_DESIGN",
                "parse_fail": "CDAv3_LLM_PARSE_FAIL", "call_error": "CDAv3_LLM_CALL_ERROR"}[status]
        fallback = "E1" if status in ("parse_fail", "call_error") else None
        return {"gate": res["gate"], "annotations": res["annotations"],
                "summary": f"{head} gray={len(tr['gray'])} B={len(tr['B'])} E={tr['E']} R={tr['R']}",
                "llm_status": status, "fallback": fallback,
                "needs_review": status in ("parse_fail", "call_error"),
                "prompt_version": PROMPT_VERSION, "llm_detail": detail, "trace": tr,
                "scores": req["score_map"]}

    def predict_one(self, sid, base_pred):
        req = self.build_request(sid, base_pred)
        status, clean, detail = self.resolve(req)
        if status == "called_ok":
            self.call_log.append({"sid": sid, "ans": clean, "note_ids": req["note_ids"]})
        return self.finalize(req, status, clean, detail)


def route_need(sys3: CDASystemV3, base_preds: dict, case_ids):
    """与 v2 run_cda_v2 的病例级路由相同。"""
    need = []
    t = sys3.ev.t_p1
    for sid in case_ids:
        vals = list((base_preds[sid].get("scores") or {}).values())
        if not vals:
            need.append(sid); continue
        max_p1 = max(v["p_p1"] for v in vals)
        n_high = sum(1 for v in vals if v["p_p1"] >= t)
        if (sys3.gray_lo <= max_p1 <= sys3.gray_hi) or n_high >= 2 or max_p1 < t:
            need.append(sid)
    return need


def skipped_route_pred(base_pred):
    p = dict(base_pred)
    p["llm_status"] = "skipped_by_design"
    p["llm_detail"] = {"skip_stage": "route", "n_attempts": 0}
    p["fallback"] = None
    p["needs_review"] = False
    p["prompt_version"] = PROMPT_VERSION
    return p


def run_cda_v3_stop(out_dir: Path, evidence, notes_blob, case_ids, base_preds, threads=4,
                   resume_from: Path | None = None, budget_used_start: int | None = None,
                   fold_of: dict | None = None, stage: str = "item1", client=None):
    """真实推断入口（会调用大模型），带停止线 3320。out_dir 必须不存在。
    budget_used_start：当前累计 API 用量，由调用方给出（不读取 v2 的 results/api_budget.json）。
    到停止线：不再发请求；未完成病例标 llm_status=not_run_budget（保留 E1 预测、needs_review=True），
    写 <outdir>/budget_stop.json。"""
    if budget_used_start is None:
        raise SystemExit("必须显式给出 budget_used_start（当前累计用量）")
    if client is None:
        from llm_client import LLMClient  # 延迟导入
        client = LLMClient(run_tag=f"v3_{Path(out_dir).name}")
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out_dir}")
    out_dir.mkdir(parents=True)
    budget = BV3.BudgetV3(budget_used_start)
    sys3 = CDASystemV3(evidence, notes_blob, client, failure_log=out_dir / "parse_failures.jsonl",
                       budget=budget, fold_of=fold_of)
    need = set(route_need(sys3, base_preds, case_ids))
    preds = {sid: skipped_route_pred(base_preds[sid]) for sid in case_ids if sid not in need}
    todo = [s for s in case_ids if s in need]
    stopped = False
    with ThreadPoolExecutor(max_workers=threads) as ex:
        futs = {ex.submit(sys3.predict_one, sid, base_preds[sid]): sid for sid in todo}
        for fut in as_completed(futs):
            sid = futs[fut]
            try:
                preds[sid] = fut.result()
            except Exception as e:  # noqa: BLE001
                if e.__class__.__name__ in ("BudgetStopLine", "BudgetExhausted"):
                    stopped = True
                    continue
                raise
    not_run = []
    for sid in todo:
        if sid not in preds:
            p = dict(base_preds[sid])
            p["llm_status"] = "not_run_budget"
            p["fallback"] = "E1"
            p["needs_review"] = True
            p["prompt_version"] = PROMPT_VERSION
            p["summary"] = "CDAv3_NOT_RUN_BUDGET"
            preds[sid] = p
            not_run.append(sid)
    from collections import Counter
    summ = {"n": len(preds), "status": dict(Counter(p.get("llm_status") for p in preds.values())),
            "prompt_version": PROMPT_VERSION, "budget_used_start": budget_used_start,
            "budget_used_end_local_counter": budget.used, "stop_line": budget.limit, "stopped": stopped}
    if stopped or not_run:
        ev = sys3.stop_events[0] if sys3.stop_events else {}
        order = {s: i for i, s in enumerate(todo)}
        stop = {
            "stage": stage,
            "stopped_at_sid": ev.get("sid"),
            "fold": ev.get("fold"),
            "attempt_refused": ev.get("attempt"),
            "stopped_at_index_in_stage": order.get(ev.get("sid")),
            "budget_used_at_stop": ev.get("budget_used", budget.used),
            "budget_used_start": budget_used_start,
            "stop_line": budget.limit,
            "time": ev.get("time") or time.strftime("%Y-%m-%d %H:%M:%S%z"),
            "reason": "budget_stop_line",
            "n_done_called": sum(1 for s in todo if preds[s].get("llm_status") in ("called_ok", "parse_fail", "call_error")),
            "n_total_in_stage": len(todo),
            "n_not_run_budget": len(not_run),
            "pending_sids": sorted(not_run),
            "all_stop_events": sys3.stop_events,
            "note": "并发执行：stopped_at_sid 是第一个被停止线拒绝的请求所属病例；其后已在途的请求可能仍完成。",
        }
        (out_dir / "budget_stop.json").write_text(json.dumps(stop, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "preds.json").write_text(json.dumps(preds, ensure_ascii=False), encoding="utf-8")
    (out_dir / "call_log.json").write_text(json.dumps(sys3.call_log, ensure_ascii=False), encoding="utf-8")
    (out_dir / "status_summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_dir



# ---- 本副本说明 ----
# cda_infer_v3_notesgate = cda_infer_v3 的副本 + 门禁白名单检索与断言（原文件 cda_infer_v3.py 不改）。
#
# 改动仅 3 处：
#  1) import：retrieve_notes_v2 换成 notes_v3.retrieve_notes_v3（只放第 3 条门禁通过的笔记，sha 校验，医学排除炎症笔记）；
#  2) build_request 拼提示词处：检索后调用 N3.assert_notes_allowed(note_ids)；
#  3) messages() 开头：再断言 note_ids 与 tasks.available_note_ids 都是白名单子集，违反抛 NoteGateViolation。
# 路由、任务构造、解析、判定逻辑均未改。PROMPT_VERSION 保持 v3-strict-1（提示词里的笔记集合变了，交付里说明）。

# ---- 本文件说明 ----
# cda_infer_v3_notesgate_stop = cda_infer_v3_notesgate 的副本 + 停止线 3320（走 budget_v3）。原 notesgate 与 cda_infer_v3.py 不改。
# 改动：import budget_v3；CDASystemV3.__init__ 增加 budget/fold_of；_one_attempt 每次请求前 budget.charge(1)，到线抛 BudgetStopLine 并记录事件；
# resolve 对 BudgetStopLine 向上抛（不记为 call_error）；run_cda_v3 换成 run_cda_v3_stop（写 budget_stop.json，未完成病例标 not_run_budget）。
