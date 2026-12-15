#!/usr/bin/env python3
"""生成 mNGS DDx v3 优化项目的在线进度站点（静态 HTML）。【r3e 副本 build_site_v3e.py：与 build_site.py 的差异只有三处，见 build_site_v3e.diff】
  1. api_budget()：不再读 DDx_v2_实验/results/api_budget.json，用量由命令行 --api-used/--api-cap 传入；
  2. v2_compare.html / v2_badcase.html 两个历史看板：不再读 DDx_v2_实验/ 下的源文件，改用 site/public/boards/ 里已发布的（已隐去病例编号的）副本；
  3. 输出目录 --pub-dir 必须显式给出（可渲染到临时目录做干跑对比）。
  全程不打开、不列、不 stat DDx_v2_实验/ 下任何路径（路径只作为字符串出现在页面文字里）。

- 输入：site/site_log.json（按时间顺序的版本/核查/反思记录，人工或自动追加），
  以及项目目录里的实际文件（自动扫描，列出代码、产物、修改时间、sha256）。
- 输出：site/public/ 下的多个页面。只写 site/public/，不改动任何已有项目文件。
- 发布内容会去掉病例编号（FDMS…），不包含任何 key。
- 不调用大模型，不读测试集。
"""
import hashlib
import html
import json
import re
import argparse
import shutil
from datetime import datetime
from pathlib import Path

SITE = Path(__file__).resolve().parent
V3 = SITE.parent
COCO = V3.parent
OUT = COCO.parent  # new-chat/outputs
TAKE = OUT.parent.parent  # mngs-takeover
SEVOX = TAKE / "mac_inputs2" / "sevox-mngs"
PUB = SITE / "public"
MAC_ROOT = "/Users/mizi/Desktop/13_RAG与科研项目/宏基因组病例诊断自进化harness"

NAV = [
    ("index.html", "进度看板"),
    ("timeline.html", "版本时间线"),
    ("results.html", "运行结果"),
    ("code.html", "代码与路径"),
    ("reflection.html", "反思与 bad case"),
    ("boards.html", "历史看板汇总"),
]

BOARDS = [
    ("master_report.html", SEVOX / "reports" / "MASTER_REPORT.html", "MASTER_REPORT（早期 B0–B6 版本总报告）"),
    ("slides_3pages.html", SEVOX / "reports" / "SLIDES_3PAGES.html", "三页幻灯（方向 / 框架与指标 / 相关论文）"),
    ("research_board.html", OUT / "mNGS_研究看板_20261210-003839.html", "mNGS 研究看板 2026-12-10 00:38"),
    ("night_check.html", OUT / "夜间训练核验.html", "夜间训练核验"),
    ("v2_compare.html", COCO / "DDx_v2_实验" / "结果对比报告_v2.html", "DDx v2 结果对比报告"),
    ("v2_badcase.html", COCO / "DDx_v2_实验" / "badcase_v2" / "错例归因与笔记质量核查.html", "DDx v2 错例归因与笔记质量核查（病例编号已隐去）"),
]

