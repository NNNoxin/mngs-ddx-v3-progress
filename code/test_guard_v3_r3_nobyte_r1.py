"""第 11 条 r3：开发守卫（新文件；r1 的 test_guard_v3.py、r2 的 test_guard_v3_r2.py 原样保留不改）。

相对 r2 的改动（监督员局限 ②：三个 _guarded 副本放开了整个 DDx_v2_实验/results/，不接受）：
新增 profile "v2_whitelist"：
  - 禁区仍含终评输出目录、全局锁、split_test.tsv、DDx_v2_实验/raw_llm；
  - DDx_v2_实验/results/ 下**只允许**按完整路径精确匹配白名单文件（config/v2_train_oof_whitelist_r3.json，sha 来自交接清单），
    其余文件、目录（含列目录）、raw_llm/ 一律拒绝；
  - 白名单文件读入后核对内容 sha256 与白名单表一致，不一致即拒绝（防止文件被替换或篡改）。
strict 档不变（终评产物 + split_test + v2 results + raw_llm 全禁），供真跑入口与第 10 条评估脚本使用。
拦截面同 r2：builtins.open、io.open、os.open、os.listdir、os.scandir、Path.open/read_text/read_bytes/iterdir、subprocess.Popen 参数。

局限（如实）：只拦 Python 层调用；pyarrow/pandas 原生读取、ctypes、os.system、shell 通配符拼出的路径拦不住。
读文件时用未打补丁的原始 open 取内容做 sha 核对，不递归。
"""
import sys; sys.dont_write_bytecode = True  # nobyte_r1：先置标志（不碰文件系统），再装守卫；任何 v2 模块都在 install() 之后才被 import
import builtins
import hashlib
import io
import json
import os
import subprocess
from pathlib import Path

FINAL_DENY = ("results/final_eval_test_output", "FINAL_EVAL_LOCK")
TEST_DENY = ("split_test.tsv",)
V2_RESULTS = "DDx_v2_实验/results"
V2_RAW = "DDx_v2_实验/raw_llm"
PROFILES = {
    "strict": FINAL_DENY + TEST_DENY + (V2_RESULTS, V2_RAW),
    "v2_whitelist": FINAL_DENY + TEST_DENY + (V2_RAW,),
}
DEFAULT_WHITELIST = Path(__file__).resolve().parent.parent / "config" / "v2_train_oof_whitelist_r3.json"

_DENY: tuple = ()
_WL_MODE = False
_WL_ROOT = ""
_WL: dict = {}          # 绝对路径 -> 期望 sha256
_installed = False

_real_open = builtins.open


class ForbiddenPathError(PermissionError):
    pass


def _norm(path):
    try:
        s = os.fspath(path)
    except TypeError:
        return None
    if isinstance(s, bytes):
        s = os.fsdecode(s)
    if not isinstance(s, str) or s.startswith("<"):
        return None
    try:
        return s, str(Path(s).resolve())
    except Exception:
        return s, s


def _in_v2_results(s, s_abs):
    root = _WL_ROOT
    for t in (s, s_abs):
        if V2_RESULTS in t or (root and (t == root or t.startswith(root + "/"))):
            return True
    return False


def _check(path, what="访问", is_dir_op=False):
    n = _norm(path)
    if n is None:
        return
    s, s_abs = n
    for bad in _DENY:
        if bad in s or bad in s_abs:
            raise ForbiddenPathError(f"[禁区拦截] 禁止{what} {s}（命中 {bad}）")
    if _WL_MODE and _in_v2_results(s, s_abs):
        if is_dir_op:
            raise ForbiddenPathError(f"[白名单拦截] 禁止列 DDx_v2_实验/results 目录：{s}")
        if s_abs not in _WL:
            raise ForbiddenPathError(f"[白名单拦截] 禁止访问白名单之外的 v2 文件：{s}")


