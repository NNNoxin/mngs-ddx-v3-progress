"""第 1 条真跑与第 5 条两臂的唯一入口（守卫）。零调用导入；真正运行会调用大模型，须经批准。

- 只从 cda_infer_v3_notesgate 导入推理实现，并检查其 __file__ 文件名必须是 cda_infer_v3_notesgate.py；
- 若进程里已加载旧入口 cda_infer_v3（按模块文件名判断），拒绝运行；
- 旧文件 cda_infer_v3.py 本身不改（按不覆盖规则），因此旧入口只能靠「不再调用」+ 本守卫约束；
  直接 import cda_infer_v3 并调用其 run_cda_v3 的外部脚本，本守卫拦不住，交付里如实说明。
- 守卫在导入 LLMClient 之前执行；本文件不读 key。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ENTRY_NAME = "cda_infer_v3_notesgate.py"
OLD_NAME = "cda_infer_v3.py"


class OldEntryRefused(RuntimeError):
    pass


def check_entry(module) -> None:
    name = Path(getattr(module, "__file__", "") or "").name
    if name != ENTRY_NAME:
        raise OldEntryRefused(f"推理实现来自 {name!r}，只允许 {ENTRY_NAME}")
    for m in list(sys.modules.values()):
        f = getattr(m, "__file__", None)
        if f and Path(f).name == OLD_NAME:
            raise OldEntryRefused(f"进程中已加载旧入口 {OLD_NAME}，拒绝真跑")


def load_entry():
    import cda_infer_v3_notesgate as impl
    check_entry(impl)
    return impl


def run(out_dir, evidence, notes_blob, case_ids, base_preds, threads=4, resume_from=None):
    impl = load_entry()
    return impl.run_cda_v3(out_dir, evidence, notes_blob, case_ids, base_preds, threads=threads, resume_from=resume_from)