CSS = """
:root{--bg:#f6f7fb;--card:#fff;--ink:#1d2333;--muted:#667085;--line:#e4e7ef;--accent:#3451b2;--ok:#137a4b;--warn:#b54708;--bad:#b42318;--todo:#667085}
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;background:var(--bg);color:var(--ink);line-height:1.6}
header{background:#1f2a5a;color:#fff;padding:18px 28px}header h1{margin:0;font-size:20px}header .sub{opacity:.8;font-size:13px;margin-top:4px}
nav{display:flex;flex-wrap:wrap;gap:6px;background:#fff;border-bottom:1px solid var(--line);padding:8px 20px;position:sticky;top:0;z-index:5}
nav a{padding:6px 12px;border-radius:8px;color:var(--ink);text-decoration:none;font-size:14px}nav a.on{background:var(--accent);color:#fff}
main{max-width:1180px;margin:0 auto;padding:22px 20px 60px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:14px 0}
h2{font-size:18px;margin:22px 0 8px}h3{font-size:15px;margin:12px 0 6px}
table{border-collapse:collapse;width:100%;font-size:13.5px}th,td{border-bottom:1px solid var(--line);padding:7px 8px;text-align:left;vertical-align:top}th{background:#f1f3f9}
code{background:#f1f3f9;padding:1px 5px;border-radius:4px;font-size:12.5px;word-break:break-all}
.pill{display:inline-block;padding:1px 9px;border-radius:999px;font-size:12px;font-weight:600}
.s-done{background:#e7f6ee;color:var(--ok)}.s-fix{background:#fff4e5;color:var(--warn)}.s-todo{background:#eef0f4;color:var(--todo)}.s-base{background:#e8edfb;color:var(--accent)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}.kpi{background:#fff;border:1px solid var(--line);border-radius:12px;padding:12px 14px}.kpi .v{font-size:24px;font-weight:700}.kpi .l{color:var(--muted);font-size:13px}
.tl{border-left:3px solid #c9d2ee;margin-left:10px;padding-left:18px}.ev{position:relative;margin:0 0 18px}.ev:before{content:"";position:absolute;left:-27px;top:8px;width:12px;height:12px;border-radius:50%;background:var(--accent)}
.ev .t{color:var(--muted);font-size:13px}.muted{color:var(--muted)}.small{font-size:12.5px}
iframe{width:100%;height:720px;border:1px solid var(--line);border-radius:10px;background:#fff}
.bar{height:10px;background:#eef0f4;border-radius:6px;overflow:hidden}.bar i{display:block;height:100%;background:var(--accent)}
"""


def red(s: str) -> str:
    return re.sub(r"FDMS\d+", "[病例编号已隐去]", s)


def esc(s) -> str:
    return html.escape(red(str(s)))


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:12]


def mt(p: Path) -> str:
    return datetime.fromtimestamp(p.stat().st_mtime).strftime("%m-%d %H:%M")


def page(active, title, body, updated):
    nav = "".join(f'<a href="{h}" class="{"on" if h == active else ""}">{n}</a>' for h, n in NAV)
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · mNGS DDx v3 优化</title><style>{CSS}</style></head><body>
<header><h1>mNGS 病原归因 DDx v3 优化 · 项目进度站</h1><div class="sub">孙米子 · 金标准=一声 P1/P2 · 开发只用训练集折外 · 测试集只在方案冻结后评一次 · 站点生成时间 {esc(updated)}（北京时间）</div></header>
<nav>{nav}</nav><main>{body}</main></body></html>"""


# ---------- 11 条状态（由站点维护，随进度更新） ----------
ITEMS = [
    (1, "修复 17 例解析失败", "未开始", "s-todo", "已确认线索：这 17 例是按设计跳过、大模型没被调用，却被标成 PARSE_FAIL。落地时按调用记录分成「按设计跳过」和「调用了但解析失败」两个标签。"),
    (2, "「不许比 E1 更差」保护", "未开始", "s-todo", ""),
    (3, "采纳前事实核查门禁", "第 2 版已跑，未提交监督", "s-fix", "池 80 条拒绝 22 条；原采纳 11 条中 6 通过、5 拒绝。"),
    (4, "统计骨架与文字分离", "第 2 版已跑，有缺口待修", "s-fix", "骨架已由程序从训练集计算；但删阈值后留 199 处残缺标记，结核反向样本级规则未改写。"),
    (5, "笔记采纳改为对照实验", "未开始", "s-todo", "需要大模型调用，方案待孙米子决定（剩余额度 1085 次）。"),
    (6, "阴性轴改为分级逐条判断", "未开始", "s-todo", ""),
    (7, "积累「真 P2 vs 背景菌」经验", "未开始", "s-todo", ""),
    (8, "按菌类型分层阈值", "未开始", "s-todo", ""),
    (9, "外部知识小规模验证", "未开始", "s-todo", ""),
    (10, "三种口径同时报告", "评测底座已完成", "s-base", "E1 训练集折外：4 类 612/1000，整份一致 436/1000，P1 F1 0.745，P2 F1 0.481。"),
    (11, "先折外、测试集最后只评一次", "流程约束执行中", "s-base", "目前所有 v3 脚本都没有读测试集做新指标。"),
]


API = {}  # 由 main() 按命令行填入：{"calls": 已用, "budget": 上限, "remaining": 剩余}
API_NOTE = ""
V2_REUSE = {"v2_compare.html", "v2_badcase.html"}  # 不读 v2 源文件，改用已发布副本
REUSE_DIR = SITE / "public" / "boards"


def api_budget():
    return dict(API)


def load_log():
    return json.loads((SITE / "site_log.json").read_text(encoding="utf-8"))


def build_index(log, updated):
    b = api_budget()
    n_code_versions = sum(1 for e in log["entries"] if e["kind"] == "代码版本")
    done_like = sum(1 for it in ITEMS if it[2] != "未开始")
    body = f"""
