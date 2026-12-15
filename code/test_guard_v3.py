"""第 11 条（3）：代码级禁区守卫（新文件）。

install(deny_substrings=None)：劫持 builtins.open / io.open / Path.open / Path.read_text /
Path.read_bytes，凡路径命中禁区子串即抛 ForbiddenPathError，开发脚本在开头调用即可。

默认禁区（开发阶段）：
  DDx_v2_实验/results, DDx_v2_实验/raw_llm, split_test.tsv
合成反向测试时可传入临时目录里的假禁区子串，证明拦截生效而不触碰任何真实测试集文件。
"""
from __future__ import annotations

import builtins
import io
import os
from pathlib import Path

DEFAULT_DENY = ("DDx_v2_实验/results", "DDx_v2_实验/raw_llm", "split_test.tsv")
_installed = False


class ForbiddenPathError(PermissionError):
    pass


def _check(path, deny):
    try:
        s = os.fspath(path)
    except TypeError:
        return
    if not isinstance(s, str):
        return
    s_abs = str(Path(s).resolve()) if not s.startswith("<") else s
    for bad in deny:
        if bad in s or bad in s_abs:
            raise ForbiddenPathError(f"[禁区拦截] 禁止访问 {s}（命中 {bad}）")


def install(deny_substrings=None):
    global _installed
    deny = tuple(deny_substrings) if deny_substrings else DEFAULT_DENY
    if _installed:
        return deny
    real_open, real_io_open = builtins.open, io.open
    real_p_open, real_rt, real_rb = Path.open, Path.read_text, Path.read_bytes

    def guarded_open(file, *a, **k):
        _check(file, deny)
        return real_open(file, *a, **k)

    def guarded_io_open(file, *a, **k):
        _check(file, deny)
        return real_io_open(file, *a, **k)

    def guarded_path_open(self, *a, **k):
        _check(self, deny)
        return real_p_open(self, *a, **k)

    def guarded_read_text(self, *a, **k):
        _check(self, deny)
        return real_rt(self, *a, **k)

    def guarded_read_bytes(self):
        _check(self, deny)
        return real_rb(self)

    builtins.open = guarded_open
    io.open = guarded_io_open
    Path.open = guarded_path_open
    Path.read_text = guarded_read_text
    Path.read_bytes = guarded_read_bytes
    _installed = True
    return deny
