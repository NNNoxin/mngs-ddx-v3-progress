# 交付：规则定稿 med_r3f（按医学终审 R1–R4 修订）

时间：2026-12-16 03:3x（Asia/Shanghai）　API 调用：0　测试集：未读　未运行评估
**用途：r3f 只给第 2 条「不许比 E1 更差」保护用；第 6/7/8 条已按负结果结项，不重开。第 2 条主口径关闭补报，只保留删除与保护；补报只作附录里的敏感性分析，只在开发折上跑。**
r3e 和其他已有文件均未改动。医学终审报告：\`/workspace/mngs-takeover/医学审核/医学审核_med_r3e终审_20261216.md\`（sha256 \`9ca8cc2e…d99d\`），已读全文。

## 1 文件与 sha256
| 文件（相对 DDx_v3_优化） | sha256 |
|---|---|
| config/medical_rules_med_r3f.json | 95387992d9c41a125339edf5b5f2509345b3e2e33a74e4461f43fc2fa3bb518f |
| code/build_med_r3f.py | 5e14eba662f4a49e53e22e6b31232e363947baa2f493502d347ade97690e799d |
| results/med_r3f_build/medical_rules_med_r3f.json | 95387992d9c41a125339edf5b5f2509345b3e2e33a74e4461f43fc2fa3bb518f |
| results/med_r3f_build/r3f_checks.json | 6c8c9c9bf259fb44c0ddea7da70158053ed2c8f919756d4ee8fa2468c8f2ea06 |
| results/med_r3f_build/medical_rules_r3e_to_r3f.diff | 87026a8c4c2ba44ffec2871c591ce3ec0826ccf6a74efd530861df89e243405f |
| results/med_r3f_build_repro/medical_rules_med_r3f.json | 95387992d9c41a125339edf5b5f2509345b3e2e33a74e4461f43fc2fa3bb518f |
| results/med_r3f_build_repro/r3f_checks.json | 6c8c9c9bf259fb44c0ddea7da70158053ed2c8f919756d4ee8fa2468c8f2ea06 |
| config/medical_rules_med_r3e.json（基础，未改） | d657584aa3acd8dbda2bea3a119b801c260ec4bf3ae0eac6e60e6e0703b18363 |
| code/graded_p2_v3_3c.py（未改） | d81f1177b8202d4c1e7aefd236ff2d0ad00fd2f2a1c67e0dd5151b37a2ac099d |

## 2 复跑命令
在 \`/workspace/mngs-takeover/new-chat/outputs/coco接管_20261210/DDx_v3_优化\` 下：
\`\`\`
/workspace/mngs-takeover/venv-mngs/bin/python -B code/build_med_r3f.py --outdir results/med_r3f_build_repro_supervisor
cmp config/medical_rules_med_r3f.json results/med_r3f_build_repro_supervisor/medical_rules_med_r3f.json && echo identical
\`\`\`
- \`--outdir\` 目录已存在时报错退出（已验证，退出码 1）。
- 已复跑到 \`results/med_r3f_build_repro/\`：\`medical_rules_med_r3f.json\`、\`r3f_checks.json\` 与首次生成逐字节一致，r3f 也与 \`config/medical_rules_med_r3f.json\` 逐字节一致。
- 生成脚本断言：sources 中不再有「整类never_drop是保守折中」；无「待补文献」；drop 条件不含炎症；\`rescue.enabled_main=false\`；\`require_inflam_support=false\`；never_drop_types 不含 ntm；4 个复合群成员都在两份名单中。

## 3 R1：NTM sources 文字
- \`sources.never_drop_types.ntm\` 删除「整类never_drop是保守折中，非「NTM检出即致病」」，改为「r3f 采用限定口径：never_drop 只保留鸟胞分枝杆菌复合群、脓肿分枝杆菌复合群、堪萨斯分枝杆菌（医学审核定稿与终审 A1）」。
- 原句移入 \`never_drop_ntm_rule.notes_history.r3e_sources_whole_class_phrase\`。

## 4 R2：复合群成员
- \`species_limited_cn\` 由 3 个名字补为 7 个，按分类学预先写定，没有依据数据挑选：
  - 鸟胞分枝杆菌复合群：鸟分枝杆菌、胞内分枝杆菌、嵌合分枝杆菌
  - 脓肿分枝杆菌复合群：脓肿分枝杆菌、马赛分枝杆菌、博莱分枝杆菌
  - 堪萨斯分枝杆菌：堪萨斯分枝杆菌
- 新增的 4 个名字同步加入 \`never_drop_species_cn\`。
- 脓肿分枝杆菌复合群亚种核对：复合群包括 subsp. abscessus、subsp. massiliense、subsp. bolletii，中文名按终审为脓肿分枝杆菌、马赛分枝杆菌、博莱分枝杆菌，已全部列入，不需要再补。\`species_names.tsv\` 中没有单独的 M. massiliense / M. bolletii 条目；如果数据用其他中文写法，匹配不到，需另出新版本补充。
- \`match_note\` 中「若后续出现按复合群成员计入」已删除，改为：匹配代码只按名单中的名称匹配，不会自动把复合群其他成员计入；名单以外的名称不受保护。

## 5 R3：别名路径与立克次体
### 5.1 实际路径
- 交付文之前写的 \`results/graded_p2_r3/medical_alias_map.json\` 不存在。实际文件是 \`results/graded_p2_r3/run/medical_alias_map.json\`（sha256 \`1d7271fe…4461\`）。
- 匹配代码：\`code/medical_rules_r3.py\` 的 \`match_entry\` / \`build_alias_map\`。属级规则：名单项以「属」结尾时，按去掉「属」的词干做后缀匹配。
- 名称规范化别名表：\`DDx_v2_实验/artifacts/aliases.json\`（sha256 \`01bc49f4…bffc\`），只含结核分枝杆菌复合群，不含立克次体。
- r3f 的 \`genus_match_semantics\` 已更正，并新增 \`alias_and_match_paths\`。

### 5.2 训练集立克次体种名表（只用训练集）
数据来源：\`split_train.tsv\`、\`candidates.parquet\`（按训练集过滤）、\`mac_inputs/species_names.tsv\`、E1 训练集折外预测。

| 拉丁名 | 数据中文名 | 训练集候选条目数（病例） | 属级规则「立克次体属」是否匹配 | E1 是否报出 | 致病性判断 | 依据 | 处理 |
|---|---|---|---|---|---|---|---|
| Rickettsia_felis | 猫蚤立克次体 | 1（FDMS0001215） | 是 | 否 | 对人致病（蚤传斑点热病原） | Parola P. Clin Microbiol Infect 2011;17(7):996-1000；医学审核出处定稿记立克次体属级为工程约定 | 保留 never_drop，只不删、不升级 |
| Rickettsia_argasii | 立克次体* | 1（FDMS0000438） | 否（名称以 * 结尾） | 否 | 对人致病性未确立：仅从澳洲蝙蝠软蜱分离，未找到人类感染报道；也没有证据表明它是对人不致病的蜱内共生体 | Izzard L, et al. Ticks Tick Borne Dis 2018;9(6):1484-1488. DOI 10.1016/j.ttbdis.2018.07.007 | 当前匹配不到；不满足改只记录的条件，列为待医学审核确认 |
| Rickettsia_raoultii | -（无中文名） | 1（FDMS0000075） | 否（中文名为「-」） | 否 | 对人致病（蜱传淋巴结病/SENLAT 病原之一） | Mediannikov O, et al. Int J Syst Evol Microbiol 2008；CDC EID 2014;20(5)「Human Infections with Rickettsia raoultii, China」 | 当前匹配不到；记录此匹配缺口 |

- 训练集中没有蜱内共生、对人不致病的立克次体种（R. bellii 未出现），**没有种被改为只记录**。
- 属级规则在训练集实际匹配到的只有「猫蚤立克次体」1 个种名、1 条候选条目，与 \`results/graded_p2_r3/run/medical_alias_map.json\` 一致。
- 立克次体条目旁已标明「属级为工程约定」（\`rickettsia_genus_rule.label\`、\`never_drop_match_flags.立克次体属.label\`、sources）。
- 两个匹配缺口只记录，r3f 没有扩展匹配。

## 6 R4：主口径关闭补报
- \`rescue.enabled_main = false\`；\`rescue.main_scope_note\` 写明第 2 条主口径关闭补报；\`rescue.appendix_sensitivity\` 写明补报只作附录敏感性分析、只在开发折上跑。scope 同步写明。
- \`graded_p2_v3_3c.py\` 未改，它仍会执行 rescue 段。接入 r3f 的第 2 条保护代码必须读取 \`rescue.enabled_main=false\` 并关闭补报，需要另出新文件。目前第 2 条保护 r2 仍固定读取 med_r3。

## 7 r3e → r3f diff
\`\`\`diff
--- config/medical_rules_med_r3e.json	2026-12-16 03:24:06.943525464 +0800
+++ config/medical_rules_med_r3f.json	2026-12-16 03:28:10.043230227 +0800
@@ -1,5 +1,5 @@
 {
-  "version": "med_r3e_20261216",
+  "version": "med_r3f_20261216",
   "never_drop_types": [
     "mtbc",
     "parasite"
@@ -31,7 +31,11 @@
     "类鼻疽伯克霍尔德菌",
     "鸟分枝杆菌",
     "脓肿分枝杆菌",
-    "堪萨斯分枝杆菌"
+    "堪萨斯分枝杆菌",
+    "胞内分枝杆菌",
+    "嵌合分枝杆菌",
+    "马赛分枝杆菌",
+    "博莱分枝杆菌"
   ],
   "never_drop_semantics": "只是不删，不得升级：名单内条目不因在名单中而被补报、上调为 P1/P2",
   "mtbc_rule": {
@@ -91,7 +95,7 @@
     ]
   },
   "colonizer_semantics": "只用来禁止补报，不能凭名单删除；名单里的菌如果已被 E1 报出，删不删仍按 SMRN/NC 规则走",
-  "genus_match_semantics": "名单项以「属」结尾时，按属名词干匹配数据中该属的种名（如 隐球菌属 匹配 *隐球菌；布鲁氏菌属 同时匹配 布鲁菌/布鲁氏菌）；实际匹配结果见 results/graded_p2_r3/medical_alias_map.json",
+  "genus_match_semantics": "名单项以「属」结尾时，按属名词干匹配数据中该属的种名（如 隐球菌属 匹配 *隐球菌；布鲁氏菌属 同时匹配 布鲁菌/布鲁氏菌）；实际匹配结果见 results/graded_p2_r3/run/medical_alias_map.json（r3 实际输出路径；匹配代码为 code/medical_rules_r3.py 的 match_entry/build_alias_map；名称规范化别名表为 DDx_v2_实验/artifacts/aliases.json，只含结核分枝杆菌复合群）",
   "rescue": {
     "allowed_strata": [
       "bacteria_G+",
@@ -137,7 +141,14 @@
       "note": "属规则设计依据（训练集归因），不是评估结果。同一主条件（排名第1、细菌、非名单、已命名、ratio>=2、SMRN>=5、NC<SMRN）在全部 E1 判阴病例上命中 23 条：金标 P2 2、金标 P1 3、背景 18；炎症否决（not_support）后剩 18 条：金标 P2 2、金标 P1 2、背景 14（其中 11 条在金标阴性病例）。预计 4 类净损失，规则仍按医学定稿执行、不为提升指标再调。",
       "table": "results/graded_p2_r3/prefreeze/p2only_124_attribution.tsv"
     },
-    "min_smrn_raw_note": "主值固定为 5；3 和 10 只作附录敏感性分析，不参与任何选择"
+    "min_smrn_raw_note": "主值固定为 5；3 和 10 只作附录敏感性分析，不参与任何选择",
+    "enabled_main": false,
+    "main_scope_note": "第 2 条主口径关闭补报，只保留删除与保护（医学终审 R4）",
+    "appendix_sensitivity": {
+      "enabled": true,
+      "folds": "只在开发折上跑",
+      "role": "附录敏感性分析，不进入主口径结果"
+    }
   },
   "small_stratum_rule": {
     "min_events": 30,
@@ -157,7 +168,7 @@
   "sources": {
     "never_drop_types": {
       "mtbc": "医学审核提供：共识 2021,44(2):107-120，共识37/36；Lewinsohn DM, et al. Official ATS/IDSA/CDC Clinical Practice Guidelines: Diagnosis of Tuberculosis in Adults and Children. Clin Infect Dis. 2017;64(2):e1-e33（结核分枝杆菌非定植菌，检出需按结核诊断流程处理）",
-      "ntm": "医学审核提供：共识 2021,44(2):107-120，共识33（分枝杆菌）；Daley CL, et al. Treatment of Nontuberculous Mycobacterial Pulmonary Disease: An Official ATS/ERS/ESCMID/IDSA Clinical Practice Guideline. Clin Infect Dis. 2020;71(4):e1-e36（NTM 可为定植/环境来源，须结合临床判断，故不自动删除，交医生判定）；中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；整类never_drop是保守折中，非「NTM检出即致病」",
+      "ntm": "医学审核提供：共识 2021,44(2):107-120，共识33（分枝杆菌）；Daley CL, et al. Treatment of Nontuberculous Mycobacterial Pulmonary Disease: An Official ATS/ERS/ESCMID/IDSA Clinical Practice Guideline. Clin Infect Dis. 2020;71(4):e1-e36（NTM 可为定植/环境来源，须结合临床判断，故不自动删除，交医生判定）；中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；r3f 采用限定口径：never_drop 只保留鸟胞分枝杆菌复合群、脓肿分枝杆菌复合群、堪萨斯分枝杆菌（医学审核定稿与终审 A1）",
       "parasite": "医学审核提供：共识 2021,44(2):107-120，共识35"
     },
     "never_drop_species_cn": "逐条见 never_drop_species_sources；12 项出处来自医学审核定稿 §5",
@@ -189,7 +200,7 @@
     "colonizer_spelling_variants": "数据拼写核对（species 名中为「罗尔斯顿」），非医学改动",
     "inflam_role": "医学审核定稿（漏斗 G5）：近窗炎症对补报无区分力，只作描述性信息"
   },
-  "supersedes": "不取代任何已有文件；med_r3（e7115b14…1c24）仍是已冻结版本；r3b/r3b_final/r3b2/r3c/r3d 保留不改。r3e 提交后不得修改，要改只能另出 r3f。",
+  "supersedes": "不取代任何已有文件；r3e 及其他规则文件保留不改。",
   "changes_vs_med_r3": [
     "新增 drop_rule（固定条件，含 4 条例外条款 E1-E4，来自 r2c 36 条误删逐例拆解）",
     "rescue 增加：候选须为该病例 E1 p_any 排名第 1、须为已命名菌种（非 '-' 或带 '*' 的未定种）、never_drop 名单菌不补报（只不删不升级）",
@@ -237,7 +248,7 @@
     "min_smrn_raw 主值固定 5，敏感性 3/10 仅附录"
   ],
   "attribution_caveat": "规则设计用了训练集折外金标准归因（36 条误删、124 例），因此 r3 训练集折外结果偏乐观，以方案冻结后的测试集一次评估为准。",
-  "status": "冻结候选（待医学终审与监督员核查）",
+  "status": "冻结候选（按医学终审 R1–R4 修订，待医学复核与监督员核查）",
   "after_seeing_numbers": "本草案写于看过 r3b2 冻结前试跑数字（4 类 606/1000、exact 428/1000、P2 F1 0.4772）之后",
   "parasite_caveat": {
     "text": "寄生虫检出须标「待复核」，不因 never_drop 升级为 P1/P2",
@@ -267,7 +278,7 @@
     "肺炎支原体": "同上 中华临床感染病杂志 2022;15(2):90-102 推荐14（常见呼吸道确定致病病原体）；肺炎支原体表2中BALF与痰为＋（可能有意义）；附加条件：只不删，不能因为在名单中升级",
     "贝氏柯克斯体": "同上 推荐14；Zhang X, et al. Clinical usefulness of metagenomic next-generation sequencing for Rickettsia and Coxiella burnetii diagnosis. Eur J Clin Microbiol Infect Dis 2023;42(6):681-689. DOI 10.1007/s10096-023-04586-w",
     "恙虫病东方体": "Liu X, et al. The Early Diagnosis of Scrub Typhus by Metagenomic Next-Generation Sequencing. Front Public Health 2021;9:755228. DOI 10.3389/fpubh.2021.755228（1-460条；1-2条序列仅判疑似，其中1条的病例最终诊断非恙虫病，须结合临床）；附加条件：序列数低（1–2 条）时标「待复核」，只不删，不升级",
-    "立克次体属": "Zhang X, et al. Eur J Clin Microbiol Infect Dis 2023;42(6):681-689（出处仅到具体种：日本、黑龙江、霍尼立克次体）；属级为工程约定，非文献；属级文献：未核到",
+    "立克次体属": "Zhang X, et al. Eur J Clin Microbiol Infect Dis 2023;42(6):681-689（出处仅到具体种：日本、黑龙江、霍尼立克次体）；属级为工程约定，非文献；属级文献：未核到；属级为工程约定（监督员要求标明）",
     "单核细胞增生李斯特菌": "中华医学会神经病学分会感染性疾病与脑脊液细胞学学组. 中枢神经系统感染性疾病的脑脊液宏基因组学第二代测序应用专家共识. 中华神经科杂志 2021;54(12):1234-1240. DOI 10.3760/cma.j.cn113694-20210730-00532（脑脊液检出非定植且环境少见微生物如李斯特菌应考虑致病；特异性序列数可低至8个）",
     "土拉弗朗西斯菌": "中华临床感染病杂志 2022;15(2):90-102 推荐14（少见的呼吸道确定病原体）；国家卫生健康委. 人间传染的病原微生物目录. 国卫科教发〔2023〕24号（第二类，仅作辅助，按生物安全危害分类）",
     "炭疽芽孢杆菌": "中华临床感染病杂志 2022;15(2):90-102 表2（各标本类型均为＋＋）；国卫科教发〔2023〕24号 第二类；Liu Y, et al. Infect Drug Resist 2023;16:3601-3606. DOI 10.2147/IDR.S411717（952条高序列数病例；低序列数需种水平复核，近缘种误判文献未核到）",
@@ -275,7 +286,11 @@
     "格特隐球菌": "Perfect JR, et al. Clin Infect Dis 2010;50(3):291-322. DOI 10.1086/649858（明确涵盖 C. gattii，为治疗指南）；mNGS解读依据：中华临床感染病杂志 2022;15(2):90-102 表2、推荐14（隐球菌属）及中华检验医学杂志 2021;44(2):107-120 共识33；与新生隐球菌/隐球菌属共用出处（定稿 A13）",
     "鸟分枝杆菌": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；只不删、不升级",
     "脓肿分枝杆菌": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；只不删、不升级",
-    "堪萨斯分枝杆菌": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；只不删、不升级"
+    "堪萨斯分枝杆菌": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；只不删、不升级",
+    "胞内分枝杆菌": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；复合群成员，按分类学预先写定；只不删、不升级",
+    "嵌合分枝杆菌": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；复合群成员，按分类学预先写定；只不删、不升级",
+    "马赛分枝杆菌": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；复合群成员，按分类学预先写定；只不删、不升级",
+    "博莱分枝杆菌": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；复合群成员，按分类学预先写定；只不删、不升级"
   },
   "never_drop_species_match_note": "数据中病毒写作「人类腺病毒3型」「猴腺病毒27型」「甲型流感病毒H1N1」「甲型流感病毒H3N2」等，精确名匹配不上。病毒匹配方式与猴腺病毒是否计入：r3e 不新增病毒匹配规则，维持 r3d 名单原样（精确名 + 属级词干规则），该问题只记录。格特隐球菌与新生隐球菌/隐球菌属共用出处（医学审核定稿 A13）。肺孢子菌属未在 r3d 生效名单中。NTM 按 never_drop_ntm_rule 限定种。",
   "never_drop_species_pending_remove": [],
@@ -294,8 +309,8 @@
   },
   "inflam_main_window_note": "近窗主口径 = 检测前 24h；48h 只作敏感性并列；读数在检测前 33–145h 的病例不算近窗，其中 PCT 很高的 3 例（FDMS0000086 PCT 3.21@-61h、FDMS0001830 PCT 9.57@-33h、FDMS0000530 PCT 4.46@-145h）单列为远窗，不计入主口径",
   "based_on": {
-    "file": "config/medical_rules_med_r3d.json",
-    "sha256": "5cb725cc9974d1dea1e2010956b521084d0dba6d408935003f72a278570f99b2"
+    "file": "config/medical_rules_med_r3e.json",
+    "sha256": "d657584aa3acd8dbda2bea3a119b801c260ec4bf3ae0eac6e60e6e0703b18363"
   },
   "source_authority": {
     "file": "/workspace/mngs-takeover/医学审核/med_r3b_出处定稿_20261216.md",
@@ -324,7 +339,8 @@
     "立克次体属": {
       "exact_only": false,
       "genus_match": true,
-      "reason": "属级为工程约定，出处仅到种级（ZHANG23：日本、黑龙江、霍尼立克次体）；属级文献未核到。只不删、不升级"
+      "reason": "属级为工程约定，出处仅到种级（ZHANG23：日本、黑龙江、霍尼立克次体）；属级文献未核到。只不删、不升级",
+      "label": "属级为工程约定"
     }
   },
   "never_drop_species_aliases": {
@@ -352,21 +368,42 @@
     ],
     "species_limited_cn": [
       "鸟分枝杆菌",
+      "胞内分枝杆菌",
+      "嵌合分枝杆菌",
       "脓肿分枝杆菌",
+      "马赛分枝杆菌",
+      "博莱分枝杆菌",
       "堪萨斯分枝杆菌"
     ],
-    "match_note": "按 R22 推荐16 的常见致病 NTM：鸟胞分枝杆菌复合群、脓肿分枝杆菌复合群、堪萨斯分枝杆菌。训练集 E1 候选中只出现「鸟分枝杆菌」「脓肿分枝杆菌」「堪萨斯分枝杆菌」三种写法；复合群其他成员（如胞内分枝杆菌、马赛分枝杆菌、博莱分枝杆菌）在训练集候选中未出现，若后续出现按复合群成员计入。龟分枝杆菌、偶发分枝杆菌等不计入。",
+    "match_note": "按 R22 推荐16 的常见致病 NTM：鸟胞分枝杆菌复合群、脓肿分枝杆菌复合群、堪萨斯分枝杆菌。species_limited_cn 按分类学预先写定复合群成员（鸟胞分枝杆菌复合群：鸟分枝杆菌、胞内分枝杆菌、嵌合分枝杆菌；脓肿分枝杆菌复合群：脓肿分枝杆菌、马赛分枝杆菌、博莱分枝杆菌；堪萨斯分枝杆菌），不依据数据。匹配代码只按名单中的名称匹配，不会自动把复合群其他成员计入；名单以外的名称（含只写到复合群或亚种拉丁名而无对应中文名的情况）不受保护。龟分枝杆菌、偶发分枝杆菌等不计入。",
     "source": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）",
     "not_protected_note": "不受保护不等于必须删：不在限定名单内的 NTM（如奥布、慕尼黑、楚布分枝杆菌）照常走 SMRN/NC 删除规则，并受「唯一/最强 P2 不删」等其他条件约束。",
     "recall_note": "FDMS0000787 脓肿分枝杆菌是金标准 P2，但 E1 未报出，属 E1 漏检（召回问题）。never_drop 只能保护 E1 已报出的条目，因此两种口径下它都是漏检。作为 NTM 漏检单独一例记录，不为它增加规则。",
     "notes_history": {
       "r3d_alternative_whole_class": "备选：NTM 整类保留 never_drop，作为保守折中；sources 须写明「不删」是保守折中，不是医学上「NTM 检出即致病」",
       "r3d_pending": "采用限定种还是整类，待医学审核确认；本草案主口径为限定种",
-      "decision": "医学审核定稿：采用限定口径；「整类保留」备选从生效逻辑中移除，仅在此留历史记录。整类口径的训练集命中数作为敏感性分析列在交付文附录。"
-    }
+      "decision": "医学审核定稿：采用限定口径；「整类保留」备选从生效逻辑中移除，仅在此留历史记录。整类口径的训练集命中数作为敏感性分析列在交付文附录。",
+      "r3e_sources_whole_class_phrase": "整类never_drop是保守折中，非「NTM检出即致病」（r3e sources.never_drop_types.ntm 原文，r3f 移入历史记录）"
+    },
+    "species_limited_by_group": {
+      "鸟胞分枝杆菌复合群": [
+        "鸟分枝杆菌",
+        "胞内分枝杆菌",
+        "嵌合分枝杆菌"
+      ],
+      "脓肿分枝杆菌复合群": [
+        "脓肿分枝杆菌",
+        "马赛分枝杆菌",
+        "博莱分枝杆菌"
+      ],
+      "堪萨斯分枝杆菌": [
+        "堪萨斯分枝杆菌"
+      ]
+    },
+    "mabc_subspecies_check": "脓肿分枝杆菌复合群包括 M. abscessus subsp. abscessus、subsp. massiliense、subsp. bolletii，中文名按医学终审写为脓肿分枝杆菌、马赛分枝杆菌、博莱分枝杆菌，已全部列入。species_names.tsv 中没有单独的 M. massiliense / M. bolletii 条目；若数据以其他中文写法出现，不会被匹配，需另行补充名单（出新版本）。"
   },
   "never_drop_types_ntm_removed_note": "never_drop_types 不含整类 ntm；NTM 只按 never_drop_ntm_rule 的限定种保护",
-  "rescue_inflam_code_status": "code/graded_p2_v3_3c.py 已删去删除规则的炎症条件（原 55–56 行）与补报的炎症否决（原 90 行）；原 graded_p2_v3_3.py 不动。未运行评估。",
+  "rescue_inflam_code_status": "code/graded_p2_v3_3c.py 已删去删除规则的炎症条件（原 55–56 行）与补报的炎症否决（原 90 行）；原 graded_p2_v3_3.py 不动。未运行评估。；注意：code/graded_p2_v3_3c.py 仍会执行 rescue 段，r3f 未改该代码；接入 r3f 的第 2 条保护代码必须读取 rescue.enabled_main=false 并关闭补报，须另出新文件。",
   "rule_layer_evidence_type": {
     "mtbc 检出≥1 条序列不删": "文献：R22 推荐15",
     "mtbc NC>0 标待复核": "项目约定",
@@ -403,7 +440,7 @@
     "sources 规则层逐项补出处或标项目约定；pending_rule_layer 全部更新",
     "新增 unverified_section_D"
   ],
-  "scope": "r3e 只给第 2 条「不许比 E1 更差」保护用；第 6/7/8 条已按负结果结项，不重开。",
+  "scope": "r3f 只给第 2 条「不许比 E1 更差」保护用；第 6/7/8 条已按负结果结项，不重开。第 2 条主口径关闭补报，只保留删除与保护；补报只作附录里的敏感性分析，只在开发折上跑。",
   "inflam_descriptive": {
     "role": "仅描述，不参与判定",
     "decision_effect": "炎症整体只作描述；本项改动不影响任何删除或补报判定，只影响描述口径",
@@ -450,5 +487,77 @@
     "IL-6/CRP/PCT 描述改为本院↑标记，新增 inflam_descriptive（仅描述）；数值切点移入历史记录；IL-6 不设数值切点",
     "missing_inflam 改为炎症任何状态都不参与判定",
     "清理 never_drop_species_match_note 中的待定表述"
+  ],
+  "medical_review": {
+    "file": "/workspace/mngs-takeover/医学审核/医学审核_med_r3e终审_20261216.md",
+    "sha256": "9ca8cc2e263b8fc973d5308e7ceb06c0ec16177c7b66934e4a9dc68b465fd99d"
+  },
+  "alias_and_match_paths": {
+    "match_code": "code/medical_rules_r3.py（match_entry、build_alias_map；属级规则：名单项以「属」结尾时按去掉「属」的词干做后缀匹配）",
+    "alias_map_output": "results/graded_p2_r3/run/medical_alias_map.json",
+    "alias_map_output_sha256": "1d7271fe1455949abdbe5f1b55e95b0002bf76ca71e3bf9ea09cd7f90f3d4461",
+    "canonical_alias_table": "DDx_v2_实验/artifacts/aliases.json",
+    "canonical_alias_table_sha256": "01bc49f4577facc91b48458a28d03e0fcce4f45b146cf90ed6ebd12f5ea2bffc",
+    "correction": "r3d/r3e 中写的 results/graded_p2_r3/medical_alias_map.json 不存在，实际路径为 results/graded_p2_r3/run/medical_alias_map.json"
+  },
+  "rickettsia_genus_rule": {
+    "label": "属级为工程约定",
+    "match_rule": "never_drop_species_cn 中「立克次体属」按词干「立克次体」后缀匹配",
+    "train_species_table": [
+      {
+        "latin": "Rickettsia_argasii",
+        "chinese_in_data": "立克次体*",
+        "candidate_rows": 1,
+        "candidate_cases": [
+          "FDMS0000438"
+        ],
+        "genus_rule_立克次体属_matches": false,
+        "e1_score_entries_with_this_chinese_name": 1,
+        "e1_reported_entries_with_this_chinese_name": 0,
+        "cn": "立克次体*",
+        "judgement": "对人致病性未确立：仅从澳洲蝙蝠软蜱（Argas dewae）分离，未找到人类感染报道；也没有证据表明它是对人不致病的蜱内共生体",
+        "basis": "Izzard L, et al. Isolation of a divergent strain of Rickettsia japonica from Dew's Australian bat argasid ticks (Argas (Carios) dewae) in Victoria, Australia. Ticks Tick Borne Dis 2018;9(6):1484-1488. DOI 10.1016/j.ttbdis.2018.07.007（ATCC VR-1665 分离自蝙蝠软蜱）",
+        "action": "数据中文名「立克次体*」不以「立克次体」结尾，属级规则匹配不到；不满足「蜱内共生、对人不致病」的改只记录条件，不改判定，列为待医学审核确认"
+      },
+      {
+        "latin": "Rickettsia_felis",
+        "chinese_in_data": "猫蚤立克次体",
+        "candidate_rows": 1,
+        "candidate_cases": [
+          "FDMS0001215"
+        ],
+        "genus_rule_立克次体属_matches": true,
+        "e1_score_entries_with_this_chinese_name": 1,
+        "e1_reported_entries_with_this_chinese_name": 0,
+        "cn": "猫蚤立克次体",
+        "judgement": "对人致病（蚤传斑点热病原）",
+        "basis": "Parola P. Rickettsia felis: from a rare disease in the USA to a common cause of fever in sub-Saharan Africa. Clin Microbiol Infect 2011;17(7):996-1000（综述：人蚤传斑点热病原）；医学审核出处定稿：ZHANG23 检出的立克次体为日本、黑龙江、霍尼立克次体，立克次体属级为工程约定",
+        "action": "保留 never_drop（只不删、不升级）；属级为工程约定"
+      },
+      {
+        "latin": "Rickettsia_raoultii",
+        "chinese_in_data": "-",
+        "candidate_rows": 1,
+        "candidate_cases": [
+          "FDMS0000075"
+        ],
+        "genus_rule_立克次体属_matches": false,
+        "e1_score_entries_with_this_chinese_name": null,
+        "e1_reported_entries_with_this_chinese_name": null,
+        "cn": "-（数据中无中文名）",
+        "judgement": "对人致病（蜱传淋巴结病/SENLAT、DEBONY 病原之一）",
+        "basis": "Mediannikov O, et al. Rickettsia raoultii sp. nov. Int J Syst Evol Microbiol 2008；CDC EID 2014;20(5)「Human Infections with Rickettsia raoultii, China」",
+        "action": "数据中文名为「-」，属级中文词干匹配不到它；不改判定，记录此匹配缺口"
+      }
+    ],
+    "record_only_species": [],
+    "record_only_note": "训练集中没有蜱内共生、对人不致病的立克次体种（如 R. bellii 未出现），因此没有种被改为只记录。R. argasii（立克次体*）对人致病性未确立，但也没有证据表明对人不致病，且当前属级规则匹配不到它，列为待医学审核确认。",
+    "matching_gaps": "训练集 3 个立克次体条目中，属级规则只匹配到「猫蚤立克次体」；「立克次体*」（R. argasii）和「-」（R. raoultii）匹配不到。r3f 不扩展匹配，只记录。"
+  },
+  "changes_vs_med_r3e": [
+    "R1：sources.never_drop_types.ntm 删除「整类never_drop是保守折中」并改为限定口径表述；原句移入 notes_history",
+    "R2：species_limited_cn 补入胞内分枝杆菌、嵌合分枝杆菌、马赛分枝杆菌、博莱分枝杆菌，并同步加入 never_drop_species_cn；match_note 改为准确描述",
+    "R3：更正别名映射路径；新增 alias_and_match_paths 与 rickettsia_genus_rule（训练集种名表、属级为工程约定）",
+    "R4：rescue.enabled_main=false，补报只作开发折附录敏感性分析；scope 更新"
   ]
 }
\`\`\`