def _verify_whitelist_content(path):
    """白名单文件读入后核 sha；只在白名单模式下、且路径是白名单文件时调用。"""
    n = _norm(path)
    if n is None or not _WL_MODE:
        return
    s_abs = n[1]
    if s_abs in _WL:
        with _real_open(s_abs, "rb") as f:
            got = hashlib.sha256(f.read()).hexdigest()
        if got != _WL[s_abs]:
            raise ForbiddenPathError(f"[白名单拦截] 白名单文件内容 sha 与交接清单记录不一致：{path}（{got[:12]} != {_WL[s_abs][:12]}）")


def install(profile="strict", extra=(), whitelist_file=None, whitelist_root=None):
    """安装守卫。whitelist_file/whitelist_root 供合成反向测试指向临时目录；缺省用真实白名单与真实 v2 results 根目录。"""
    global _DENY, _installed, _WL_MODE, _WL_ROOT, _WL
    deny = tuple(PROFILES[profile]) + tuple(extra)
    _DENY = tuple(dict.fromkeys(_DENY + deny))
    if profile == "v2_whitelist":
        wf = Path(whitelist_file) if whitelist_file else DEFAULT_WHITELIST
        blob = json.loads(_real_open(wf, encoding="utf-8").read())
        root = str(Path(whitelist_root).resolve()) if whitelist_root else str(Path(blob["v2_results_root"]).resolve())
        _WL_ROOT = root
        _WL = {str(Path(root) / f["rel_in_v2_results"]): f["sha256"] for f in blob["files"]}
        _WL_MODE = True
    if _installed:
        return _DENY

    real_open, real_io_open, real_os_open = builtins.open, io.open, os.open
    real_listdir, real_scandir = os.listdir, os.scandir
    real_p_open, real_rt, real_rb, real_iterdir = Path.open, Path.read_text, Path.read_bytes, Path.iterdir
    real_popen_init = subprocess.Popen.__init__

    def g_open(file, *a, **k):
        _check(file)
        r = real_open(file, *a, **k)
        _verify_whitelist_content(file)
        return r

    def g_io_open(file, *a, **k):
        _check(file)
        r = real_io_open(file, *a, **k)
        _verify_whitelist_content(file)
        return r

    def g_os_open(path, *a, **k):
        _check(path)
        r = real_os_open(path, *a, **k)
        _verify_whitelist_content(path)
        return r

    def g_listdir(path=None):
        if path is not None:
            _check(path, "列目录", is_dir_op=True)
            return real_listdir(path)
        return real_listdir()

    def g_scandir(path=None):
        if path is not None:
            _check(path, "列目录", is_dir_op=True)
            return real_scandir(path)
        return real_scandir()

    def g_p_open(self, *a, **k):
        _check(self)
        r = real_p_open(self, *a, **k)
        _verify_whitelist_content(self)
        return r

    def g_rt(self, *a, **k):
        _check(self)
        _verify_whitelist_content(self)
        return real_rt(self, *a, **k)

    def g_rb(self):
        _check(self)
        _verify_whitelist_content(self)
        return real_rb(self)

    def g_iterdir(self):
        _check(self, "列目录", is_dir_op=True)
        return real_iterdir(self)

    def g_popen_init(self, args, *a, **k):
        items = [args] if isinstance(args, (str, bytes, os.PathLike)) else list(args)
        for it in items:
            try:
                t = os.fsdecode(it) if isinstance(it, (bytes, os.PathLike)) else it
            except Exception:
                continue
            if not isinstance(t, str):
                continue
            for bad in _DENY:
                if bad in t:
                    raise ForbiddenPathError(f"[禁区拦截] 子进程参数涉及禁区：{t}（命中 {bad}）")
            if _WL_MODE and V2_RESULTS in t:
                allowed = any(t.endswith(rel) or ("/" + rel) in t for rel in
                              [Path(p).relative_to(_WL_ROOT).as_posix() for p in _WL])
                if not allowed:
                    raise ForbiddenPathError(f"[白名单拦截] 子进程参数涉及白名单之外的 v2 路径：{t}")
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
