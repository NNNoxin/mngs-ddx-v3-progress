"""统计骨架与文字分离（优化第 4 条）。

- 规则数字一律由程序从训练集/错例统计写入 structured stats_skeleton
- 文字模板用占位符 {{key}}，渲染时填入
- 扫描 LLM 自写数字：文字中出现但不在骨架字段里的数字 → llm_invented_numbers
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

import paths_v3 as P

sys.path.insert(0, str(P.V2_CODE))

NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_/])"  # 避免匹配 note_id 哈希等
    r"(?:"
    r"\d+\.\d+"  # 小数
    r"|\d+"  # 整数
    r")"
    r"(?![A-Za-z_])"
)


def _as_notes(blob):
    if isinstance(blob, dict) and "notes" in blob:
        return blob["notes"], blob
    return blob, {"notes": blob}


def collect_skeleton_numbers(note: dict) -> dict:
    """从笔记已有结构化字段收集「可信程序数字」骨架。"""
    sk = {
        "note_id": note.get("note_id"),
        "axis": note.get("axis"),
        "fields": {},
        "source": "structured_fields_from_existing_note",
        "caveat": "现有笔记的 decision_rule.text 可能已被 LLM 覆盖；骨架以 factor_snapshot/discriminators/support 为准，并尽量从原始聚合字段恢复",
    }
    fields = sk["fields"]

    dr = note.get("decision_rule") or {}
    if dr.get("support_n") is not None:
        fields["support_n"] = {
            "value": dr.get("support_n"),
            "unit": "count",
            "口径": "decision_rule.support_n（若为 N-L=100 则为硬编码占位，不可信）",
        }
    cases = dr.get("support_cases") or []
    fields["support_cases_n"] = {
        "value": len(cases),
        "unit": "count",
        "口径": "len(support_cases)，aggregate 时常截断至 20",
    }
    for k in ("beneficial_flips", "harmful_flips", "net_flips", "heldout_precision"):
        if dr.get(k) is not None:
            fields[k] = {"value": dr.get(k), "unit": "count_or_score", "口径": f"decision_rule.{k}"}

    snap = note.get("factor_snapshot") or {}
    for k, v in snap.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            fields[f"snapshot.{k}"] = {"value": v, "unit": "from_factor_snapshot", "口径": f"factor_snapshot.{k}"}
        elif isinstance(v, dict):
            for k2, v2 in v.items():
                if isinstance(v2, (int, float)) and not isinstance(v2, bool):
                    fields[f"snapshot.{k}.{k2}"] = {
                        "value": v2,
                        "unit": "from_factor_snapshot",
                        "口径": f"factor_snapshot.{k}.{k2}",
                    }

    # discriminators 里的 threshold / n_support
    def walk_disc(obj, prefix):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in ("threshold", "n_support", "window_hours") and isinstance(v, (int, float)) and not isinstance(v, bool):
                    fields[f"{prefix}.{k}"] = {"value": v, "unit": k, "口径": f"discriminators path {prefix}.{k}"}
                else:
                    walk_disc(v, f"{prefix}.{k}" if prefix else k)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk_disc(v, f"{prefix}[{i}]")

    walk_disc(note.get("discriminators") or {}, "disc")

    # type_gates 中的比例文字不解析；error example ids 长度
    ea = note.get("error_analysis") or {}
    ex = ea.get("example_case_ids") or []
    fields["example_case_ids_n"] = {"value": len(ex), "unit": "count", "口径": "error_analysis.example_case_ids"}

    return sk


def skeleton_value_set(sk: dict) -> set[str]:
    """骨架中所有数字的字符串形式（用于比对）。"""
    vals = set()
    for meta in (sk.get("fields") or {}).values():
        v = meta.get("value")
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, float):
            vals.add(str(v))
            if v == int(v):
                vals.add(str(int(v)))
            # 也加入 round 形式
            vals.add(f"{v:.1f}")
            vals.add(f"{v:.2f}")
        elif isinstance(v, int):
            vals.add(str(v))
            vals.add(f"{v}.0")
    return vals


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


def scan_llm_invented_numbers(note: dict, sk: dict) -> dict:
    allowed = skeleton_value_set(sk)
    # 常见无害数字：年份、schema 版本、窗口 24 小时若在骨架等
    benign = {"2", "2.0", "1", "1.0", "0", "0.0", "24", "24.0"}  # 仍报告，但可过滤展示
    invented = []
    for field, text in iter_text_fields(note):
        if not text:
            continue
        for m in NUM_RE.finditer(text):
            raw = m.group(0)
            # 跳过明显非统计：如 FDMS 已在 lookbehind 外；百分比伴随
            ctx_a = max(0, m.start() - 15)
            ctx_b = min(len(text), m.end() + 15)
            ctx = text[ctx_a:ctx_b]
            if re.search(r"FDMS\d+", ctx):
                continue
            if raw in allowed:
                continue
            # 百分号数字
            invented.append(
                {
                    "field": field,
                    "number": raw,
                    "context": ctx,
                    "benign_candidate": raw in benign,
                }
            )
    # 去重
    uniq = []
    seen = set()
    for it in invented:
        key = (it["field"], it["number"], it["context"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    return {
        "note_id": note.get("note_id"),
        "n_invented": len(uniq),
        "n_invented_nonbenign": sum(1 for x in uniq if not x["benign_candidate"]),
        "invented": uniq,
    }


def build_text_templates(note: dict, sk: dict) -> dict:
    """把 decision_rule.text 等中的骨架数字替换为占位符；无法对齐的标为 LLM_NUM。"""
    allowed_map = {}
    for key, meta in (sk.get("fields") or {}).items():
        v = meta.get("value")
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            allowed_map[str(v)] = key
            if isinstance(v, float) and v == int(v):
                allowed_map[str(int(v))] = key
            if isinstance(v, int):
                allowed_map[f"{v}.0"] = key

    templates = {}
    rendered = {}
    for field, text in iter_text_fields(note):
        if not text:
            templates[field] = text
            rendered[field] = text
            continue

        def repl(m):
            raw = m.group(0)
            if raw in allowed_map:
                return "{{" + allowed_map[raw] + "}}"
            # 尝试 float 规范化
            try:
                fv = float(raw)
                for a, key in allowed_map.items():
                    try:
                        if abs(float(a) - fv) < 1e-9:
                            return "{{" + key + "}}"
                    except ValueError:
                        pass
            except ValueError:
                pass
            return "{{LLM_NUM:" + raw + "}}"

        tmpl = NUM_RE.sub(repl, text)
        # 渲染：LLM_NUM 删除或替换为「[不可信数字已移除]」
        rend = re.sub(r"\{\{LLM_NUM:[^}]+\}\}", "[不可信数字已移除]", tmpl)

        def fill(m):
            key = m.group(1)
            if key.startswith("LLM_NUM:"):
                return "[不可信数字已移除]"
            meta = (sk.get("fields") or {}).get(key)
            if meta is None:
                return m.group(0)
            return str(meta["value"])

        rend2 = re.sub(r"\{\{([^}]+)\}\}", fill, tmpl)
        templates[field] = tmpl
        rendered[field] = rend2
    return {"templates": templates, "rendered": rendered}


def skeletonize_note(note: dict) -> dict:
    n = copy.deepcopy(note)
    sk = collect_skeleton_numbers(n)
    scan = scan_llm_invented_numbers(n, sk)
    tmpl = build_text_templates(n, sk)
    n["stats_skeleton"] = sk
    n["llm_invented_numbers"] = scan
    n["text_templates"] = tmpl["templates"]
    n["text_rendered_from_skeleton"] = tmpl["rendered"]
    # 新流程建议：decision 展示用渲染结果；并标记
    n.setdefault("flags", {})
    n["flags"]["skeletonized_v3"] = True
    n["flags"]["has_llm_invented_numbers"] = scan["n_invented_nonbenign"] > 0
    return n


def propose_prompt_fix() -> str:
    """指出 v2 提示词问题并给出修改稿（只写文件，不调用 API）。"""
    return '''# 第 4 条：大模型提示词修改建议（不调用 API）

## 现有位置
`/workspace/mngs-takeover/new-chat/outputs/coco接管_20261210/DDx_v2_实验/code/notes_v2.py` 函数 `llm_enrich_notes`（约 409–447 行）：

```python
sys = ('你是 mNGS 鉴别诊断经验撰写助手。根据给定的统计骨架，补充中文鉴别要点。'
       '只输出JSON：{"shared_similarities":[...],"decision_text":"...","interaction_rules":[{"if":"...","then":"..."}],'
       '"why_discriminate":"..."。不要编造具体数值；不确定就写假设。')
```

问题：
1. 虽写「不要编造具体数值」，但无机器校验，LLM 仍写入阈值/中位数（如 SMRN<5、>2倍、support 相关数字）。
2. `decision_text` 允许模型重写整段，常覆盖 Phase I 聚合时已写入的统计句，导致方向被改错（如结核笔记）。
3. 「不确定就写假设」诱发「假设阈值>0.5」类措辞，与第 3 条门禁冲突。

## 建议替换为（v3，仅提案）

```python
sys = (
  "你是 mNGS 鉴别诊断经验撰写助手。"
  "输入含 stats_skeleton（程序计算的数字，字段名与取值）。"
  "你只写定性解释，禁止输出任何阿拉伯数字、百分号数字、阈值、中位数、例数。"
  "若需引用数字，只能写占位符，格式严格为 {{字段名}}，字段名必须来自 stats_skeleton.fields。"
  "只输出 JSON："
  '{"shared_similarities":[...],"decision_text_template":"...","interaction_rules":'
  '[{"if_template":"...","then_template":"..."}],"why_discriminate":"..."}。'
  "不要写「假设阈值」；不要重算或改写骨架数字。"
)
```

用户消息应传入 `stats_skeleton` 而非仅 `factor_snapshot`，且后处理用 `stats_skeleton.py` 扫描自写数字；发现阿拉伯数字则拒绝该次 enrich 或剥除数字。

## 推理侧（cda_infer_v2）提示
若 prompt 拼接笔记 `decision_rule.text`，应改为拼接 `text_rendered_from_skeleton` 或占位符已填充版本，避免把 LLM 自写数字送进推理。
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", type=Path, default=P.NOTES_POOL80)
    ap.add_argument("--accepted", type=Path, default=P.NOTES_ACCEPTED11)
    ap.add_argument("--outdir", type=Path, default=P.SKEL_DIR)
    args = ap.parse_args()
    args.outdir.mkdir(parents=True, exist_ok=True)

    pool_notes, pool_blob = _as_notes(json.loads(args.pool.read_text(encoding="utf-8")))
    acc_notes, acc_blob = _as_notes(json.loads(args.accepted.read_text(encoding="utf-8")))

    sk_pool = [skeletonize_note(n) for n in pool_notes]
    sk_acc = [skeletonize_note(n) for n in acc_notes]

    def scan_summary(notes):
        with_any = sum(1 for n in notes if n["llm_invented_numbers"]["n_invented"] > 0)
        with_nonbenign = sum(1 for n in notes if n["llm_invented_numbers"]["n_invented_nonbenign"] > 0)
        total_inv = sum(n["llm_invented_numbers"]["n_invented"] for n in notes)
        return {
            "n_notes": len(notes),
            "n_notes_with_any_number_not_in_skeleton": with_any,
            "n_notes_with_nonbenign_invented": with_nonbenign,
            "total_invented_number_occurrences": total_inv,
        }

    summary = {
        "pool80": scan_summary(sk_pool),
        "accepted11": scan_summary(sk_acc),
        "api_calls": 0,
        "prompt_fix_proposal": str(args.outdir / "prompt_fix_proposal.md"),
    }

    out_pool = {
        "n_notes": len(sk_pool),
        "notes": sk_pool,
        "by_axis": dict(pool_blob.get("by_axis") or {}),
        "skeleton_scan_summary": summary["pool80"],
    }
    out_acc = {
        "n_notes": len(sk_acc),
        "notes": sk_acc,
        "skeleton_scan_summary": summary["accepted11"],
    }
    (args.outdir / "notes_pool80_skeletonized.json").write_text(
        json.dumps(out_pool, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (args.outdir / "notes_accepted11_skeletonized.json").write_text(
        json.dumps(out_acc, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    # 紧凑扫描表
    scans = [
        {
            "note_id": n["note_id"],
            "axis": n.get("axis"),
            **{k: n["llm_invented_numbers"][k] for k in ("n_invented", "n_invented_nonbenign")},
            "samples": n["llm_invented_numbers"]["invented"][:8],
        }
        for n in sk_pool
    ]
    (args.outdir / "llm_numbers_scan.json").write_text(
        json.dumps({"summary": summary, "per_note": scans}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (args.outdir / "prompt_fix_proposal.md").write_text(propose_prompt_fix(), encoding="utf-8")
    (args.outdir / "skeleton_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