<div class="grid">
 <div class="kpi"><div class="v">{done_like} / 11</div><div class="l">已动工的优化条目（监督员尚未判任何一条通过）</div></div>
 <div class="kpi"><div class="v">{n_code_versions}</div><div class="l">v3 优化代码版本（第 1 版 v1，第 2 版 v2 修正）</div></div>
 <div class="kpi"><div class="v">无</div><div class="l">v3 预测结果（门禁和骨架还没接进推理）</div></div>
 <div class="kpi"><div class="v">{b.get('calls','?')} / {b.get('budget','?')}</div><div class="l">大模型 API 累计调用（剩余 {b.get('remaining','?')}）{esc(API_NOTE)}</div></div>
</div>
<div class="card"><b>一句话进度：</b>11 条里，第 3、4 条写成了代码并跑过，但监督员指出缺口、还没通过；第 10 条的折外评测底座已完成；其余 7 条未开始。目前没有任何 v3 的预测性能提升，下面的性能数字都是 E1 基线。</div>
<h2>11 条优化状态</h2>
<table><tr><th>#</th><th>优化</th><th>状态</th><th>说明</th></tr>
{''.join(f'<tr><td>{i}</td><td>{esc(n)}</td><td><span class="pill {c}">{esc(s)}</span></td><td>{esc(d)}</td></tr>' for i, n, s, c, d in ITEMS)}
</table>
<h2>性能（训练集折外，E1 基线）</h2>
<table><tr><th>系统</th><th>口径</th><th>病例级 4 类准确率</th><th>整份菌名一致</th><th>P1 F1</th><th>P2 F1</th></tr>
<tr><td>E1（无大模型证据模型）</td><td>训练集折外 n=1000，严格=别名</td><td>612/1000</td><td>436/1000</td><td>0.7447</td><td>0.4811</td></tr>
<tr><td>v3 优化</td><td colspan="5" class="muted">尚未产生预测，暂无对比</td></tr></table>
<p class="small muted">v2 在测试集 200 例上的历史结果（交接时已评过，本项目没有重新评）：病例级 4 类 BASE 115、E1 126、旧 E3 117、v2 119。测试集只在全部方案冻结后再评一次。</p>
<h2>最近记录</h2>
<ul>{''.join(f'<li><span class="muted">{esc(e["time"])}</span> · {esc(e["title"])}</li>' for e in log["entries"][-4:][::-1])}</ul>
<p><a href="timeline.html">查看完整时间线 →</a></p>
"""
    return page("index.html", "进度看板", body, updated)


def build_timeline(log, updated):
    evs = []
    for e in log["entries"]:
        parts = [f'<div class="t">{esc(e["time"])} · {esc(e["kind"])} · {esc(e["version"])}</div><h3>{esc(e["title"])}</h3>']
        if e.get("summary"):
            parts.append(f'<div>{esc(e["summary"])}</div>')
        if e.get("code"):
            parts.append('<div class="small"><b>代码：</b>' + "、".join(f"<code>{esc(c)}</code>" for c in e["code"]) + "</div>")
        if e.get("outputs"):
            parts.append('<div class="small"><b>产物：</b>' + "、".join(f"<code>{esc(c)}</code>" for c in e["outputs"]) + "</div>")
        if e.get("results"):
            parts.append(f'<div class="small"><b>结果：</b>{esc(e["results"])}</div>')
        parts.append(f'<div class="small"><b>大模型调用：</b>{esc(e.get("api_calls", 0))} 次</div>')
        if e.get("reflection"):
            parts.append(f'<div class="small"><b>反思：</b>{esc(e["reflection"])}</div>')
        if e.get("next"):
            parts.append(f'<div class="small"><b>下一步：</b>{esc(e["next"])}</div>')
        evs.append('<div class="ev">' + "".join(parts) + "</div>")
    body = '<h2>按时间顺序的版本记录</h2><div class="tl">' + "".join(evs) + "</div>"
    # 文件级变更记录（自动扫描）
    rows = []
    for p in sorted(V3.rglob("*"), key=lambda x: x.stat().st_mtime):
        if p.is_file() and "site/public" not in str(p) and "__pycache__" not in str(p) and not p.name.startswith("._"):
            rows.append(f"<tr><td>{mt(p)}</td><td><code>{esc(p.relative_to(V3))}</code></td><td>{p.stat().st_size}</td><td><code>{sha(p)}</code></td></tr>")
    body += f'<h2>DDx_v3_优化 目录文件变更记录（自动扫描，按修改时间）</h2><table><tr><th>修改时间</th><th>文件</th><th>字节</th><th>sha256 前 12 位</th></tr>{"".join(rows)}</table>'
    return page("timeline.html", "版本时间线", body, updated)


def build_results(updated):
    body = """
