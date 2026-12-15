# 补充交付：白名单 role 说明 r3c（照代码）＋ 三个 r3 副本端到端真实数据跑的前置证据 ＋ 最终冻结清单 r3 待办


本文件是 r2：上一份 补充交付_role说明r3c_端到端前置证据_最终清单r3待办.md（sha256 1cce4ec9e0d035eb3582e21421341f811d840e37ef6178768bb8b151c942ee2e）里 diff_vs_r14/diff_fills_r15_vs_r14.tsv 的 sha 被我写短了，本份已按实测完整值改正；上一份保留不改，以本份为准。
写于 2026-12-16（UTC+8）。本轮大模型调用次数：0。未做端到端真实数据跑；未出最终冻结清单 r3。没有打开 DDx_v2_实验/results/ 与 DDx_v2_实验/raw_llm/；打开过 DDx_v2_实验/code/run_ddx_v2.py（不在禁区）。未删除、未覆盖任何已有文件。

## 一、白名单 role 说明（新文件）

- 新文件：config/v2_train_oof_whitelist_r3c_role_按代码.json
  sha256 4cbe15bf40232a07d06facd42043d0f1f26fa2fc71274729388c1b2bfbd8ce0b
- 旧文件保留未动：config/v2_train_oof_whitelist_r3.json（60426ed1fe6bd99259163cf5d618eaf2a8db792c3447a3e0a90b464ad68f9efc）、config/v2_train_oof_whitelist_r3b_role说明.json（e44c4272dffcd18ef7c4f3d992c012faaea59f62a8ab3910fb18f18a7aabc4c0）。
- 5 个白名单成员的路径与 sha 与 r3 完全相同（生成脚本里逐项比对为 True）。notes_for_test.json 按监督员裁定保留在白名单。
- 新文件里没有「待监督员裁定」字样（检查为 False）。
- notes_for_test.json 的 role 改为：「训练集两折第二阶段笔记判定后挑出的笔记集合，不是测试集预测」。依据 DDx_v2_实验/code/run_ddx_v2.py（sha256 cfa140595e05d12b98ea73ec613fb27a9c2e2092a0da9b1a097990286590b262），本轮打开核对的原文：

      316 
      317     # Accepted-only notes for test
      318     accepted_notes = [n for n in notes_final['notes']
      319                       if (n.get('decision_rule') or {}).get('status') in ('accepted', 'candidate')]
      320     # prefer accepted
      321     acc = [n for n in accepted_notes if (n.get('decision_rule') or {}).get('status') == 'accepted']
      322     if len(acc) >= 5:
      323         test_notes = {'notes': acc, 'n_notes': len(acc)}
      324     else:
      325         test_notes = {'notes': accepted_notes, 'n_notes': len(accepted_notes)}
      326     (OUT / 'notes_for_test.json').write_text(
      327         json.dumps(test_notes, ensure_ascii=False, indent=1), encoding='utf8')
      328 
      329     # Test E1 refresh
      330     print('Fitting E1 on full train for test...', flush=True)
      331     ev = EvidenceModel().fit(train_ids)
      332     e1_preds, _ = ev.predict_cases(test_ids)

  - L318–325：从 notes_final（第二阶段结果）里取 status 为 accepted 或 candidate 的笔记；accepted 不少于 5 条时只用 accepted，否则把 candidate 一起放进来。
  - L326–327：写出 notes_for_test.json，内容结构是 {'notes': [...], 'n_notes': ...}，即笔记本身。
  - 写入时间早于 L329 起的步骤：L329 注释「Test E1 refresh」，L331 用全量训练集重拟合 E1，L332 在测试集上预测。
  - 上游：notes_final 来自 phase2_flips（L306 调用，函数在 L119），其 folds 来自 phase1_oof(train_ids, n_folds=2)（L295）。
  - 如实说明：phase2_flips 内部 L137–139 为了给选出的病例算 CDA 基础分，用全量训练集拟合了一个 E1（L139）；选出的病例来自训练集各折 held（L126–133），不是测试集病例。
  - 内容核对：我没有打开 notes_for_test.json（在禁区 results/ 下）。「内容是笔记文本、不含测试集预测或指标、不算泄漏」依据的是写文件代码的结构，并由监督员直接核对该文件真实 sha 与交接清单一致来支持。
  - 「11 条」：只出自交接文档（交接文档_v3优化.md 第 25 行「notes_for_test.json=采纳 11 条笔记」、第 52 行「采纳 11 条」），不是我核实过的条数。
