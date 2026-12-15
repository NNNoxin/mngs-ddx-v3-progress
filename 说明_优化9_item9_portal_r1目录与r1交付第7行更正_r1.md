# 第 9 条结项前说明：results/item9_portal_r1/ 是什么，以及对 r1 交付第 7 行的更正

时间：2026-12-16 04:12（Asia/Shanghai）。本轮 API 调用 0 次。未读测试集；没有打开、列出或搜索 DDx_v2_实验/results/ 与 raw_llm/。本文件为新文件，原文件不动；本轮不发布。

## 1. results/item9_portal_r1/ 是什么、怎么产生的
- 它是**知识表 r1 四级标注的第一次运行产物**，不是入口关键词抽取。
- 产生经过：知识表 r1 第一次运行时，输出目录沿用了已作废的「入口关键词」思路的命名 portal，写成了 results/item9_portal_r1/。随后用正确的名字 results/item9_knowledge_r1/ 又跑了一次。两个目录都保留，没有删除。
- 目录时间：results/item9_portal_r1/ 为 2026-12-16 03:50:20，results/item9_knowledge_r1/ 为 03:50:27（Asia/Shanghai，目录 mtime）。
- 生成脚本：code/knowledge_levels_item9_r1.py（sha256 6d4ade8869309f939a08460b5eb623421f1d5c3182fd414a0ded98dd17e8b65a），输出目录由 --outdir 指定（该脚本第 10 行）；知识表为 config/pathogen_knowledge_item9_r1.json（summary.json 第 2–3 行记录 kb 与 kb_sha256 ecb673ce…de2）。
- 运行命令没有写进脚本或日志，无法从文件还原当时的命令行；上面的脚本归属是依据产物内容（kb 字段、文件名）判断的。

5 个产物：
| 文件 | 内容 | 数据行数（不含表头） |
|---|---|---|
| funnel_items_kb_level.tsv | 漏斗条目逐条的知识表级别 kb_level 与匹配依据 kb_match | 8578 |
| funnel_groups_kb_levels.tsv | 漏斗三组的 A/B/C/D 计数与比例 | 3 |
| funnel_groups_kb_by_species.tsv | 三组按菌种汇总的级别与条数 | 892 |
| e1_missed_gold_items_kb_level.tsv | E1 漏选金标条目逐条的级别 | 394 |
| summary.json | 三组汇总、E1 全部漏选金标的级别汇总、api_calls 0、test_split_read false | — |

funnel_groups_kb_levels.tsv（第 2–4 行）：漏选 141 = A5/B24/C100/D12；已报对 257 = A10/B79/C145/D23；背景 8180 = A114/B433/C1074/D6559。

## 2. 与 results/item9_knowledge_r1/ 的逐字节比对
diff -r results/item9_portal_r1 results/item9_knowledge_r1 无输出，退出码 0。逐文件 sha256：
| 文件 | item9_portal_r1 | item9_knowledge_r1 | cmp |
|---|---|---|---|
| e1_missed_gold_items_kb_level.tsv | 35890f9cce435e3e2125e173d59c4aa5bd1c61bb17a1af679483efa35b294a23 | 35890f9cce435e3e2125e173d59c4aa5bd1c61bb17a1af679483efa35b294a23 | 相同 |
| funnel_groups_kb_by_species.tsv | 1e48785708e450c183ae69a8bca9bae593a574a3bc9071fe50472585367ab1ce | 1e48785708e450c183ae69a8bca9bae593a574a3bc9071fe50472585367ab1ce | 相同 |
| funnel_groups_kb_levels.tsv | dbf8b127ae62b0713915769e93658993211dfe4421a8fb1437b3beeca2d5b807 | dbf8b127ae62b0713915769e93658993211dfe4421a8fb1437b3beeca2d5b807 | 相同 |
| funnel_items_kb_level.tsv | ccc7af37ae22b29649a1d5ab65eaea94d7cc6b24db51209759d38b22b9791f49 | ccc7af37ae22b29649a1d5ab65eaea94d7cc6b24db51209759d38b22b9791f49 | 相同 |
| summary.json | b204d261930c72d4974fe04ab651f469a7c60244f6c7ec937216ec492859655f | b204d261930c72d4974fe04ab651f469a7c60244f6c7ec937216ec492859655f | 相同 |

**结论：两个目录完全相同，5 个文件逐字节一致，没有不同之处。** 以 results/item9_knowledge_r1/ 为准。

## 3. 入口关键词那条思路没有跑过
**入口关键词（人工瓣膜、内植物、术后、心内膜炎）那条思路没有跑过：没有建入口词表，没有做入口关键词抽取，没有任何入口关键词的抽取产物。** results/item9_portal_r1/ 只是名字带 portal，内容是知识表标注。医学审核已认定本数据全部为新生儿血标本，入口思路作废。后来做的新生儿高危因素词表是另一件事，见结项文。

## 4. r1 交付中的原文位置与更正
- 文件：交付_优化9_新生儿血标本知识表_r1.md（sha256 b4c2cdbbbaceeda521f37a680aa41c9cbe5e8942c11722703721dab9405cb13d），**第 7 行**。
- 原文：「此前「入口关键词」（人工瓣膜、内植物、术后、心内膜炎）思路作废，没有建词表、没有抽取，results/ 下没有 portal 词表文件。」
- 问题：这句话本意是说没有入口词表文件，但写成「results/ 下没有 portal」，与实际存在的 results/item9_portal_r1/ 目录相矛盾，容易误读。
- 更正为：「此前「入口关键词」思路作废，入口关键词那条思路没有跑过，没有建入口词表、没有做入口关键词抽取。results/item9_portal_r1/ 目录存在，但它是知识表 r1 第一次运行时用错的目录名，内容是 5 个知识表标注产物，与 results/item9_knowledge_r1/ 逐字节相同，不是入口关键词产物。」
- 同一文件第 64 行已写明：「results/item9_portal_r1/ 是本轮第一次运行时用错的目录名（沿用了已作废的入口思路命名），内容与 results/item9_knowledge_r1/ 逐字节一致，保留不删，以 item9_knowledge_r1 为准。」第 64 行的说法正确，本次比对再次确认。
- 原文件不动。