<h2>v3 优化各版本运行结果</h2>
<table><tr><th>版本</th><th>条目</th><th>层面</th><th>结果</th><th>产物</th></tr>
<tr><td>第 1 版</td><td>第 10 条底座</td><td>训练集折外预测（E1 基线）</td><td>4 类 612/1000；整份一致 436/1000；P1 F1 0.7447；P2 F1 0.4811；各类召回 P1_only 134/189、P2_only 177/398、P1+P2 62/110、negative 239/303</td><td><code>results/eval_oof/e1_baseline_2fold.json</code></td></tr>
<tr><td>第 1 版</td><td>第 3 条 v1</td><td>笔记</td><td>池 80 拒绝 19（术语 16、支持数 1、方向 1、定义 1）；有术语误报</td><td><code>results/fact_gate/</code></td></tr>
<tr><td>第 1 版</td><td>第 4 条 v1</td><td>笔记</td><td>骨架数字抄自笔记自身字段，结核方向反；误伤列表编号与名称</td><td><code>results/skeleton/</code></td></tr>
<tr><td>第 2 版</td><td>第 3 条 v2</td><td>笔记</td><td>池 80 拒绝 22（术语 15、方向 6、支持数 1、定义 1）；原采纳 11 条 6 通过 / 5 拒绝；支持数从 errors.json 复算 79 条一致、1 条无法复算</td><td><code>results/fact_gate_v2_final3/</code></td></tr>
<tr><td>第 2 版</td><td>第 4 条 v2</td><td>笔记</td><td>79/80 条可计算骨架；结核渲染 P1 82.0（n=15）&gt; P2 5.0（n=36）；误伤 13+25 → 0；删掉无依据数字 199 处（池）</td><td><code>results/skeleton_v2_final3/</code></td></tr>
<tr><td>—</td><td>第 3、4 条</td><td>预测</td><td class="muted">尚无。门禁与骨架未接入推理流程，预测层面对比计划在第 5 条对照实验中做</td><td><code>results/replay_approx/replay_report.json</code>（can_replay_reliably=false）</td></tr>
</table>
<h2>v2 历史测试集结果（200 例，严格口径，交接时已评）</h2>
<table><tr><th>系统</th><th>病例级 4 类</th><th>P1 召回</th><th>P2 召回</th><th>整份一致</th><th>阴性判对</th></tr>
<tr><td>BASE</td><td>115/200</td><td>48/72</td><td>39/149</td><td>73/200</td><td>49/60</td></tr>
<tr><td>E1</td><td>126/200</td><td>62/72</td><td>61/149</td><td>92/200</td><td>47/60</td></tr>
<tr><td>旧 E3</td><td>117/200</td><td>61/72</td><td>47/149</td><td>94/200</td><td>55/60</td></tr>
<tr><td>v2（E3′）</td><td>119/200</td><td>62/72</td><td>55/149</td><td>93/200</td><td>51/60</td></tr>
</table>
<p class="small muted">病例级 4 类数字来自交接文档与 badcase_v2/analysis.json；其余列来自 DDx_v2_实验/结果对比报告_v2.html。</p>
<h2>早期算法版本（B0–B6，2026-09-04）</h2>
<table><tr><th>版本</th><th>方法</th><th>结论摘要</th></tr>
"""
    try:
        vl = json.loads((SEVOX / "reports" / "version_log.json").read_text())
        for x in vl:
            body += f"<tr><td>{esc(x.get('version'))}</td><td>{esc(x.get('method'))}</td><td class='small'>{esc((x.get('conclusion') or '')[:220])}</td></tr>"
    except Exception as ex:
        body += f"<tr><td colspan=3>读取失败：{esc(ex)}</td></tr>"
    body += "</table><p class='small muted'>早期版本用的是简表三分类等指标，和 DDx 的一声 P1/P2 口径不同，不能直接横向比较。</p>"
    return page("results.html", "运行结果", body, updated)


def build_code(updated):
    rows = []
    for sub in ["code", "config"]:
        for p in sorted((V3 / sub).glob("*")):
            if p.is_file() and not p.name.startswith("._"):
                first = ""
                try:
                    for line in p.read_text(encoding="utf-8").splitlines():
                        s = line.strip().strip('"').strip("'")
                        if s and not s.startswith("#") and not s.startswith('"""') or s.startswith('"""') and len(s) > 3:
                            first = s.strip('"')
                            break
                except Exception:
                    pass
                n = sum(1 for _ in open(p, encoding="utf-8", errors="replace"))
                rows.append(f"<tr><td><code>{esc(p)}</code><br><a class='small' href='https://github.com/NNNoxin/mngs-ddx-v3-progress/blob/main/{sub}/{p.name}'>GitHub</a></td><td>{n}</td><td>{mt(p)}</td><td><code>{sha(p)}</code></td><td class='small'>{esc(first[:90])}</td></tr>")
    body = f"""
