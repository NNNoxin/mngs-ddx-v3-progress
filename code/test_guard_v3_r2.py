"""第 11 条 r2：代码级禁区守卫（新文件；r1 的 test_guard_v3.py 原样保留不改）。

相对 r1 的改动（监督员硬伤 2）：
1. 默认禁区加入「终评输出目录」与「全局终评锁」：results/final_eval_test_output、FINAL_EVAL_LOCK（含 FINAL_EVAL_LOCK.json 与 FINAL_EVAL_LOCK_DONE.jsonl）。
2. 拦截面扩大：builtins.open、io.open、os.open、os.listdir、os.scandir、Path.open/read_text/read_bytes/iterdir、
   subprocess.Popen（命令行参数里出现禁区子串即拒）。命中抛 ForbiddenPathError（PermissionError 子类），
   不捕获则进程以退出码 1 结束，traceback 写 stderr。
3. 两个预设 profile：
   strict          = 终评产物 + 测试集划分 split_test.tsv + DDx_v2_实验/results + DDx_v2_实验/raw_llm
   final_and_test  = 终评产物 + split_test.tsv（用于本来就要读 v2 训练集折外文件的开发脚本，如骨架 r15；
                     v2 目录里混有测试集产物，对这类脚本只能靠监督员约束，守卫不能按子串区分）
用法：开发脚本文件里，紧接模块文档字符串之后的第一条可执行语句：
    import test_guard_v3_r2 as _guard; _guard.install(profile="strict")
唯一的终评入口 final_eval_test_once_v3_r2.py **不装**本守卫（它必须能写终评目录与锁）。

守卫的局限（如实）：只拦 Python 层调用；pyarrow/pandas 的原生读取、ctypes、os.system 等绕过 Python 层的途径拦不住；
os.system 与 shell 子进程里的路径不在 Popen 参数检查范围外的情形（例如通配符拼出来的路径）也拦不住。
"""
import builtins
import io
import os
import subprocess
from pathlib import Path

FINAL_DENY = ("results/final_eval_test_output", "FINAL_EVAL_LOCK")
TEST_DENY = ("split_test.tsv",)
V2_DENY = ("DDx_v2_实验/results", "DDx_v2_实验/raw_llm")
PROFILES = {
    "strict": FINAL_DENY + TEST_DENY + V2_DENY,
    "final_and_test": FINAL_DENY + TEST_DENY,
}

_DENY: tuple = ()
_installed = False


class ForbiddenPathError(PermissionError):
    pass


def _check(path, what="访问"):
    try:
        s = os.fspath(path)
    except TypeError:
        return
    if isinstance(s, bytes):
        s = os.fsdecode(s)
    if not isinstance(s, str) or s.startswith("<"):
        return
    try:
        s_abs = str(Path(s).resolve())
    except Exception:
        s_abs = s
    for bad in _DENY:
        if bad in s or bad in s_abs:
            raise ForbiddenPathError(f"[禁区拦截] 禁止{what} {s}（命中 {bad}）")


def install(profile="strict", extra=()):
    """安装守卫；重复调用只会并入新的禁区子串，不会重复打补丁。返回当前禁区元组。"""
    global _DENY, _installed
    deny = tuple(PROFILES[profile]) + tuple(extra)
    _DENY = tuple(dict.fromkeys(_DENY + deny))
    if _installed:
        return _DENY

    real_open, real_io_open, real_os_open = builtins.open, io.open, os.open
    real_listdir, real_scandir = os.listdir, os.scandir
    real_p_open, real_rt, real_rb, real_iterdir = Path.open, Path.read_text, Path.read_bytes, Path.iterdir
    real_popen_init = subprocess.Popen.__init__

    def g_open(file, *a, **k):
        _check(file)
        return real_open(file, *a, **k)

    def g_io_open(file, *a, **k):
        _check(file)
        return real_io_open(file, *a, **k)

    def g_os_open(path, *a, **k):
        _check(path)
        return real_os_open(path, *a, **k)

    def g_listdir(path=None):
        if path is not None:
            _check(path, "列目录")
            return real_listdir(path)
        return real_listdir()

    def g_scandir(path=None):
        if path is not None:
            _check(path, "列目录")
            return real_scandir(path)
        return real_scandir()

    def g_p_open(self, *a, **k):
        _check(self)
        return real_p_open(self, *a, **k)

    def g_rt(self, *a, **k):
        _check(self)
        return real_rt(self, *a, **k)

    def g_rb(self):
        _check(self)
        return real_rb(self)

    def g_iterdir(self):
        _check(self, "列目录")
        return real_iterdir(self)

    def g_popen_init(self, args, *a, **k):
        items = [args] if isinstance(args, (str, bytes, os.PathLike)) else list(args)
        for it in items:
            try:
                t = os.fsdecode(it) if isinstance(it, (bytes, os.PathLike)) else it
            except Exception:
                continue
            if isinstance(t, str):
                for bad in _DENY:
                    if bad in t:
                        raise ForbiddenPathError(f"[禁区拦截] 子进程参数涉及禁区：{t}（命中 {bad}）")
        return real_popen_init(self, args, *a, **k)

    builtins.open = g_open
    io.open = g_io_open
    os.open = g_os_open
    os.listdir = g_listdir
    os.scandir = g_scandir
    Path.open = g_p_open
    Path.read_text = g_rt
    Path.read_bytes = g_rb
    Path.iterdir = g_iterdir
    subprocess.Popen.__init__ = g_popen_init
    _installed = True
    return _DENY
