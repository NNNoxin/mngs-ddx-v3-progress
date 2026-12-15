# 交付补充：规则定稿 med_r3f 已知局限补充

时间：2026-12-16 03:3x（Asia/Shanghai）　API 调用：0　测试集：未读
本文件是补充说明，不改 \`config/medical_rules_med_r3f.json\`（sha256 \`95387992d9c41a125339edf5b5f2509345b3e2e33a74e4461f43fc2fa3bb518f\`），也不改 \`交付_规则定稿_med_r3f.md\`（sha256 \`fc3ef7e2da3640ffe4153ef4d160c13a5ad39bacbb04348765b2fde8235665e7\`）。
医学审核复核报告：\`/workspace/mngs-takeover/医学审核/医学审核_med_r3f复核_20261216.md\`（sha256 \`54c26cf7a1891ba219c8702123d7f793cbfc1f9f8e3ce79feff7e24bb9fef835\`）。复核结论：通过，可以冻结；L1 为不阻塞冻结的已知局限。监督员已把 r3f 定为冻结版。

## 1 已知局限：中文名缺失或带 * 的 never_drop 种，属级规则匹配不到
属级规则按中文名词干做后缀匹配（\`code/medical_rules_r3.py\` 的 \`match_entry\`）。中文名缺失（写作「-」）或以「*」结尾的条目，匹配不到对应的属级 never_drop 名单。训练集立克次体共 3 条：

| 数据中文名 | 拉丁名 | 病例 | 属级规则「立克次体属」 | 说明 |
|---|---|---|---|---|
| 猫蚤立克次体 | Rickettsia_felis | FDMS0001215 | 能匹配到 | 人类蚤传斑点热病原，按属级保护，只不删、不升级（复核 L2 通过） |
| 立克次体* | Rickettsia_argasii | FDMS0000438 | 匹配不到（中文名以 * 结尾） | 对人致病性未确立。医学审核确认按只记录、不参与判定可以（复核 Q1） |
| - | Rickettsia_raoultii | FDMS0000075 | 匹配不到（中文名为「-」） | 医学审核指出它是已知人类致病种（蜱传立克次体病），按命名本应受保护。训练集里 E1 没有报出它，对训练结果没有影响（复核 L1） |

## 2 r3f 不改；以后新版本的处理
- r3f 本身不改。
- 以后如果出新版本，再按拉丁名预先写定补匹配：名单按分类学确定，不看测试集。

## 3 diff 文件的生成命令
\`results/med_r3f_build/medical_rules_r3e_to_r3f.diff\` 是手工生成的，\`code/build_med_r3f.py\` 复跑不会产出它。实际使用的命令（在 \`DDx_v3_优化/\` 下执行）原样如下：

\`\`\`
diff -u config/medical_rules_med_r3e.json config/medical_rules_med_r3f.json > /tmp/r3e_r3f.diff; cp -n /tmp/r3e_r3f.diff results/med_r3f_build/medical_rules_r3e_to_r3f.diff
\`\`\`

该 diff 的 sha256：\`87026a8c4c2ba44ffec2871c591ce3ec0826ccf6a74efd530861df89e243405f\`。复现时可以把输出重定向到新的文件名，再与它比较 sha256，不要覆盖已有文件。

