# 第 9 条 r2：知识表 r3（马拉色菌逐种裁定、出处核实）+ 新生儿高危因素词表 + NATURAL_HABITAT 判据

时间：2026-12-16 03:56（Asia/Shanghai）
**API 调用：0。未读测试集；没有打开、列出或搜索 DDx_v2_实验/results/ 与 raw_llm/。** 新文件；r1 交付、r1/r2 知识表和已有产物均未改动。
状态：**待医学审核过目**（第 5、6 节单独列出医学依据、每词出处和判据原文，便于转交）。医学审核意见回来后，连同其 sha 再交监督员。第 9 条未结项。

依据的医学审核报告：
- 医学审核_优化9_10_11开工计划_20261216.md，sha256 b763bb3a7a8b9b42125db28e2fb8d4a9f8dff72a3fbcdaad7cd65cb991dc5414
- 医学审核_马拉色菌逐种分级_20261216.md，sha256 8b1552ec0abad690cfe381f866ab3db44c2e5418ca673b88e6a1168739adfd43

## 1. 监督员对 r1 提出的 5 处，逐条处理
| # | 要求 | 处理 |
|---|---|---|
| 1 | 逐种裁定挂进知识表 | r2/r3 json 写入 malassezia_review（文件与 sha 8b1552ec…）；球形、限制性的出处改为 Findley 2013 + RAHIMLOU25 |
| 2 | 厚皮马拉色菌进 B | 已列入 B；species_names.tsv 中「厚皮」0 条、pachydermatis 0 条，漏斗三组 0 条，不影响数字；Chang 1998 卷期页已核（见 2.3） |
| 3 | FDMS0000481 补数字 | SMRN 4 对 NC 23，出处行号见 2.2 |
| 4 | 出处待核的 B 级 | 肠球菌属、念珠菌属已检索核实；糠枇马拉色菌已核实。r3 中 B 级出处待核为 0 项。漏选组 B 级 24 条中念珠菌 7 条单列（见 3） |
| 5 | 新生儿词表与 NATURAL_HABITAT | 词表已冻结并抽取（第 5 节）；NATURAL_HABITAT 逐物种数据不在 box 上（第 6 节） |

## 2. 知识表
| 版本 | 文件 | sha256 |
|---|---|---|
| r1（监督员阶段性通过） | config/pathogen_knowledge_item9_r1.json | ecb673ce2baee15a25d1ba368f3e949e17f1c9edcd18c0fcd5f597378b05fde2 |
| r2（马拉色菌逐种裁定） | config/pathogen_knowledge_item9_r2.json | 71de485f7de1a53708d3cae75eb4111b6396233d5ed51a6afdfb54b93d11d82e |
| r3（肠球菌、念珠菌出处核实） | config/pathogen_knowledge_item9_r3.json | d590d111dbe54af4eeacce3828433df8f447c4b867b90a60b49501713375bad9 |

### 2.1 马拉色菌逐种（按医学审核裁定）
| 菌种 | 级别 | 出处 | 漏选 141 | 已报对 257 | 背景 8180 |
|---|---|---|---|---|---|
| 球形马拉色菌 | C 背景 | Findley K, et al. Nature 2013;498(7454):367-370（PubMed 23698366 核对卷期页一致）；RAHIMLOU25（mBio 2025;16(6):e0114225，r3f 已引用） | 2 | 4 | 24 |
| 限制性马拉色菌 | C 背景 | 同上 | 13 | 15 | 87 |
| 糠枇马拉色菌 | B 条件致病 | Surmont I, et al. Eur J Pediatr 1989;148:435-438（出版方页面核对卷、页；期号页面未显示，不写） | 1 | 4 | 10 |
| 厚皮马拉色菌 | B 条件致病 | Chang HJ, et al. N Engl J Med 1998;338(11):706-711（PubMed 9494146 核对卷期页一致） | 0 | 0 | 0（数据中 0 条） |
| 合轴马拉色菌、马拉色菌属（未定种） | C 背景 | 沿用 r3f skin_fungi 名单 | 0 | 0 | 0 |
| 日本马拉色菌、斯洛菲马拉色菌 | C 背景 | 经 r3f「马拉色菌属」属级名单匹配进入 C；审核未逐种裁定，**不归 B**【交医学审核确认】 | 0 | 1 | 5 + 1 |

