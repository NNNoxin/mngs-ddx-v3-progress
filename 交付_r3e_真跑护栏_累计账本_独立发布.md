# 交付：r3e 真跑护栏 + 累计账本 + 独立发布脚本

时间：2026-12-16 04:09（Asia/Shanghai）。本轮大模型调用：**0 次**（全程假 client；真跑模式的测试只验证「拒跑」或使用假 client）。没有读、没有打印 key；没有读 / 列 / 搜 `DDx_v2_实验/results/`、`DDx_v2_实验/raw_llm/`；没有删除或覆盖任何已有文件（r3d_v2 入口、`publish.sh`、`publish_v3.sh`、`build_site.py`、白名单均原样）。

## 0. 硬约束逐条声明
| 约束 | 本轮情况 |
|---|---|
| 金标准 = 一声 P1/P2，不改写金标 | 未触及金标，本轮不产生任何预测指标 |
| 开发只用训练集折外；测试集冻结后只评一次 | 未读测试集；所有假 client 运行都在训练集 1000 例上，折划分由训练集金标按 seed=42 重建（沿用 r3d_v2 `rebuild_folds`） |
| 0 次大模型 API | 0。假 client 调用只是本地函数调用，不联网；`llm_client` 在所有测试里都没有被导入（真跑路径只在护栏全部通过后才会 import，见 `run_cda_v3_notesgate_entry_r3e.py` L123） |
| 不碰 `DDx_v2_实验/results/`、`raw_llm/`（搜索也算碰） | 未碰。发布干跑里用审计钩子证明 0 次 open/listdir/scandir/stat 命中 `DDx_v2_实验`（`results/entry_r3e/publish_dryrun/dryrun_report.json` 的 `forbidden_touch_hits: []`，open 事件共 5307 次）。需要 v2 里的信息时的做法：见 §6.4「需向监督员/用户索取」 |
| 不删不覆盖，新产物新文件名 | 全部新建；已有目录一律拒绝覆盖（入口、测试脚本、干跑脚本都带存在性检查） |
| 不编造数字，数字写出处 | 见各节；行号/路径均为 v3 目录内文件 |
| 医学约束 | 本轮是工程护栏/账本/发布，不引入任何医学规则或判据；唯一涉及医学语境的是「本项目为新生儿血标本」，沿用既有文档，不新增医学判断，故无【交医学审核】项 |

## 1. 真跑模式护栏
**代码**：新文件 `code/run_cda_v3_notesgate_entry_r3e.py`（279 行，sha256 `2257ff8120ceb7baadfeb22f968cc34383bac48c8072b160119099feb06e9050`）。`run_cda_v3_notesgate_entry_r3d_v2.py`（完整 sha 见 §8）原样保留；渲染 / 折划分 / FakeClient 等未改动逻辑直接 import 自它（只有一份渲染逻辑），只重写 `run_arm`→`run_arm_r3e` 与 `main`。

| 位置 | 内容 |
|---|---|
| L40–L53 | 退出码 3；`refuse()` 打印 `[GUARD_REFUSED] <编号>: <原因>` 到 stderr 并 `SystemExit(3)` |
| L56–L69 `validate_start` | G1 缺值；G2 非法（只接受 `^[0-9]{1,6}$`，拒负数 / 小数 / 字母 / 空串 / 十六进制 / bool）；G3 > 3600 或 ≥ 3320 |
| L72–L83 `guard_real_run` | G4 budget 为空 / 不是 BudgetV3 / used 与起始值不符 / limit≠3320；G5 起始值 < 账本已记录的最大累计用量 |
| L96–L106 | 真跑判定（`client is None` 或不是 FakeClient 或测试开关）；真跑时在**任何分支之前**（两臂共用）依次 validate → 构造 budget → guard_real_run，通过之前不创建输出目录、不 import `llm_client`、不写账本 |
| L97–L98 | G0：`budget=None` 注入开关只允许 `--test-fake-in-real-mode`（假 client + 真跑护栏）使用 |
| L151–L152 | G6：推理实现 `sys3.budget` 必须就是本入口构造的 budget（防止 `cda_infer_v3_notesgate_stop.py` L274 `budget=None` 静默关停止线） |
| `main` L243 起 | `--budget-used-start` 改为字符串接收、不再是 argparse required（否则「缺值」只会得到 argparse 的退出码 2，护栏无从介入）；干跑仍按 r3d_v2 行为：缺值 argparse 退出 2，按 int 解析 |