- 说明：r3 守卫副本默认读的白名单仍是 config/v2_train_oof_whitelist_r3.json（test_guard_v3_r3.py 的 DEFAULT_WHITELIST）。r3c 只是 role 说明文件，成员路径与 sha 与 r3 相同，本轮没有改任何守卫代码。

## 二、三个 r3 副本端到端真实数据跑：前置证据（等孙米子本人批准后执行）

状态：未执行。监督员已放行，但要等孙米子本人点头；其他代理的同意不算。

### 1. 不导入、不创建大模型客户端的代码证据

| 副本 | sha256 | 守卫安装行 | 项目内 import 行 |
|---|---|---|---|
| code/stats_skeleton_v3_r15_perfold_guarded_r3.py | 9e393249d756468eced4915f54de459ec9c72b12a04be4672db4695e6d49c7ac | L10 | L21 paths_v3，L22 stats_skeleton_v2，L23 stats_skeleton_v3_r14，L24 train_stats_skeleton |
| code/fact_gate_v2_guarded_r3.py | 2093921404a062cc49e8cd18a5436030ffc4056d84f1c9099df11f2d85030cb2 | L17 | L28 paths_v3，L29 fact_gate，L30 stats_skeleton_v2，L31 train_stats_skeleton |
| code/notes_contrast_oof_v2_guarded_r3.py | 7fd797c0dc060f31363bcd49e216042de19bcf98d694c7eb4f1397a235950ce4 | L12 | L22 paths_v3，L23 train_stats_skeleton，L24 notes_contrast_oof_v1，L25 graded_p2_v3_2d，L26 eval_oof |

- 对三个副本及其依赖（stats_skeleton_v2、stats_skeleton_v3_r14、train_stats_skeleton、fact_gate、fact_gate_v2、notes_contrast_oof_v1、graded_p2_v3_2d、eval_oof、paths_v3、test_guard_v3_r3、stats_skeleton_v3_r15_perfold、notes_contrast_oof_v2）检索 openai|llm_client|LLMClient|requests|api_key|siliconflow|chat(|urllib|http|importlib|__import__|notes_v2：均无命中（v2 的 ontology.py、evidence.py 只导入标准库、numpy、sklearn）。
- 运行时检查（只 import 模块，不执行 main，不读数据）：逐个导入三个副本后，sys.modules 中名字含 openai / llm_client / httpx / requests / aiohttp 的模块为 []，没有加载 llm_client.py。
- 大模型调用次数：0（三个副本没有调用入口）。

### 2. 批准后使用的命令与新输出目录（尚未执行）

在 DDx_v3_优化/ 下，PY=/workspace/mngs-takeover/venv-mngs/bin/python：

    $PY -B code/stats_skeleton_v3_r15_perfold_guarded_r3.py --outdir results/e2e_r3_guarded_skeleton_r15
    $PY -B code/fact_gate_v2_guarded_r3.py --outdir results/e2e_r3_guarded_fact_gate
    $PY -B code/notes_contrast_oof_v2_guarded_r3.py --outdir results/e2e_r3_guarded_notes_contrast --skel-root results/skeleton_v3_r15_perfold

- 三个新输出目录目前都不存在（检查过）。
- fact_gate 副本的 --outdir 默认是 results/fact_gate_v2（L264），必须显式给新目录；它按文件检查、拒绝覆盖已有文件（L43–44），但没有拒绝已存在的目录。
- notes_contrast 副本在输出目录已存在时拒绝运行（L115–116）。--skel-root 仍用原骨架产物 results/skeleton_v3_r15_perfold，这样和原版对照时输入一致；骨架副本的新产物另作比对。
- 原版命令参照：骨架 $PY -B code/stats_skeleton_v3_r15_perfold.py --outdir results/skeleton_v3_r15_perfold；笔记对照 $PY -B code/notes_contrast_oof_v2.py --outdir results/notes_contrast_r2；事实门控 /workspace/mngs-takeover/.venv/bin/python -B code/fact_gate_v2.py --outdir results/fact_gate_v2_final3。副本运行时统一用 venv-mngs，若与原版环境不同导致差异，要如实写出。

### 3. 与原版已有产物的比对方法

对每个 JSON 文件先读入，再用 json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',',':')) 规范化后算 sha256（排序键 sha）；非 JSON 文件按原始字节 sha256。同时报告原始字节 sha 是否相同，键顺序不同只算键顺序差异，不算内容差异（键顺序原因见 results/keyorder_evidence_r3/keyorder_evidence_r3.json）。还要比较文件清单是否一致。