必须写明的三点：
1. **C 级不等于删除。** FDMS0000459 球形马拉色菌、FDMS0000481 限制性马拉色菌的金标仍是 P2，主口径仍是 A 层全部恢复；这两条写进「金标口径问题」的局限。
2. 「本审核未核到」指没有找到新生儿血流感染的病例文献，不代表文献证明它从不致病；以后若核到可靠病例，再改为 B。
3. **B 级只限表里列明的种，不许泛化到属级。**

### 2.2 两个病例的数字出处与训练集核对
| 病例 | 条目 | SMRN | NC（阴性对照） | 数字出处 | 训练集核对 |
|---|---|---|---|---|---|
| FDMS0000459 | 球形马拉色菌，金标 P2，E1 已报 P2 | 3 | 122 | results/e1_floor_guard_r3c_allrestore/review_allowed_gold_P2_r2rule_v2_放行条件.tsv 第 15 行（med_r3）、第 33 行（med_r3f），文件 sha256 f753d4d7…ebfe；交叉核对 results/plan_9_10_11/e1_gold_items_all_train.tsv 第 383 行 smrn=3.0 nc=122.0 | split_train.tsv 第 256 行 = FDMS0000459，在训练集内 |
| FDMS0000481 | 限制性马拉色菌，金标 P2，E1 已报 P2 | 4 | 23 | 同一 TSV 第 17 行（med_r3）、第 35 行（med_r3f）；交叉核对 results/plan_9_10_11/e1_gold_items_all_train.tsv 第 402 行 smrn=4.0 nc=23.0 | split_train.tsv 第 271 行 = FDMS0000481，在训练集内 |

### 2.3 出处核实记录
- Chang HJ 1998：PubMed 9494146，N Engl J Med 1998 Mar 12;338(11):706-11，与审核所给卷期页一致 → 已核实。
- Findley 2013：PubMed 23698366，Nature 2013;498(7454):367-70 → 已核实。
- 糠枇马拉色菌：Surmont I 等，Eur J Pediatr 1989;148:435-438，摘要「six preterm infants receiving a parenteral fat emulsion through a deep central venous catheter」 → 已核实。
- 肠球菌属：Kariniotaki C 等，Antibiotics (Basel) 2024;14(1):6，「Other Gram-positive bacteria associated with LOS are Staphylococcus aureus, Enterococcus spp., and G.B. Strep.」 → 已核实。
- 念珠菌属：同上，「Candida spp. are the third most common cause of LOS in VLBW infants, with Candida parapsilosis emerging as a major pathogen in neonates with central venous catheters」；Dermitzaki N 等，Pathogens 2024;13(8):660 → 已核实。

## 3. 三组四级标注（results/item9_knowledge_r3/funnel_groups_kb_levels.tsv，与 r2、r1 相同）
| 组 | 条数 | A | B | C | D | A+B |
|---|---|---|---|---|---|---|
| 漏选金标 P2 | 141 | 5（3.5%） | 24（17.0%） | 100（70.9%） | 12（8.5%） | 29（20.6%） |
| 已报对 P2 | 257 | 10（3.9%） | 79（30.7%） | 145（56.4%） | 23（8.9%） | 89（34.6%） |
| 背景 | 8180 | 114（1.4%） | 433（5.3%） | 1074（13.1%） | 6559（80.2%） | 547（6.7%） |

- 漏选组 A 级 5 条全是结核分枝杆菌复合群，3.5%，照实写为预期中的负结果。
- 漏选组 B 级 24 条中，**念珠菌 7 条（近平滑念珠菌 6、白色念珠菌 1）**，原属出处待核，现已核实；其余为凝固酶阴性葡萄球菌 14（表皮 7、头 4、人 3）、肺炎克雷伯菌 2、糠枇马拉色菌 1。已报对组念珠菌 22 条（均为近平滑念珠菌）。