**运行命令**
```
PY=/workspace/mngs-takeover/venv-mngs/bin/python
# 干跑（假 client，行为同 r3d_v2）
$PY -B code/run_cda_v3_notesgate_entry_r3e.py --dry-run --arm give   --budget-used-start 2515 --outdir results/<新目录>
# 真跑（需要孙米子批准、pip install openai、key 环境变量；本轮未执行）
$PY -B code/run_cda_v3_notesgate_entry_r3e.py --arm give|nogive --budget-used-start <整数> --outdir results/<新目录>
# 反向测试（本轮已跑）
$PY -B code/entry_guard_tests_r3e.py
```

**反向测试结果**（`code/entry_guard_tests_r3e.py` 104 行，sha `9f4e5f1dd6634694b2c1aef0e50657b10557f2e0d4bce072b209a3aa9f9482fc`；产物 `results/entry_r3e/guard_tests/`，汇总 `guard_tests_summary.json` sha `2d39e57d0a617049b1ed79c9f381319605a0af3baaa52ba459a386fbf14dbfeb`；每个场景的 stdout/stderr 单独成文件，含退出码与报错文本）：**两臂各 21、共 42 个场景，42/42 通过**。

| 场景（give 与 nogive 各一遍） | 期望 | 实测 |
|---|---|---|
| T1 缺 `--budget-used-start`（真跑模式） | 拒跑，退出码 3 | 3，`G1_MISSING_START`，不建输出目录，账本 0 行 |
| T2 budget=None（真跑模式，测试开关注入） | 拒跑，3 | 3，`G4_BUDGET_MISSING` |
| T3 非法值 `abc` / `-5` / `2515.5` / 空串 / `0x9d3` / `99999999` | 拒跑，3 | 3，`G2_ILLEGAL_START`（6 种） |
| T3 越界 `3601`、`3320` | 拒跑，3 | 3，`G3_START_OUT_OF_RANGE` |
| T4 合法值 2515 | 放行，退出码 0 | 0；give(折 0) 假 client 300 次调用 / 账本 300 行 / 终值 2815；nogive(前 20 例) 20 次 / 20 行 / 终值 2535 |
| T5 起始值 2515 < 账本已记录 2815（2535） | 拒跑，3 | 3，`G5_START_BELOW_LEDGER` |
| T5 用 `api_ledger_v3.py --print-next-start` 读出的值 | 放行 | 0（give 2815→3115；nogive 2535→2555） |
| T6 `--dry-run` 同时 `--test-inject-budget-none`（开关误用） | 拒绝，3 | 3，`G0_TEST_HOOK` |
| T7 干跑缺 `--budget-used-start` | 与 r3d_v2 一致（argparse 退出 2） | r3e 2、r3d_v2 参考 2，文本相同；干跑给 2515 → 0，账本在各自 outdir |
| T8 真 client 路径（不带 `--dry-run`、不带测试开关）缺值 / `abc` / `-1` | 在创建 client 之前拒跑，3 | 3，无 Traceback（只测拒绝路径，没有放行路径） |

汇总：30 个拒绝场景全部没有创建输出目录；T1–T3 全部账本行数 0；全部场景无 Traceback。

**没做到的 / 局限（如实）**
- **G6 没有单独的反向测试**：入口自己构造 budget 再传给推理实现，要让 `sys3.budget is not budget` 为真，需要改推理实现或猴子补丁，我没有做，只做了代码级断言。T2 覆盖的是 G4（budget 为空）。
- **真 client 放行路径没有被执行**（没有批准、openai 也未安装）：`LedgerClient` 包装真 `LLMClient` 的转发（`**kw` 透传 `json_mode / temperature / max_tokens / meta`）只在假 client 上验证过，真跑第一批前建议先用 `--nogive-n 5` 之类的小样本探路（需用户批准）。
- 入口里残留的第一次烟测目录 `results/entry_r3e/smoke_give_f0` 是整理前一版代码跑出的，**不作为证据**，请以 `guard_tests/` 与 `ledger_evidence/` 为准。