<h2>存放位置</h2>
<table><tr><th>内容</th><th>位置</th></tr>
<tr><td>我这边（云端工作机）v3 优化目录</td><td><code>{esc(V3)}</code></td></tr>
<tr><td>v3 优化代码</td><td><code>{esc(V3 / 'code')}</code></td></tr>
<tr><td>v3 优化产物</td><td><code>{esc(V3 / 'results')}</code></td></tr>
<tr><td>v2 实验（代码与结果）</td><td><code>{esc(COCO / 'DDx_v2_实验')}</code></td></tr>
<tr><td>交接文档</td><td><code>{esc(TAKE / 'v3优化_交接' / '交接文档_v3优化.md')}</code></td></tr>
<tr><td>数据（标签、候选、划分）</td><td><code>{esc(TAKE / 'mac_inputs2' / 'mngs1200')}</code></td></tr>
<tr><td>你 Mac 上的原始仓库</td><td><code>{esc(MAC_ROOT)}</code>（仓库副本来源：git remote 记录的路径）</td></tr>
<tr><td>GitHub 仓库（代码快照 + 站点）</td><td><a href="https://github.com/NNNoxin/mngs-ddx-v3-progress">github.com/NNNoxin/mngs-ddx-v3-progress</a></td></tr>
<tr><td>GitHub 提交历史（每一版代码改动）</td><td><a href="https://github.com/NNNoxin/mngs-ddx-v3-progress/commits/main">commits/main</a></td></tr>
<tr><td>在线站点</td><td><a href="https://nnnoxin.github.io/mngs-ddx-v3-progress/">nnnoxin.github.io/mngs-ddx-v3-progress</a></td></tr>
</table>
<p class="small muted">代码目前没有单独的 git 提交历史，版本靠文件名后缀（v1 / v2 / final3）区分；文件表里的修改时间和 sha256 可用来确认版本。</p>
<h2>v3 优化代码文件</h2>
<table><tr><th>完整路径</th><th>行数</th><th>修改时间</th><th>sha256 前 12 位</th><th>开头说明</th></tr>{''.join(rows)}</table>
<h2>代码框架</h2>
<ul>
<li><code>paths_v3.py</code>：路径常量。</li>
<li><code>eval_oof.py</code>：第 10 条评测底座，复用 v2 Phase I 的 E1 两折折外预测，输出病例级 4 类、整份一致、条目级 P1/P2 三种口径。</li>
<li><code>fact_gate.py</code> → <code>fact_gate_v2.py</code>：第 3 条采纳前事实核查门禁（术语、定义、统计方向、支持数）。</li>
<li><code>stats_skeleton.py</code> → <code>train_stats_skeleton.py</code> + <code>stats_skeleton_v2.py</code>：第 4 条统计骨架与文字分离，骨架由程序从训练集计算。</li>
<li><code>compare_notes_v2.py</code>：第 3、4 条笔记层面前后对比。</li>
<li><code>replay_approx.py</code>：检查能否离线重放换笔记后的输出（结论：不能可靠重放）。</li>
</ul>
<h2>运行命令</h2>
<pre><code>cd {esc(V3)}
/workspace/mngs-takeover/.venv/bin/python -B code/train_stats_skeleton.py --outdir &lt;新目录&gt;
/workspace/mngs-takeover/.venv/bin/python -B code/stats_skeleton_v2.py --outdir &lt;新目录&gt;
/workspace/mngs-takeover/.venv/bin/python -B code/fact_gate_v2.py --outdir &lt;新目录&gt;</code></pre>
<p class="small muted">脚本遇到已存在的输出文件会拒绝覆盖，所以重跑要指定新目录。</p>
"""
    return page("code.html", "代码与路径", body, updated)


def build_reflection(log, updated):
    refl = "".join(
        f'<div class="card"><div class="t muted">{esc(e["time"])} · {esc(e["version"])}</div>'
        + (f'<div><b>反思：</b>{esc(e["reflection"])}</div>' if e.get("reflection") else "")
        + (f'<div><b>下一步：</b>{esc(e["next"])}</div>' if e.get("next") else "")
        + "</div>"
        for e in log["entries"] if e.get("reflection") or e.get("next")
    )
    body = f"""