## 4. 文档更正
标本类型更正见 补充_标本类型更正_新生儿血标本_r1.md；第 10 条附录医学审核原话见 交付_优化10_附录_回放病毒观察_医学审核意见_r1.md。

## 5. 新生儿高危因素词表（供医学审核过目）
- 冻结文件：config/neonatal_risk_keywords_item9_r1.json，sha256 97a0010de147d83cef9dca12b0ca5e2096ecef770f2e80ea51c55d6357ad8627，写入时间 2026-12-16 03:51:37（Asia/Shanghai），写词表时未看病例；抽取在冻结之后。
- 主出处：中华医学会儿科学分会新生儿学组，中国医师协会新生儿科医师分会感染专业委员会. 新生儿败血症诊断及治疗专家共识（2019年版）. 中华儿科杂志 2019;57(4):252-257. DOI 10.3760/cma.j.issn.0578-1310.2019.04.005（已读全文网页版）。

| 类别 | 关键词 | 出处原文 |
|---|---|---|
| 脐静脉/脐动脉置管 | 脐静脉置管、脐动脉置管、脐血管置管、脐静脉导管、脐动脉导管、UVC、UAC | 二（二）LOS 2．有创诊疗措施：「机械通气、中心静脉置管、脐动脉或静脉置管以及肠外营养等都是LOS明确的危险因素」 |
| PICC 或中心静脉置管 | PICC、中心静脉置管、中心静脉导管、经外周静脉置入中心静脉、CVC、深静脉置管、深静脉导管 | 同上（中心静脉置管）；三、病原菌：「尤其长期动脉或静脉置管者」。PICC 一词原文未出现，按中心静脉导管的一种列入【交医学审核】 |
| 早产、低出生体重 | 早产、低出生体重、极低出生体重、超低出生体重、低体重儿 | 二（一）EOS 1：「早产和（或）低出生体重儿是EOS最重要的危险因素」；二（二）LOS 1：「早产和（或）低出生体重儿是LOS首要的危险因素」 |
| 机械通气 | 机械通气、呼吸机、气管插管、有创通气、辅助通气、CPAP、NCPAP | 二（二）LOS 2；三、病原菌：「气管插管机械通气患儿以革兰阴性菌……多见」 |
| 肠外营养 | 肠外营养、静脉营养、静脉高营养、脂肪乳、TPN | 二（二）LOS 2；医学审核：糠秕马拉色菌可在接受静脉脂肪乳的新生儿中引起导管相关真菌血症 |
| 晚发型日龄（>3 日龄） | 不用关键词 | 一、定义：「EOS一般发病时间≤3日龄，LOS一般>3日龄」 |

**自报错误（晚发型日龄）：** 冻结词表里写了「用 cases.parquet 的 TestHours 判断晚发型日龄」，这是错的。mac_inputs2/README 第 9 行写明「TestHours: 宏基因检测和入院时间的时间差（以小时为单位）」，不是日龄。数据里没有日龄字段，训练集文本中「日龄」出现 0 次。冻结文件不改，在此更正。r1 抽取把 TestHours>72 当作晚发型（训练集 99 例），该部分作废；r2 抽取把晚发型日龄记为「无法判定」，主指标只用关键词。

否定处理：关键词前 3 个字符内出现「无、未、否认、不伴、排除」记为否定，不计命中。
对象：漏斗三组中属于 r3f skin_CoNS、skin_other、skin_fungi、oral_commensal 的条目（皮肤菌和口腔菌）。
**判据原文（抽取前写定）：** 「皮肤菌和口腔菌条目中，所在病例高危因素阳性比例：漏选组 A 与已报对组 B 都比背景组 C 高至少 10 个百分点，且 A vs C、B vs C 的 Fisher 精确检验（双侧）p < 0.05，才算有区分力」。无区分力按负结果结项，不调大模型；有区分力再申请接成按折规则（评折 k 只用折 1−k 拟合，与 r15 同口径）。只作标注和描述。