## 2. 累计账本
**代码**：新文件 `code/api_ledger_v3.py`（125 行，sha `1e487d4b9d0e9b2307750224bf7d6eff1d7c8268e9fb6943636bd892e97535f6`）。
- L55–L84 `LedgerClient`：包住真 / 假 client，**每次 `chat()` 先追加一行再转发**（L69–L82，加锁，`flush`+`os.fsync` 在 L80），所以抛异常或被杀的那次调用也已计入（宁多计不少计）。字段：ts、run_id、arm、fold、sid、attempt、run_seq、budget_used_start、cum_used（=起始+run_seq）。
- L87–L109 `write_run_summary`：每次运行结束在 `finally` 写汇总（正常结束 / 触发停止线 / 异常都写），文件名含 run_id，新建不覆盖；字段含 ledger 行数、账本终值、进程内 budget 计数、二者是否相等、是否停止线、`next_budget_used_start`。入口调用处 `run_cda_v3_notesgate_entry_r3e.py` L126（包装）与 L230（汇总）。
- 只写调用方给定的 v3 目录内路径；不读写 `DDx_v2_实验/`。
- 真跑默认账本 `results/entry_r3e/api_ledger_v3.jsonl`（入口 L39）；**该文件现在不存在**——它只应包含真实调用，假 client 的证据账本写在别处（`results/entry_r3e/ledger_evidence/api_ledger_evidence_fake.jsonl`、各干跑 outdir 内），避免污染真账本；测试模式写默认真账本路径会被 G0 拒绝（L101–L102）。
- **如何作为下一次真跑的 `--budget-used-start`**：
  ```
  python -B code/api_ledger_v3.py --ledger results/entry_r3e/api_ledger_v3.jsonl --print-next-start   # 打印账本全部行 cum_used 的最大值
  ```
  账本不存在或为空 → 退出码 4 并提示「须由用户确认后手工给出」。第一次真跑没有账本，起始值只能手工给（见 §5）；此后每次真跑入口会自动拒绝比账本记录更小的起始值（G5）。
- **计数口径**：按 `chat()` 调用计，与 `budget_v3.charge` 同口径；`llm_client` 内部对 5xx/429 的传输层重试不在账本内，服务端真实用量可能略高——真跑后应对照服务商后台核对一次。

**假 client 证据**（`results/entry_r3e/ledger_evidence/`；账本 sha `bfa2d5d91212d9f6625699339afdd2dab926200e69257977946d6f2d5dcead57`，共 686 行；核对脚本 `code/verify_ledger_r3e.py` 31 行，sha `1cd9f218bc50316142a28a9559eaf5c1300c408bfdf6fedb9bfdf17c0d132139`，三次全部 exit 0）：
| 运行 | 起始 | 账本行数 | 账本终值 = 汇总 = 进程内计数 | 结果 |
|---|---|---|---|---|
| give 全部两折（回应全合法） | 2515 | 646 | 3161 / 3161 / 3161 | 正常结束；折 0 300 例、折 1 346 例，共 646 = 路由需调用数 |
| nogive（回应合法） | 3300 | 20 | 3320 / 3320 / 3320 | 触发停止线，`budget_stop.json` 已写；不再发第 21 个请求 |
| give（回应全部非法，每例重试一次） | 3300 | 20 | 3320 / 3320 / 3320 | 触发停止线（重试也计数） |

三份行数总和 646+20+20=686 与账本文件行数一致。汇总 sha 见 §8。

