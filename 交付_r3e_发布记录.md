# r3e 发布记录

- 发布脚本：`site/publish_v3e.sh`（不调用 `build_site.py`；全程不碰 `DDx_v2_实验/`）。命令：`bash site/publish_v3e.sh "<说明>" 2515 3600 <绝对路径>/results/entry_r3e/publish_extras_r3e.txt`。
- 提交 `d6028b6263ae7d1ee166c0f923427239482a212e`（缩写 d6028b6），提交时间 2026-12-16 04:10:31（Asia/Shanghai，git %ci）；`git ls-remote origin refs/heads/main` 返回同一哈希，说明推送成功。同步 140 个文件（含交付文、泄漏日志补充、`results/entry_r3e/` 里的测试与账本证据文件、`site/build_site_v3e.py` 等）。
- 过程说明（如实）：第一次执行在「同步附加文件」一步因 extras 清单我给了相对路径而退出（`line 40: No such file or directory`），此时 `site/public` 已重新渲染、仓库工作区已部分同步，但没有提交、没有推送；改用绝对路径重跑后成功。脚本的各步骤都是幂等的复制/渲染，所以没有留下半成品提交。
- 干跑验证目录（每次发布前自动新建一份）：`results/entry_r3e/publish_dryrun/`（手工跑）、`publish_dryrun_20261216_040747`、`…_041010`、`…_041025`。最后一份（正式发布前）：`new_vs_orig_shim_byte_identical=true`；与已发布副本对比只有 `index.html`、`timeline.html` 各 2 行不同（分别是新增的 KPI 出处说明与时间线新增文件行）。`forbidden_touch_hits` 均为空。
- 站点 KPI 现在显示「2515 / 3600（剩余 1085）」并附注「累计用量取自交接文档 L9…真跑前须孙米子本人确认」。
- 本文件产生后再提交一次，提交号见最终汇报。