### 5.1 抽取结果（r2 口径，results/item9_neonatal_risk_r2/）
覆盖率（训练集 1000 例）：两段文本都为空 1 例；任一关键词命中 299 例（29.9%），其中早产/低出生体重 297 例、机械通气 4 例、脐置管 0 例、中心静脉置管/PICC 0 例、肠外营养 0 例。文本中「导管」多出现在「动脉导管未闭」，「脐」多出现在脐炎、脐疝，「营养」多出现在营养不良，都不是置管或肠外营养。

| 组 | 皮肤菌/口腔菌条目 | 高危因素阳性 | 比例 | 早产/低体重 | 机械通气 |
|---|---|---|---|---|---|
| 漏选 | 115（104 例） | 37 | 32.2% | 35 | 2 |
| 已报对 | 200（151 例） | 69 | 34.5% | 69 | 0 |
| 背景 | 669（245 例） | 237 | 35.4% | 231 | 6 |

- 漏选 vs 背景：−3.3 个百分点，Fisher p=0.527；已报对 vs 背景：−0.9 个百分点，p=0.866。
- **判据结论：没有区分力，按负结果。** 阳性几乎全部来自早产/低出生体重；置管、肠外营养在文本中没有记录，无法评估。
- r1 抽取（含错误的晚发型日龄）：漏选 37.4%、已报对 41.0%、背景 41.7%，同样没有区分力；仅作废部分的记录保留在 results/item9_neonatal_risk_r1/。
- 人工抽查：固定 seed 20261216 从训练集抽 20 例，逐例读主诉与入院诊断，抽取结果 20/20 一致（results/item9_neonatal_risk_r2/manual_check_20_review.tsv）。抽查是我自己做的，不是独立审核。

## 6. NATURAL_HABITAT（供医学审核过目）
- 判据冻结文件：config/natural_habitat_criterion_item9_r1.json，sha256 a34f66985f6ca82427de2174c73b8908fa60b85da20e7f21ec1ab50c910d19bf，写入时间 2026-12-16 03:53:42（Asia/Shanghai）。
- 医学依据：KG_Introduction.md 第 181 行，栖息地是天然生态位而非样本来源，肠道菌或土壤菌出现在血液中可帮助推断感染来源（肠道屏障破坏、环境污染）；第 146 行标明其为 rule_based、低、启发式规则。
- **判据原文：** 「漏斗三组中，host_associated 比例若漏选组 A 与已报对组 B 都比背景组 C 高至少 10 个百分点，且 A vs C、B vs C 的 Fisher 精确检验（双侧）p < 0.05，才算有区分力」。host_associated = gut、skin、oral、respiratory、vaginal、urogenital、blood；environment_associated = soil、water、plant、hospital_environment、animal。
- **数据可得性：** 交接清单 文件清单_sha256.txt 第 18399–18404 行显示 kg_output 下只有 KG_Introduction.md、kg_detailed_stats.json、kg_stats.txt（及 ._ 附属文件）。逐物种的 NATURAL_HABITAT 边在 mngs_kg.graphml / mngs_kg.pkl 中（KG_Introduction.md 第 389 行），这两个文件不在交接清单里，box 上也找不到。现有文件只有各生态位的物种数汇总（如 kg_detailed_stats.json 的 habitat_distribution），没有逐物种标签。
- **结论：** NATURAL_HABITAT 的逐物种验证目前**无法运行**，不是负结果。需要补齐 mngs_kg.graphml 或等价的逐物种生态位表后，按上面冻结的判据运行。没有用属级规则自行重建生态位，避免引入未经审核的标签。

## 7. 命令
cd /workspace/mngs-takeover/new-chat/outputs/coco接管_20261210/DDx_v3_优化
PY=/workspace/mngs-takeover/venv-mngs/bin/python
$PY -B code/knowledge_levels_item9_r2.py --kb config/pathogen_knowledge_item9_r3.json --outdir results/item9_knowledge_r3_repro
$PY -B code/neonatal_risk_extract_item9_r2.py --outdir results/item9_neonatal_risk_r2_repro2
