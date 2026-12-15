# 交付：候选冻结清单 r3_candidate「候选（端到端和真跑都未完成）」

写于 2026-12-16 04:4x（UTC+8）。**这不是最终冻结。** 端到端跑完、真跑定下方案后另出一份，那一份才算最终冻结，只有那一份能给终评用。

## 产物（路径相对 DDx_v3_优化/）
| 文件 | sha256 |
|---|---|
| results/item11_freeze_r3_candidate/freeze_manifest_候选_端到端和真跑都未完成_r3_candidate_20261216_044258.json | f20aa9f8f56b998534a35db69ec4605f9b24850540b949bd49e1e3b41106033c |
| code/freeze_manifest_candidate_r3_candidate.py（生成器，85 行） | 3770f26c3ce7b82580187431e53ed5a947270059eb23f3e089c90a4e51cec67b |

运行命令：`/workspace/mngs-takeover/venv-mngs/bin/python -B code/freeze_manifest_candidate_r3_candidate.py`（输出文件用 O_CREAT|O_EXCL 写入，已存在即拒绝；复跑会另生成带新时间戳的文件）。

## 内容核对
- 文件名与 status（清单 L4）均含「候选（端到端和真跑都未完成）」；另有 not_final_freeze=true、usable_for_final_eval=false。
- 基础：results/item11_freeze_r2g/freeze_manifest_candidate_r2g_20261216_043708.json，sha256 bc89314bdc01ba00b40cb53593f34e7157da40d1ec77e8f5e1149892a8c4a280（未改）。r2g 的 45 个文件逐个磁盘重算，mismatch 为空；追加 r3c 与本生成器，共 47 个文件；生成后再逐个重算，mismatch 为空。
- 「终评只许用 r2，r1 作废。」（清单 L512）。磁盘重算：
  - code/final_eval_test_once_v3_r2.py 3edcd2701cd9af457f98f8eda52222888e365c15235a58606aa9403e60449911
  - code/final_eval_test_once_v3.py（r1，作废，不删不改） 579ee27df2748c33cad87808bdc6b6351e75a778d5b63805f7d186c3cc1dd101
- 三个 _guarded_r3（磁盘重算，清单 L528–545；端到端状态均写「未跑（等孙米子本人批准）」）：
  - code/stats_skeleton_v3_r15_perfold_guarded_r3.py 9e393249d756468eced4915f54de459ec9c72b12a04be4672db4695e6d49c7ac
  - code/fact_gate_v2_guarded_r3.py 2093921404a062cc49e8cd18a5436030ffc4056d84f1c9099df11f2d85030cb2
  - code/notes_contrast_oof_v2_guarded_r3.py 7fd797c0dc060f31363bcd49e216042de19bcf98d694c7eb4f1397a235950ce4
- 新 role 说明 r3c：config/v2_train_oof_whitelist_r3c_role_按代码.json 4cbe15bf40232a07d06facd42043d0f1f26fa2fc71274729388c1b2bfbd8ce0b（清单 L547 起）。
- 终评命令原文（L522）沿用 r2g，三处占位符 <最终冻结清单>、<方案名>、<测试集预测文件> 保留；L558 标明「待填……带占位符的清单不能用于终评」，测试集预测文件 sha 记为「待填」。
- limitation_7（L523）沿用 r2g 原文，仍记为局限。
- 金标、测试集/训练集划分、E1 phase1 两文件的 sha 沿用 r2g 中从交接清单取得的记录（opened=false），本轮未打开。

## 合规
- 大模型调用 0 次。未打开、未搜索 DDx_v2_实验/results/ 与 raw_llm/；未评测试集；未真跑；未做端到端。
- 未删除、未覆盖任何已有文件；根目录无 FINAL_EVAL_LOCK*，无 results/final_eval_test_output。
- 交接文件核对：已完整读交接文档（79 行）。文件清单共 26923 行，其中 2289 行位于 DDx_v2_实验/results/ 或 raw_llm/，按禁令跳过未核；其余 24634 行核对，内容不一致 2 个（均为 DDx_v2_实验/code/__pycache__/ 下 .pyc）另加清单文件自身；缺失 17025 个，其中 16957 个在 .venv/lib（.venv 目录已不存在），其余为各处 __pycache__ 与 work_err/out 等。DDx_v3_优化/ 不在交接清单内。
- 本清单只登记文件，不含新的医学判断；不改金标。