## 3. 独立发布脚本
- **`site/publish_v3e.sh`**（47 行，sha `35f6c76e08b291b8c4323d79895c2938f7828cc07542e0b1c2ad76ad6dc4e8ba`）：用量作为参数 `publish_v3e.sh "说明" <api_used> <api_cap> [extras.txt] [--dry-run-only]`；先跑干跑验证、不通过就退出；再渲染、同步、提交；推送行与 `publish_v3.sh` L21 逐字相同；提交用内联 `-c user.name/-c user.email`。`publish.sh`、`publish_v3.sh`、`build_site.py` 未改。
- **`site/build_site_v3e.py`**（358 行，sha `3ff362386d622144481e7330a3b0c969c0c9e626b118804f39a09d9ac74d1785`）是 `build_site.py` 的新副本，与原件的差异只有三处（`site/build_site_v3e.diff`，49 行，sha `73daf6167764d2e3291254003e4e2dcc2725b477668d07a80b0cd745c2bca949`）：① `api_budget()`（L121）不再读 v2 文件，改用 `--api-used/--api-cap`（L115–L116、L319–L331）；② `v2_compare.html`/`v2_badcase.html` 两个看板不再读 `DDx_v2_实验/` 源文件，改读 `site/public/boards/` 里已发布的（已隐去病例编号的）副本（L117–L119、L303、L306）；③ `--pub-dir` 必须显式给出。
- **干跑验证**`site/publish_dryrun_check_v3e.py`（143 行，sha `099562db7eac551877d4fd0b43356841cf6345b0fc16cc79efd405a1f093f21e`），结果 `results/entry_r3e/publish_dryrun/dryrun_report.json`（sha `02f35f9123cd99d8de2d3c6c21445b1303cfdcad7ab314b45b92556cdf61cc8b`）：
  1. 审计钩子 + 打补丁的 `os.stat/lstat`：`forbidden_touch_hits = []`（open 事件 5307 次，无一命中 `DDx_v2_实验`）；
  2. 新脚本渲染结果与「原 `build_site.py`（只把 api_budget 和两个 v2 看板的读取换成不碰 v2 的垫片）」**逐字节一致**（`new_vs_orig_shim_byte_identical: true`，页面集合相同）；
  3. 与当前已发布 `site/public/` 逐文件对比：13 个文件里 `.nojekyll` 与 `boards/` 下 6 个看板副本逐字节相同；6 个 html 页有差异，差异只来自「站点生成时间」页头（2026-12-16 03:xx→04:xx）和 `timeline.html`/`code.html` 里 r3d 之后新增文件的清单行（`*.diff.txt` 可看）；页面集合相同、导航与各级标题逐页相同；KPI 行新旧都是「2515 / 3600（剩余 1085）」。**站点结构没有被破坏。**
  4. 说明：该对比的第 2 项是「新旧脚本等价」，第 3 项是「相对上次发布只有内容性变化」；两者合起来才是「没破坏站点结构」的证据，我没有声称新渲染与旧发布逐字节相同（因为站点本来就随文件而变）。
- 本脚本发布出的 KPI 数字 2515/3600 来自命令行参数，页面标签后附注「取自交接文档 L9…真跑前须孙米子本人确认」。
- 提交与发布结果见 §7。

## 4. 03:55 那次发布用的脚本 / 泄漏登记
结论与依据写在新文件 `泄漏日志_补充_发布脚本读v2文件_20261216.md`（sha `49b275644bd5f2df375ee9d52371f04530e2f9c94af05b3b80d8925fc26c84b7`），摘要：
- 提交 `35dcb6df93ffab2dc38821297b27b82b4cb6c3a4`（git 提交 03:55:14）走的是 `publish_v3.sh`（或仅差解释器路径的 `publish.sh`；没有命令日志，是由 `public` 页面时间戳、仓库快照内容、KPI 显示「2515 / 3600」而非「? / ?」推断）。
- 触发路径：`publish_v3.sh` L8 → `build_site.py` L122 `build_index` → L110–L113，**L112 读 `DDx_v2_实验/results/api_budget.json`**；另 L41、L42（两个 v2 看板源文件，L295/L298 读取）也在 `DDx_v2_实验/` 内。**已登记**。同一读取在 `publish.sh`/`publish_v3.sh` 的每次执行里都会发生，不是 03:55 独有。
- 我没有为这次登记去读那个 json、也没有列目录。另外如实补登了 `交付_优化1_严格格式与失败记录_r2.md` L3 记录的更早一次（03:03）直接读取预算文件。

