"""notes_v3：检索只放第 3 条门禁通过的笔记（v2 的 notes_v2.py 不动）。

根因：notes_v2.retrieve_notes_v2 只按 decision_rule.status（accepted/candidate/revised/None）过滤，
不看第 3 条门禁结果，所以被门禁拒掉的 N-R-d6731dcfaf（multi_P1 定义）和 N-L-inflam_support（支持数无法复算；
医学审核定炎症只作描述）仍会进入提示词。

本模块：
  - 白名单 = results/fact_gate_v2_final3/gate_v2_pool80.json 中 pass==true 的 note_id；读入时校验该文件 sha256；
  - 医学裁定强制排除：N-L-inflam_support（即使门禁误标通过也排除）；
  - retrieve_notes_v3：先按白名单过滤，再调用 v2 原检索逻辑（排序、去重、top_k 不变）；
  - assert_notes_allowed：给出的 note_id 必须是白名单子集，否则抛 NoteGateViolation，不跳过。
不读 DDx_v2_实验/results/ 与 raw_llm/；不调用大模型。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths_v3 as P  # noqa: E402

sys.path.insert(0, str(P.V2_CODE))
from notes_v2 import retrieve_notes_v2, render_notes_v2  # noqa: E402,F401

GATE_PATH = P.RESULTS / "fact_gate_v2_final3" / "gate_v2_pool80.json"
GATE_SHA256 = "62c341371fb7b0f429609dc233052ae9e87ecbd463e85235d42325593414d0e4"
MEDICAL_EXCLUDE = {"N-L-inflam_support": "医学审核：近窗炎症只作描述性信息，不作依据/加分项；门禁亦判支持数无法复算"}
MUST_EXCLUDE = ("N-L-inflam_support", "N-R-d6731dcfaf")


class NoteGateViolation(RuntimeError):
    pass


def load_whitelist(path: Path = GATE_PATH, expect_sha: str = GATE_SHA256) -> frozenset:
    raw = Path(path).read_bytes()
    got = hashlib.sha256(raw).hexdigest()
    if got != expect_sha:
        raise NoteGateViolation(f"门禁产物 sha 不符：{got} != {expect_sha}")
    reps = json.loads(raw)["reports"]
    wl = {r["note_id"] for r in reps if r.get("pass") is True}
    wl -= set(MEDICAL_EXCLUDE)
    for nid in MUST_EXCLUDE:
        if nid in wl:
            raise NoteGateViolation(f"必须排除的笔记出现在白名单：{nid}")
    if not wl:
        raise NoteGateViolation("白名单为空")
    return frozenset(wl)


WHITELIST = load_whitelist()


def retrieve_notes_v3(notes_blob, unit_keys, top_k=8, axes=None, whitelist=None):
    wl = WHITELIST if whitelist is None else frozenset(whitelist)
    notes = notes_blob.get("notes", []) if isinstance(notes_blob, dict) else list(notes_blob)
    kept = [n for n in notes if n.get("note_id") in wl]
    out = retrieve_notes_v2({"notes": kept}, unit_keys, top_k=top_k, axes=axes)
    assert_notes_allowed([n["note_id"] for n in out], wl)
    return out


def assert_notes_allowed(note_ids, whitelist=None):
    wl = WHITELIST if whitelist is None else frozenset(whitelist)
    bad = [i for i in note_ids if i not in wl]
    if bad:
        raise NoteGateViolation(f"提示词里出现白名单外笔记：{bad}")
    return True