<h2>v2 bad case 根因（来自 DDx_v2_实验/badcase_v2/analysis.json）</h2>
<table><tr><th>排名</th><th>根因</th><th>证据</th></tr>
<tr><td>1</td><td>轴 E/R 把弱 P2 整例打成阴性</td><td>金标 P2_only 共 80 例，v2 判阴 36 例（45%）；其中 9 例 E1 原本判对 P2_only 被 v2 打掉；36/36 使用了笔记 N-E-case_neg_vs_pos。</td></tr>
<tr><td>2</td><td>经验笔记没有事实质检，大模型润色引入术语和定义错误</td><td>Phase II 只按 net_flips&gt;0 且 support≥3 筛选；采纳 11 条中错 4、部分错 7、对 0；池 80 条里 16 条把 NC 写成中性粒细胞。</td></tr>
<tr><td>3</td><td>E1 底座错误大量原样保留 + 解析失败回退</td><td>v2 病例级错 81 例，其中 66 例与 E1 同模式未修好；17 例标 PARSE_FAIL 回退 E1（其中 5 例仍错）。后来核对：这 17 例其实是按设计跳过、没调用大模型。</td></tr>
</table>
<p>v2 测试集病例级 4 类：E1 126/200，v2 119/200；v2 新引入错误 12 例，修好 5 例。</p>
<h2>v2 提出的改进方向（对应 11 条优化）</h2>
<ul>
<li>轴 E：有中等 P2 证据时不整例清掉 P2 → 第 2、6 条</li>
<li>笔记质检门禁 → 第 3 条</li>
<li>解析失败修复并避免静默回退 → 第 1 条</li>
<li>结核笔记用全训练集分布重写，删除反向规则 → 第 4 条</li>
<li>三种口径并行报告 → 第 10 条</li>
</ul>
<h2>v3 过程中的反思与下一步</h2>
{refl}
"""
    return page("reflection.html", "反思与 bad case", body, updated)


def build_boards(updated):
    items = []
    (PUB / "boards").mkdir(parents=True, exist_ok=True)
    for name, src, label in BOARDS:
        if not ((REUSE_DIR / name).exists() if name in V2_REUSE else src.exists()):
            items.append(f"<li>{esc(label)}：源文件不存在 <code>{esc(src)}</code></li>")
            continue
        txt = (REUSE_DIR / name).read_text(encoding="utf-8", errors="replace") if name in V2_REUSE else src.read_text(encoding="utf-8", errors="replace")
        (PUB / "boards" / name).write_text(red(txt), encoding="utf-8")
        items.append(f'<li><a href="boards/{name}" target="_blank">{esc(label)}</a> <span class="small muted">源文件 <code>{esc(src)}</code></span></li>')
    first = BOARDS[0][0]
    body = f"""