## 5. 起始累计用量 2515 的出处
我自己打开原文核对（均不在禁区）：
- `/workspace/mngs-takeover/v3优化_交接/交接文档_v3优化.md` **L9**：「API 累计 2515/3600，剩约 1085 次。超出前必须先问用户。」（该文件 sha256 `a1cdfc202b6ea2e8878fd8645ab0b60157ecc6cfa4408e4f0bb5d94d1daa9460`）；
- `交付_优化3_事实核查门禁.md` **L4**：「大模型调用次数：0（累计仍为 2515/3600）」；
- `交付_优化5_LLM消融调用估算_r3.md` **L45**：「已用 2515，上限 3600，剩余 1085，停止线 3320」。
- 此后 v3 各轮交付均记 0 次调用（如 `交付_评测底座_A.md` L4、`交付_优化4_统计骨架与文字分离.md` L4、`交付_r3d_…md` 等）。

结论：**交接文档 L9 = 2515，此后 v3 各轮均为 0**，所以 v3 内有出处（交接时点的记录）。三点保留：① 该数是交接时点的记录，v3 目录里没有任何由程序持久化的账目（`budget_v3` 不持久化，所以才有 §2 的账本）；② 站点页面上的 2515 是 `build_site.py` 读 v2 预算文件得到的，**不算独立出处，我没有把它当来源**；③ **真跑前仍须孙米子本人确认一次这个起始值**（`--budget-used-start 2515`）；若她给出别的数，以她的为准。

## 6. 另外几点
1. **白名单**：本轮不改白名单。监督员倾向取 58 条、由监督员最终拍板。**那 52 条通过门禁的候选笔记仍是候选：在第 5 条的给 / 不给折外对照跑完之前，一律算「未经折外对照验证」，不算采纳。**
2. **site_log 时间更正**（原条目不动，在新增条目里写更正）：上一条（第 41 条，记 03:57）发布实际是 git 提交 03:55:14、远端引用 03:55:17 更新（`site/repo` 的 `git log --format=%ci` 与 `.git/refs/remotes/origin/main` 修改时间）；调度方 / 监督员记录的发布时 box 时钟为 03:55:21，我在 box 上没有对应时刻的文件时间戳可复核，所以两种记法都写明，结论都是「03:57 不对」。顺带发现 site_log 里第 38 条记 04:06、第 40 条记 04:16，比实际提交时间晚（对应提交 `5e1724f` 03:45:57、`598ef02` 03:47:34；写入时 box 时钟还没到 04:06），一并在更正里说明，同样未改原行。
3. **0 次调用**：见 §0；累计仍 2515（以交接文档 L9 + 各轮 0 调用口径）。
4. **需向监督员 / 用户索取的**：真跑前需要用户确认 2515 起始值；若要核对 v2 预算文件的当前值、或 v2 报告，须由监督员/用户提供——本轮没有也不会自己去取。第一次真跑前还需 `pip install openai` 与 key 的环境变量（我不读 key）。

## 7. 提交与发布
（见最终汇报与 site_log 新增条目；提交由 `site/publish_v3e.sh` 完成，提交号在发布完成后另记于 `交付_r3e_发布记录.md`。）

## 8. 文件 sha256
- code：见上文各节；r3d_v2 `9b3cfb3d35353e3e5eece047872a66fc5add775c15772feca1f8288281a52269`、`budget_v3.py` `149ec766a86ec4d9d3a94281cce4ed0bd888e3597c0bc80b79e29d1265bc019c`、`cda_infer_v3_notesgate_stop.py` `1c0c2aba28493fa580bac5b7b59e3e8a2a49d2e0acd6b9a39c35d7312b33ae8e`（三者本轮未改，L40 `import budget_v3`，L274 `self.budget = budget`，`None` 不启用停止线——入口的 G4/G6 就是堵这个口子）。
- 未改动的发布相关原件：`publish.sh` `350bb365a4b529c7b69680315afbbb8eadc1e6d2506ce1894438e9166a89b3f7`、`publish_v3.sh` `09288a694cce02edf3735b115a86b002f94b2a8ecaeaeac251f64d5c1cf4a4ef`、`build_site.py` `c5ac99bb2c0d940ac6ca7fd651712ee0575e8b0683d7bc0644bb7cd961e86236`。
- 账本汇总：give `8fde136746082b5694b8824812843399b5784b4741677c253248168db6da6f6d`；nogive `8537485667ee0e1979582efb37b3acb473961b5a2efeb67cbd812b2ad2e5a780`；give-bad `620505858465fd48e8a664dffe2057e0f2228abce2720bd9582c396811310288`。