原版已有产物（本轮只读，原始字节 sha256）：

- results/skeleton_v3_r15_perfold/
  - fold0/fills_v3.json e535c12d6bbfb062f9a38bc96fff188f6e67539b433bee5960b27d1cbaff564f
  - fold0/meta.json 7c1bf53320fe448402f2d0a8bbbb50b3da60972cdb8e9b655f6fb1ef5abb7587
  - fold0/notes_pool80_skeleton_v3.json 941dda18e89d18f384ea839a240dcad76bd3967a8079d4b42f1224c10e4d8807
  - fold1/fills_v3.json a9810ef5494d2dc9e62a4e37201fadf120e279fb111f18f080e095c76de0fd1f
  - fold1/meta.json 27c4c2b97a9b6cf244a537bcc794878a2c72fd7bc9f2d85f5eab8296124f03fd
  - fold1/notes_pool80_skeleton_v3.json 11a1fa16220523bac190b16fcc45da85df2beca90cafa6692e9f2eeff503b345
  - diff_vs_r14/diff_fills_r15_vs_r14.tsv ee1b9b6af641244ae1a937cd8c64896885817db5b7d11ac818b09c0ce3f93562
  - diff_vs_r14/diff_summary.json 3507c7aab8dcda9c0f32e467a2fc9fa50c59e1882c588c29d0097e12573f2ebe
  - 注意：diff_vs_r14/ 不是骨架脚本本身写出的（骨架脚本只写 fold0/ 与 fold1/ 各三件，见副本 L126–128、L134–138），比对时只比 fold0/、fold1/ 六件，diff_vs_r14/ 单独注明。
- results/fact_gate_v2_final3/
  - gate_v2_pool80.json 62c341371fb7b0f429609dc233052ae9e87ecbd463e85235d42325593414d0e4
  - gate_v2_summary.json 083f38d1aa3bb5c49c30a7e62b06ec7c1cb46b73d6c7854a47e936470d9fdb1b
- results/notes_contrast_r2/
  - preds_A_no_notes.json f98ced101af1a911c962d5eecae6b486401c7a4bd41ab3f90ea331de24e1b815
  - preds_B_gate6.json 25ab825bd670db991f2161d720aaced1f3f26cfed30375e1aff1865222e2557c
  - preds_C_gate6_plus_NA.json e81c5c602a0b96608171f45d04aae67f4a0ab3db286b72e56487de6886474614
  - preds_C_only_NA.json 00d9abbd6bc66603fdb58d3609d74b10e37637675b518a8054d3b919b96c95c6
  - summary.json 74d6664000b0c5f27526c19459da60e9a859b0acf77a244312ea01b60eb69a7f

以上是原版产物的原始字节 sha，不是排序键 sha；排序键 sha 在真跑之后对原版与副本同时计算并列出。

## 三、最终冻结清单 r3 待办（本轮不出 r3）

1. 写明「终评只许用 r2，r1 作废」：唯一可用的终评脚本 code/final_eval_test_once_v3_r2.py（sha256 3edcd2701cd9af457f98f8eda52222888e365c15235a58606aa9403e60449911）；r1 code/final_eval_test_once_v3.py（sha256 579ee27df2748c33cad87808bdc6b6351e75a778d5b63805f7d186c3cc1dd101）作废，保留不删不改。
2. 写入三个 r3 副本的 sha（见上文表格）和新 role 文件 config/v2_train_oof_whitelist_r3c_role_按代码.json 的 sha 4cbe15bf40232a07d06facd42043d0f1f26fa2fc71274729388c1b2bfbd8ce0b。
3. 终评命令里的三个占位符 <最终冻结清单>、<方案名>、<测试集预测文件>：写明「真跑完、方案定下来后填成具体路径并补测试集预测文件 sha，才算最终冻结；带占位符的清单不能用于终评」。
4. 前置顺序：监督员说端到端真实数据跑要排在最终冻结之前，而端到端卡在等孙米子本人批准；所以本轮不出 r3。