<h2>之前项目里的看板与报告</h2>
<ul>{''.join(items)}</ul>
<p class="small muted">发布到网上的副本里，病例编号（FDMS…）已替换为「[病例编号已隐去]」，原文件未改动。</p>
<iframe src="boards/{first}" title="看板预览"></iframe>
"""
    return page("boards.html", "历史看板汇总", body, updated)


def main():
    global PUB, API, API_NOTE, REUSE_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument("--pub-dir", type=Path, required=True)
    ap.add_argument("--api-used", type=int, required=True, help="API 累计已用次数（由调用方给出，不读 v2 文件）")
    ap.add_argument("--api-cap", type=int, required=True)
    ap.add_argument("--api-note", default="", help="附在 KPI 标签后的出处说明（空则与 build_site.py 输出一致）")
    ap.add_argument("--reuse-boards-dir", type=Path, default=REUSE_DIR, help="已发布的 boards/ 目录（读取 v2 两个看板的已发布副本）")
    a = ap.parse_args()
    if a.api_used < 0 or a.api_cap < a.api_used:
        raise SystemExit("--api-used / --api-cap 不合法")
    PUB, REUSE_DIR, API_NOTE = a.pub_dir, a.reuse_boards_dir, a.api_note
    API = {"calls": a.api_used, "budget": a.api_cap, "remaining": a.api_cap - a.api_used}
    updated = datetime.now().strftime("%Y-%m-%d %H:%M")
    log = load_log()
    PUB.mkdir(parents=True, exist_ok=True)
    pages = {
        "index.html": build_index(log, updated),
        "timeline.html": build_timeline(log, updated),
        "results.html": build_results(updated),
        "code.html": build_code(updated),
        "reflection.html": build_reflection(log, updated),
        "boards.html": build_boards(updated),
    }
    for n, t in pages.items():
        (PUB / n).write_text(t, encoding="utf-8")
    (PUB / ".nojekyll").write_text("")
    # 发布前检查：不能有病例编号或疑似 key
    bad = []
    for p in PUB.rglob("*.html"):
        t = p.read_text(encoding="utf-8", errors="replace")
        if re.search(r"FDMS\d+", t):
            bad.append((p.name, "case id"))
        if re.search(r"sk-[A-Za-z0-9]{16,}", t):
            bad.append((p.name, "key-like"))
    print(json.dumps({"built": sorted(pages), "updated": updated, "leak_check": bad}, ensure_ascii=False))


if __name__ == "__main__":
    main()
