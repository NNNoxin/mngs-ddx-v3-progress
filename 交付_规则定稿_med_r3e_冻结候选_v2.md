# 交付：规则定稿 med_r3e（冻结候选）v2

说明：`交付_规则定稿_med_r3e_冻结候选.md` 的 sha 表中 diff 文件一行因占位符替换顺序错误多出「DIFF」字样，该文件未提交、原样保留；以本 v2 为准。

时间：2026-12-16 03:2x（Asia/Shanghai）　API 调用：0　测试集：未读　未运行任何折外评估
**用途：r3e 只给第 2 条「不许比 E1 更差」保护用；第 6/7/8 条已按负结果结项，不重开。**
只新建文件。r3d 及其他已有规则文件、\`code/graded_p2_v3_3.py\` 均未改动。

## 1 文件、sha256、commit
| 文件 | sha256 |
|---|---|
| config/medical_rules_med_r3e.json | d657584aa3acd8dbda2bea3a119b801c260ec4bf3ae0eac6e60e6e0703b18363 |
| code/build_med_r3e.py | 9217a98b75facfb407753a7e215e76ad7eebc93d93c57a73b978d7e615d89af3 |
| code/graded_p2_v3_3c.py | d81f1177b8202d4c1e7aefd236ff2d0ad00fd2f2a1c67e0dd5151b37a2ac099d |
| results/med_r3e_code_diff/graded_p2_v3_3_to_3c.diff | 7999e7d32144f0459145b07f8120c12c416fe12b2a177ad36c3edb44629592bd |
| results/med_r3e_build/medical_rules_med_r3e.json | d657584aa3acd8dbda2bea3a119b801c260ec4bf3ae0eac6e60e6e0703b18363 |
| results/med_r3e_build/r3e_checks.json | 1f364e78a05bf1caa0a0935298002578d3067ebeda8e2caa862149f9f8001b05 |
| results/med_r3e_build/medical_rules_r3d_to_r3e.diff | b9fcb4f208effac4317587fa27501b7f2e8cf3561affee7ae309f0b9a3ab5d01 |
| results/med_r3e_build_repro/medical_rules_med_r3e.json | d657584aa3acd8dbda2bea3a119b801c260ec4bf3ae0eac6e60e6e0703b18363 |
| results/med_r3e_build_repro/r3e_checks.json | 1f364e78a05bf1caa0a0935298002578d3067ebeda8e2caa862149f9f8001b05 |
| config/medical_rules_med_r3d.json（基础，未改） | 5cb725cc9974d1dea1e2010956b521084d0dba6d408935003f72a278570f99b2 |
| code/graded_p2_v3_3.py（原文件，未改） | 89841976aaf1d30f20656db27e6c5ad76d6319ed30b320f1d27b482aebe9c495 |

- version = \`med_r3e_20261216\`；status = 「冻结候选（待医学终审与监督员核查）」。提交后不再修改本文件，要改只能另出 r3f。
- git commit（进度站仓库 site/repo）：见 site/repo 的 git log（提交说明「med_r3e 冻结候选」）；交付文无法写入自身提交的哈希，故在此指向 git log，并在回报中给出。该提交只包含 config/medical_rules_med_r3e.json、code/build_med_r3e.py、code/graded_p2_v3_3c.py 和本交付文。

## 2 复跑命令（监督员可直接运行）
在 \`/workspace/mngs-takeover/new-chat/outputs/coco接管_20261210/DDx_v3_优化\` 下：
\`\`\`
/workspace/mngs-takeover/venv-mngs/bin/python -B code/build_med_r3e.py --outdir results/med_r3e_build_repro_supervisor
cmp config/medical_rules_med_r3e.json results/med_r3e_build_repro_supervisor/medical_rules_med_r3e.json && echo identical
\`\`\`
- \`--outdir\` 指向的目录如果已存在，脚本报错退出（已验证：对 results/med_r3e_build 再跑一次，退出码 1，提示「拒绝覆盖已有目录」）。
- 我已复跑到 \`results/med_r3e_build_repro/\`：\`medical_rules_med_r3e.json\` 和 \`r3e_checks.json\` 与首次生成逐字节一致，且与 \`config/medical_rules_med_r3e.json\` 逐字节一致。
- 生成脚本同时执行断言，任一不满足就退出：无「待补文献」；判定字段中无炎症引用；drop_rule 无 E2；\`require_inflam_support=false\`；IL-6 无数值切点；\`graded_p2_v3_3c.py\` 与 \`e1_floor_guard_v3_r2.py\` 的判定语句不读炎症。

## 3 三项变更与理由
### 3.1 NTM 用限定口径
- never_drop 只保留鸟胞分枝杆菌复合群、脓肿分枝杆菌复合群、堪萨斯分枝杆菌。训练集中的写法是「鸟分枝杆菌」「脓肿分枝杆菌」「堪萨斯分枝杆菌」，已加入 \`never_drop_species_cn\`，这样按名单判定的代码也能保护它们。
- 「整类保留」备选已从生效逻辑中移除，只在 \`never_drop_ntm_rule.notes_history\` 留历史记录。
- notes 写明：不受保护不等于必须删，奥布、慕尼黑、楚布分枝杆菌照常走 SMRN/NC 删除规则。
- FDMS0000787 脓肿分枝杆菌：金标准 P2，但 E1 没有报出（e1_label=none），属于 E1 漏检，是召回问题。never_drop 只保护 E1 已报出的条目，所以两种口径下它都是漏检。已作为 NTM 漏检单独一例写明，没有为它加规则。

### 3.2 整条删除 drop_rule E2
- \`drop_rule.drop_only_if_all\` 中的「E2：近窗炎症状态已知且为 not_support」已删除，剩下 never_drop、E4、E1（唯一/最强 P2 不删）、E3（SMRN<NC）。
- 补报侧：\`rescue.require_inflam_support=false\`，\`inflam_secondary\` 只作描述；\`missing_inflam\` 改为任何炎症状态都不参与删除或补报判定。
- 理由：
  1. PCTCN12：约一半细菌性肺炎患者 PCT<0.5 ng/mL，「炎症不支持」不能作为删除细菌条目的证据。
  2. 本数据中炎症没有区分力：已报对的金标准 P2 炎症支持率 7/32=22%，背景 200/546=37%。
  3. 两次试跑因炎症条件删掉的条目中，金标准 P2 分别占 3/10（r3b2 试跑，\`results/graded_p2_r3/run/item_grades.json\`：删除 10 条，其中金标 P2 3 条）和 5/11（r2c 中由带「炎症不高」条款的规则触发的删除 11 条，其中金标 P2 5 条，\`results/graded_p2_r3/prefreeze/r2c_drop_97_all.tsv\`）。

### 3.3 IL-6 不设数值切点
- 新增 \`inflam_descriptive.il6\`：值为「本院↑标记；观测到标↑的最小值 10.14 pg/mL」，role 为「仅描述，不参与判定」，\`numeric_cutoff=null\`。sources 写「本院参考区间标记，平台和单位未知；观测到标↑的最小值为 10.14 pg/mL」。
- CRP、PCT：训练集 labs 的 status 列都有院内「↑」标记。CRP 标↑的最小值 8.03、标「正常」的最大值 8.0；PCT 标↑的最小值 0.11、标「正常」的最大值 0.1。两者同样按院内↑标记描述。PCT 0.25/0.5 保留为文献切点，并列描述。
- r3d 的数值切点（CRP 10、PCT 0.5/0.25、IL-6 7）移入 \`inflam_thresholds_r3d_original\`，只作历史记录。
- 炎症整体只作描述。r3e 写明：这项改动不影响判定，只影响描述口径。

## 4 第 4 步核对结果
- 「待补文献」：r3e 中出现 0 次；「待补」出现 0 次。§D 的「未核到」保留。
- 炎症用于删除或补报的规则：判定字段视图（never_drop、drop_rule 条件、rescue 条件、定植名单）中炎症引用为 0。drop_rule 已无 E2；rescue 的 \`require_inflam_support=false\`，\`inflam_secondary\` 只作描述。
- 代码断言：\`graded_p2_v3_3c.py\` 的 \`grade_case\` 中，判定赋值（cond_strong、cond_ratio、would_drop_rule、drop、checks）和 if 条件均不引用 ist/infl；\`e1_floor_guard_v3_r2.py\` 的 \`layer_a\` 判定（ok、a0、a1、a2）不引用炎症，也没有 a3。
- 仍待处理的表述：\`never_drop_ntm_rule.notes_history.r3d_pending\` 保留了 r3d 原文「待医学审核确认」，这是历史记录；status 中的「待医学终审与监督员核查」是本次指定的状态文字。

## 5 「未核到」逐条列表
监督员提到 16 处。我在 r3e 中实际检索到 **13 处**「未核到」，逐条列出如下。r3d 中是 14 处，r3e 去掉了 IL-6 sources 里的 1 处（改为「平台和单位未知」的写法）。

| # | r3e 位置 | 内容 | 是否参与判定 | 处理 |
|---|---|---|---|---|
| 1 | never_drop_species_sources.立克次体属 | 属级文献未核到 | 参与（never_drop，只不删） | 种级有出处 ZHANG23；属级为工程约定。保护方向是「不删」，不会新增删除或补报 |
| 2 | never_drop_match_flags.立克次体属.reason | 同上 | 同上 | 同上 |
| 3 | unverified_section_D[0] | 同上 | 否（清单） | 保留 |
| 4 | never_drop_species_sources.炭疽芽孢杆菌 | 与蜡样芽胞杆菌群近缘种误判文献未核到 | 否 | 炭疽本身有 R22 表2 等出处；未核到的只是附加的复核提醒，只记录 |
| 5 | never_drop_species_conditions.炭疽芽孢杆菌 | 同上 | 否 | 只记录 |
| 6 | unverified_section_D[1] | 同上 | 否（清单） | 保留 |
| 7 | sources.colonizer_or_reagent_cn.skin_fungi | 临床 mNGS 中马拉色菌作为背景菌的专门文献未核到 | 只用于禁止补报 | 有间接出处 RAHIMLOU25，名单属项目约定；定植名单不用于删除 |
| 8 | unverified_section_D[2] | 同上 | 否（清单） | 保留 |
| 9 | sources.colonizer_or_reagent_cn.skin_other | 奥斯陆莫拉菌作为真感染病原的文献未核到 | 只用于禁止补报 | 作为背景污染物有 DU22 出处 |
| 10 | unverified_section_D[3] | 同上 | 否（清单） | 保留 |
| 11 | unverified_section_D[4] | IL-6 检测平台与 Elecsys 是否一致：未核到（该条含 2 处「未核到」） | 否 | IL-6 已改为院内↑标记，仅描述 |
| 12 | unverified_section_D[4] | 同上（第 2 处） | 否 | 同上 |
| 13 | unverified_section_D[5] | WILSON19 补充附录具体阈值未核到 | 否 | ratio 2 / smrn 5 标为项目约定，不引用该附录数值 |

结论：未核到的内容都没有作为删除或补报的依据。第 1–2 条的立克次体属参与 never_drop，但方向是保护（不删），且有种级出处。如果医学审核认为属级工程约定不能参与判定，需要另出 r3f 处理。

## 6 graded_p2_v3_3c.py
- 新文件 \`code/graded_p2_v3_3c.py\`，原 \`code/graded_p2_v3_3.py\` 不动。
- 删去原第 55–56 行的炎症删除条件（\`cond_infl\`）及第 59 行的 E2 记录；删去原第 90 行的炎症否决补报。另外，补报成功时 grade 不再追加「（炎症未知）」。炎症字段仍写入分级记录，作为描述。
- 没有运行评估（r3 折外评估已取消）。
- diff：\`results/med_r3e_code_diff/graded_p2_v3_3_to_3c.diff\`
\`\`\`diff
--- code/graded_p2_v3_3.py	2026-12-16 03:03:25.464592094 +0800
+++ code/graded_p2_v3_3c.py	2026-12-16 03:23:31.175566134 +0800
@@ -1,4 +1,9 @@
-"""第 6、7、8 条 r3（医学门控 + 零调参）。新文件，不覆盖 graded_p2_v3_2c.py。
+"""graded_p2_v3_3c：基于 graded_p2_v3_3.py 的新文件（原文件不动），配合 med_r3e。
+r3c 改动：删去删除规则中的炎症条件（原第 55–56 行 cond_infl，及第 59 行 E2 记录）和补报中的炎症否决（原第 90 行）。
+医学审核定稿：炎症既不当删除条件，也不当补报条件，只作描述；炎症字段仍写入分级记录，但不参与判定。
+用途：只给第 2 条「不许比 E1 更差」保护用（never_drop 判定函数等）；第 6/7/8 条已按负结果结项，不重开，本文件不做折外评估。
+以下为原 r3 说明：
+第 6、7、8 条 r3（医学门控 + 零调参）。新文件，不覆盖 graded_p2_v3_2c.py。
 - 读取冻结的医学规则（默认 config/medical_rules_med_r3b_final.json），所有门槛为固定值；
 - 无坐标下降、无阈值网格：配置空间为空集，训练集折外只评一次；
 - grade_case 硬执行：never_drop 类型/物种绝不删除；结核单独规则（>=1 条序列不删，NC>0 标疑似污染待复核，不用炎症）；
@@ -52,11 +57,10 @@
         fungi_protected = row["stratum"] == "fungi" and "skin_fungi:" not in flags.get(row["name"], {}).get("colonizer_or_reagent_cn", "")
         cond_strong = len(p2) >= 2 and float(a.get("p_any") or 0) < top - 1e-12
         cond_ratio = row["smrn"] < row["nc"]
-        cond_infl = ist == "not_support"
-        would_drop_rule = cond_strong and cond_ratio and cond_infl
+        # r3c：删除 drop_rule E2 炎症条件，炎症不参与删除判定
+        would_drop_rule = cond_strong and cond_ratio
         if not cond_strong: reasons.append("E1:唯一或最强P2")
         if not cond_ratio: reasons.append("E3:SMRN>=NC")
-        if not cond_infl: reasons.append(f"E2:炎症{ist}")
         if fungi_protected: reasons.append("E4:非马拉色菌真菌")
         if nd: reasons.append("never_drop")
         drop = would_drop_rule and not fungi_protected and not nd if opts.get("protect", True) else would_drop_rule
@@ -87,7 +91,7 @@
                 "ratio_ge_min": r["ratio"] >= rs["min_ratio"],
                 "smrn_ge_min": r["smrn"] >= opts["min_smrn"],
                 "nc_lt_smrn": r["nc"] < r["smrn"],
-                "inflam": (ist == "support") if opts.get("require_support") else (ist != "not_support"),
+                # r3c：删除炎症否决补报；炎症只作描述
             }
             if all(checks.values()):
                 new.append({"species": r["name"], "label": "P2", "grade": rs["label"],
@@ -95,7 +99,7 @@
                             "smrn": r["smrn"], "nc": r["nc"], "type": r["type"],
                             "rationale": f"r3_rescue: rank1 ratio={r['ratio']:.2f} SMRN={r['smrn']:.0f} NC={r['nc']:.0f} 炎症={ist}"})
                 grades.append(dict(base_rec(sid, r, infl), e1_label="none", action="add",
-                                   grade=rs["label"] + ("（炎症未知）" if ist == "unknown" else ""),
+                                   grade=rs["label"],
                                    evidence_fields=checks))
             else:
                 grades.append(dict(base_rec(sid, r, infl), e1_label="none", action="no_add",
\`\`\`

## 7 接入说明
第 2 条保护 r2（\`code/e1_floor_guard_v3_r2.py\`）目前固定读取已冻结的 \`config/medical_rules.json\`（med_r3），并校验其 sha。med_r3 的 never_drop_types 含整类 ntm 和 virus。r3e 尚未接入该保护，接入需要另出新代码文件并交监督员核查。

## 8 附录：NTM 整类口径敏感性分析（训练集，E1 折外）
| 口径 | 整类 NTM | 限定常见致病种 | 差 |
|---|---|---|---|
| E1 已报出的 NTM 条目（never_drop 实际能保护的对象） | 3 | 0 | 3 |
| E1 候选条目（type=ntm，550 例） | 947 | 134 | 813 |

- E1 报出的 3 条 NTM：FDMS0000062 奥布分枝杆菌、FDMS0001394 慕尼黑分枝杆菌、FDMS0001394 楚布分枝杆菌，都是 P2，金标准都是背景。限定口径下它们不受 never_drop 保护，但仍照常走 SMRN/NC 删除规则。
- FDMS0000787 脓肿分枝杆菌：金标准 P2，E1 未报出。限定口径和整类口径下它都属于脓肿分枝杆菌复合群 / NTM，但因为 E1 没有报出，两种口径下都是漏检。
- 数据来源：\`results/med_r3d_sources_audit/audit.json\`、\`ntm_train_candidates.tsv\`。

## 9 r3d → r3e diff
\`\`\`diff
--- config/medical_rules_med_r3d.json	2026-12-16 03:20:06.443780223 +0800
+++ config/medical_rules_med_r3e.json	2026-12-16 03:24:06.943525464 +0800
@@ -1,5 +1,5 @@
 {
-  "version": "med_r3d_20261216_draft",
+  "version": "med_r3e_20261216",
   "never_drop_types": [
     "mtbc",
     "parasite"
@@ -28,7 +28,10 @@
     "单核细胞增生李斯特菌",
     "土拉弗朗西斯菌",
     "炭疽芽孢杆菌",
-    "类鼻疽伯克霍尔德菌"
+    "类鼻疽伯克霍尔德菌",
+    "鸟分枝杆菌",
+    "脓肿分枝杆菌",
+    "堪萨斯分枝杆菌"
   ],
   "never_drop_semantics": "只是不删，不得升级：名单内条目不因在名单中而被补报、上调为 P1/P2",
   "mtbc_rule": {
@@ -119,8 +122,7 @@
     "max_per_case": 1,
     "only_e1_negative_cases": true,
     "inflam_secondary": {
-      "role": "仅描述性记录，不否决、不加分、不作为补报依据（医学审核定稿）",
-      "note": "r3c 的 not_support=否决 / support=仅加分记录 与医学定稿冲突，已停用；代码尚未接入本草案"
+      "role": "仅描述性记录，不否决、不加分、不作为补报依据（医学审核定稿）"
     },
     "design_basis_124": {
       "n_cases": 124,
@@ -135,12 +137,7 @@
       "note": "属规则设计依据（训练集归因），不是评估结果。同一主条件（排名第1、细菌、非名单、已命名、ratio>=2、SMRN>=5、NC<SMRN）在全部 E1 判阴病例上命中 23 条：金标 P2 2、金标 P1 3、背景 18；炎症否决（not_support）后剩 18 条：金标 P2 2、金标 P1 2、背景 14（其中 11 条在金标阴性病例）。预计 4 类净损失，规则仍按医学定稿执行、不为提升指标再调。",
       "table": "results/graded_p2_r3/prefreeze/p2only_124_attribution.tsv"
     },
-    "min_smrn_raw_note": "主值固定为 5；3 和 10 只作附录敏感性分析，不参与任何选择",
-    "inflam_secondary_r3c_original": {
-      "not_support": "否决",
-      "unknown": "不否决、不作为依据，grade 标注炎症未知",
-      "support": "仅加分记录"
-    }
+    "min_smrn_raw_note": "主值固定为 5；3 和 10 只作附录敏感性分析，不参与任何选择"
   },
   "small_stratum_rule": {
     "min_events": 30,
@@ -154,14 +151,8 @@
     -48,
     0
   ],
-  "inflam_thresholds": {
-    "crp_mg_L": 10,
-    "pct_ng_mL_single": 0.5,
-    "pct_ng_mL_pair": 0.25,
-    "il6_pg_mL": 7
-  },
-  "inflam_rule": "PCT>=0.5 单项即算支持；否则 CRP>10、PCT>=0.25、IL-6>7 三项中至少两项满足才算支持",
-  "missing_inflam": "unknown：不能作为补报依据，也不能当成「不高」来支持删除",
+  "inflam_rule": "仅描述：CRP、PCT、IL-6 按本院↑标记描述；PCT 0.25/0.5 为文献切点并列描述。炎症不参与删除或补报判定。",
+  "missing_inflam": "unknown：炎症只作描述，任何炎症状态都不参与删除或补报判定",
   "inflam_role": "近窗炎症（检测前 24h，[-24,0]）在本数据中对补报无区分力（已报对 P2 支持率 7/32=22%，背景 200/546=37%），不作补报依据，也不作加分项，只作为描述性信息保留；不用于结核。「炎症不支持」也不能作为删除细菌条目的证据（约 50% 细菌性肺炎 PCT<0.5，PCTCN12）。",
   "sources": {
     "never_drop_types": {
@@ -187,18 +178,18 @@
     "rescue_min_ratio": "方法学先例：Miller S, et al. Genome Res 2019;29(5):831-842. DOI 10.1101/gr.238170.118（RPM-r = RPM样本/RPM阴性对照，NTC最小RPM设为1，RPM-r≥10判检出，用于脑脊液）；Wilson MR, et al. N Engl J Med 2019;380(24):2327-2340. DOI 10.1056/NEJMoa1803396（按预设阈值报告）。本项目 (SMRN+1)/(NC+1)≥2 为原始序列数比值，未按RPM归一，数值2与min_smrn_raw=5均为项目约定，非文献",
     "inflam_window_hours": "项目约定，非文献；动力学背景：Póvoa P, et al. Intensive Care Med 2023;49(2):142-153. DOI 10.1007/s00134-022-06956-y（CRP半衰期19 h；PCT半衰期22-35 h）；Samsudin I, Vasikaran SD. Clin Biochem Rev 2017;38(2):59-68",
     "inflam_thresholds": {
-      "pct": "降钙素原急诊临床应用专家共识组. 降钙素原(PCT)急诊临床应用的专家共识. 中华急诊医学杂志 2012;21(9):944-951. DOI 10.3760/cma.j.issn.1671-0282.2012.09.005（脓毒症诊断界值>0.5 ng/mL；呼吸道感染 0.25-0.5 可能、>0.5 很可能存在需治疗的细菌感染；约50%细菌性肺炎PCT<0.5，PCT低不能排除细菌感染）；Samsudin & Vasikaran 2017 同上；Schuetz P, et al. Cochrane Database Syst Rev 2017;(10):CD007498. DOI 10.1002/14651858.CD007498.pub3",
-      "crp": "Pepys MB, Hirschfield GM. C-reactive protein: a critical update. J Clin Invest 2003;111(12):1805-1812（健康成人第99百分位10 mg/L；参考区间上限，非诊断切点）",
-      "il6": "Roche Diagnostics. Fact Sheet for Healthcare Providers: Elecsys IL-6, FDA EUA, 2020-06-02（817名健康人第95百分位7 pg/mL；仅适用Elecsys平台；参考区间上限，非诊断切点；本项目检测平台未核到）；工程核查：labs 无平台/单位/参考区间字段；训练集 IL-6「↑」最小值为 10.14 pg/mL，「正常」最大值为 9.82，7<IL-6<10.14 的 63 条读数均标「正常」，与 Elecsys 7 不一致；平台名称未核到",
-      "组合规则": "项目约定，非文献"
+      "il6": "本院参考区间标记，平台和单位未知；观测到标↑的最小值为 10.14 pg/mL",
+      "crp": "本院参考区间标记，平台和单位未知；文献参考：Pepys MB, Hirschfield GM. J Clin Invest 2003;111(12):1805-1812（CRP>10 为参考区间上限，非诊断切点）",
+      "pct": "本院参考区间标记，平台和单位未知；文献切点 0.25/0.5 ng/mL 并列描述：降钙素原急诊临床应用专家共识组. 降钙素原(PCT)急诊临床应用的专家共识. 中华急诊医学杂志 2012;21(9):944-951. DOI 10.3760/cma.j.issn.1671-0282.2012.09.005（脓毒症诊断界值>0.5 ng/mL；呼吸道感染 0.25-0.5 可能、>0.5 很可能存在需治疗的细菌感染；约50%细菌性肺炎PCT<0.5，PCT低不能排除细菌感染）；Samsudin & Vasikaran 2017 同上；Schuetz P, et al. Cochrane Database Syst Rev 2017;(10):CD007498. DOI 10.1002/14651858.CD007498.pub3",
+      "组合规则": "r3d 的「PCT 单项或三项中两项」组合为项目约定；r3e 中炎症只作描述，该组合不参与判定"
     },
     "small_stratum_rule": "项目方法学约束（监督员/医学审核要求），非医学文献",
     "drop_rule": "项目约定（开发折、r2c 36条误删拆解），非文献；仅「样本读数应高于阴性对照」思路参考 Miller S, et al. Genome Res 2019;29(5):831-842",
-    "rescue": "依据 124 例归因分布 + 医学审核定稿（med_r3）；炎症降级为次要条件按监督员 02:58 要求，待医学审核复核",
+    "rescue": "依据 124 例归因分布 + 医学审核定稿（med_r3）；炎症不参与补报（医学审核定稿：炎症只作描述）",
     "colonizer_spelling_variants": "数据拼写核对（species 名中为「罗尔斯顿」），非医学改动",
     "inflam_role": "医学审核定稿（漏斗 G5）：近窗炎症对补报无区分力，只作描述性信息"
   },
-  "supersedes": "不取代任何已冻结文件；med_r3（e7115b14…1c24）仍是唯一已冻结版本；med_r3b/_final/r3b2/r3c 保留不改",
+  "supersedes": "不取代任何已有文件；med_r3（e7115b14…1c24）仍是已冻结版本；r3b/r3b_final/r3b2/r3c/r3d 保留不改。r3e 提交后不得修改，要改只能另出 r3f。",
   "changes_vs_med_r3": [
     "新增 drop_rule（固定条件，含 4 条例外条款 E1-E4，来自 r2c 36 条误删逐例拆解）",
     "rescue 增加：候选须为该病例 E1 p_any 排名第 1、须为已命名菌种（非 '-' 或带 '*' 的未定种）、never_drop 名单菌不补报（只不删不升级）",
@@ -211,8 +202,7 @@
       "不属 never_drop_types / never_drop_species_cn",
       "E4：不属真菌层中 skin_fungi 以外的菌（念珠菌、曲霉等不自动删除）",
       "E1：该病例 E1 报出 P2 ≥2 条，且本条不是 p_any 最强的一条（唯一/最强 P2 一律不删）",
-      "E3：SMRN < NC，即 (SMRN+1)/(NC+1) < 1（样本读数不高于阴性对照）",
-      "E2：近窗炎症状态已知且为 not_support（unknown 不能支持删除）"
+      "E3：SMRN < NC，即 (SMRN+1)/(NC+1) < 1（样本读数不高于阴性对照）"
     ],
     "grade_on_drop": "background_待复核",
     "design_basis_r2c_misdrop": {
@@ -228,17 +218,26 @@
       ],
       "r2c_background_drops": 61,
       "background_still_dropped": 7,
-      "table": "results/graded_p2_r3/prefreeze/misdrop_36_audit.tsv"
+      "table": "results/graded_p2_r3/prefreeze/misdrop_36_audit.tsv",
+      "saved_by_E2_note": "历史设计依据；E2 已删除，不再参与判定"
     },
-    "E2_medical_conflict": "E2 把「近窗炎症已知且 not_support」作为删除的必要条件，等于把「炎症不支持」当作删除证据；与医学审核定稿「炎症不支持不能作为删除细菌条目的强证据」「炎症只作描述」冲突。本草案不擅自改判定条件，标为待医学审核/监督决定是否删除 E2；未处理前本草案不得冻结。"
+    "E2_removed": {
+      "removed_condition": "E2：近窗炎症状态已知且为 not_support（unknown 不能支持删除）",
+      "decision": "医学审核定稿：整条删除 E2。炎症既不当删除条件，也不当补报条件。",
+      "reasons": [
+        "PCTCN12：约一半细菌性肺炎患者 PCT<0.5 ng/mL，PCT 低不能排除细菌性肺炎，「炎症不支持」不能作为删除细菌条目的证据",
+        "本数据中近窗炎症对补报无区分力：已报对的金标准 P2 炎症支持率 7/32=22%，背景 200/546=37%，背景反而更高",
+        "两次试跑中因炎症条件删掉的条目里，金标准 P2 分别占 3/10（r3b2 试跑，results/graded_p2_r3/run）和 5/11（r2c 中带「炎症不高」条款触发的删除）"
+      ]
+    }
   },
-  "draft_note": "med_r3d 草案：在 med_r3c 草案基础上写入医学审核出处定稿。r3c 原 draft_note 误写为「med_r3b2 冻结版」，本版更正为草案说明。",
+  "draft_note": "med_r3e：在 r3d 基础上落实医学审核三项定稿（NTM 限定口径、删除 drop_rule E2、IL-6 按院内↑标记仅描述）。r3e 只给第 2 条「不许比 E1 更差」保护用；第 6/7/8 条已按负结果结项，不重开。",
   "changes_vs_med_r3b_final": [
     "never_drop_types 去掉 parasite、virus，移入 never_drop_types_pending（无出处不生效）",
     "min_smrn_raw 主值固定 5，敏感性 3/10 仅附录"
   ],
   "attribution_caveat": "规则设计用了训练集折外金标准归因（36 条误删、124 例），因此 r3 训练集折外结果偏乐观，以方案冻结后的测试集一次评估为准。",
-  "status": "草案，未冻结：出处已按医学审核 med_r3b_出处定稿_20261216 写入；NTM 口径、drop_rule E2 炎症条件、IL-6 切点待医学审核/监督确认；未冻结前不得用于折外评估",
+  "status": "冻结候选（待医学终审与监督员核查）",
   "after_seeing_numbers": "本草案写于看过 r3b2 冻结前试跑数字（4 类 606/1000、exact 428/1000、P2 F1 0.4772）之后",
   "parasite_caveat": {
     "text": "寄生虫检出须标「待复核」，不因 never_drop 升级为 P1/P2",
@@ -273,9 +272,12 @@
     "土拉弗朗西斯菌": "中华临床感染病杂志 2022;15(2):90-102 推荐14（少见的呼吸道确定病原体）；国家卫生健康委. 人间传染的病原微生物目录. 国卫科教发〔2023〕24号（第二类，仅作辅助，按生物安全危害分类）",
     "炭疽芽孢杆菌": "中华临床感染病杂志 2022;15(2):90-102 表2（各标本类型均为＋＋）；国卫科教发〔2023〕24号 第二类；Liu Y, et al. Infect Drug Resist 2023;16:3601-3606. DOI 10.2147/IDR.S411717（952条高序列数病例；低序列数需种水平复核，近缘种误判文献未核到）",
     "类鼻疽伯克霍尔德菌": "中华临床感染病杂志 2022;15(2):90-102 推荐14；国卫科教发〔2023〕24号 第二类；仅限种级精确匹配，伯克霍尔德菌属为常见试剂/环境污染属（Salter SJ, et al. BMC Biol 2014;12:87. DOI 10.1186/s12915-014-0087-z）",
-    "格特隐球菌": "Perfect JR, et al. Clin Infect Dis 2010;50(3):291-322. DOI 10.1086/649858（明确涵盖 C. gattii，为治疗指南）；mNGS解读依据：中华临床感染病杂志 2022;15(2):90-102 表2、推荐14（隐球菌属）及中华检验医学杂志 2021;44(2):107-120 共识33；与新生隐球菌/隐球菌属共用出处（定稿 A13）"
+    "格特隐球菌": "Perfect JR, et al. Clin Infect Dis 2010;50(3):291-322. DOI 10.1086/649858（明确涵盖 C. gattii，为治疗指南）；mNGS解读依据：中华临床感染病杂志 2022;15(2):90-102 表2、推荐14（隐球菌属）及中华检验医学杂志 2021;44(2):107-120 共识33；与新生隐球菌/隐球菌属共用出处（定稿 A13）",
+    "鸟分枝杆菌": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；只不删、不升级",
+    "脓肿分枝杆菌": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；只不删、不升级",
+    "堪萨斯分枝杆菌": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；只不删、不升级"
   },
-  "never_drop_species_match_note": "数据中病毒写作「人类腺病毒3型」「猴腺病毒27型」「甲型流感病毒H1N1」「甲型流感病毒H3N2」等，精确名匹配不上；是否按包含匹配、猴腺病毒是否计入，待医学审核定。格特隐球菌、肺孢子菌属 未单列出处，暂由隐球菌属(33)/耶氏肺孢子菌(35)覆盖，待医学审核确认。分枝杆菌属出处(33)覆盖 never_drop_types 中的 ntm。",
+  "never_drop_species_match_note": "数据中病毒写作「人类腺病毒3型」「猴腺病毒27型」「甲型流感病毒H1N1」「甲型流感病毒H3N2」等，精确名匹配不上。病毒匹配方式与猴腺病毒是否计入：r3e 不新增病毒匹配规则，维持 r3d 名单原样（精确名 + 属级词干规则），该问题只记录。格特隐球菌与新生隐球菌/隐球菌属共用出处（医学审核定稿 A13）。肺孢子菌属未在 r3d 生效名单中。NTM 按 never_drop_ntm_rule 限定种。",
   "never_drop_species_pending_remove": [],
   "never_drop_species_pending_note": "med_r3c 中暂移出的 12 项，医学审核定稿 §0/§2 建议全部保留；已回到 never_drop_species_cn。语义：只不删、不升级。",
   "pending_rule_layer": {
@@ -292,14 +294,13 @@
   },
   "inflam_main_window_note": "近窗主口径 = 检测前 24h；48h 只作敏感性并列；读数在检测前 33–145h 的病例不算近窗，其中 PCT 很高的 3 例（FDMS0000086 PCT 3.21@-61h、FDMS0001830 PCT 9.57@-33h、FDMS0000530 PCT 4.46@-145h）单列为远窗，不计入主口径",
   "based_on": {
-    "file": "config/medical_rules_med_r3c.json",
-    "sha256": "06755b4ff06f86a29b6f527283a9fe360ec48b61e651d7463c471a76a1b2bc1e"
+    "file": "config/medical_rules_med_r3d.json",
+    "sha256": "5cb725cc9974d1dea1e2010956b521084d0dba6d408935003f72a278570f99b2"
   },
   "source_authority": {
     "file": "/workspace/mngs-takeover/医学审核/med_r3b_出处定稿_20261216.md",
     "sha256": "97f6f7f82d7099b85f86ddf161e26050587217f7ab6c67085c59915ffb998c8e"
   },
-  "frozen_note_r3c_original": "冻结后运行 r3 折外，跑完不得修改；若需修改另存 med_r3c 新文件并重新冻结提交。本版是零调参：所有门槛为固定值，不在训练集任何折上搜索。",
   "never_drop_species_restored_from_pending": [
     "嗜肺军团菌",
     "军团菌属",
@@ -344,17 +345,28 @@
   },
   "never_drop_ntm_rule": {
     "policy": "species_limited",
+    "protected_groups": [
+      "鸟胞分枝杆菌复合群",
+      "脓肿分枝杆菌复合群",
+      "堪萨斯分枝杆菌"
+    ],
     "species_limited_cn": [
       "鸟分枝杆菌",
       "脓肿分枝杆菌",
       "堪萨斯分枝杆菌"
     ],
-    "species_limited_note": "按 R22 推荐16 的常见致病 NTM：鸟胞分枝杆菌复合群、脓肿分枝杆菌复合群、堪萨斯分枝杆菌。训练集 E1 候选中只出现「鸟分枝杆菌」「脓肿分枝杆菌」「堪萨斯分枝杆菌」三种写法；复合群其他成员（如胞内分枝杆菌、马赛分枝杆菌、博莱分枝杆菌）在训练集候选中未出现，若后续出现按复合群成员计入。龟分枝杆菌、偶发分枝杆菌等不计入。",
-    "alternative_whole_class": "备选：NTM 整类保留 never_drop，作为保守折中；sources 须写明「不删」是保守折中，不是医学上「NTM 检出即致病」",
-    "pending": "采用限定种还是整类，待医学审核确认；本草案主口径为限定种"
+    "match_note": "按 R22 推荐16 的常见致病 NTM：鸟胞分枝杆菌复合群、脓肿分枝杆菌复合群、堪萨斯分枝杆菌。训练集 E1 候选中只出现「鸟分枝杆菌」「脓肿分枝杆菌」「堪萨斯分枝杆菌」三种写法；复合群其他成员（如胞内分枝杆菌、马赛分枝杆菌、博莱分枝杆菌）在训练集候选中未出现，若后续出现按复合群成员计入。龟分枝杆菌、偶发分枝杆菌等不计入。",
+    "source": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）",
+    "not_protected_note": "不受保护不等于必须删：不在限定名单内的 NTM（如奥布、慕尼黑、楚布分枝杆菌）照常走 SMRN/NC 删除规则，并受「唯一/最强 P2 不删」等其他条件约束。",
+    "recall_note": "FDMS0000787 脓肿分枝杆菌是金标准 P2，但 E1 未报出，属 E1 漏检（召回问题）。never_drop 只能保护 E1 已报出的条目，因此两种口径下它都是漏检。作为 NTM 漏检单独一例记录，不为它增加规则。",
+    "notes_history": {
+      "r3d_alternative_whole_class": "备选：NTM 整类保留 never_drop，作为保守折中；sources 须写明「不删」是保守折中，不是医学上「NTM 检出即致病」",
+      "r3d_pending": "采用限定种还是整类，待医学审核确认；本草案主口径为限定种",
+      "decision": "医学审核定稿：采用限定口径；「整类保留」备选从生效逻辑中移除，仅在此留历史记录。整类口径的训练集命中数作为敏感性分析列在交付文附录。"
+    }
   },
-  "never_drop_types_ntm_removed_note": "never_drop_types 去掉整类 ntm，改由 never_drop_ntm_rule 按种限定（草案）",
-  "rescue_inflam_code_status": "graded_p2_v3_3.py 第 90 行仍按 ist != not_support 否决补报；本草案未接入推理，改代码须另出新文件",
+  "never_drop_types_ntm_removed_note": "never_drop_types 不含整类 ntm；NTM 只按 never_drop_ntm_rule 的限定种保护",
+  "rescue_inflam_code_status": "code/graded_p2_v3_3c.py 已删去删除规则的炎症条件（原 55–56 行）与补报的炎症否决（原 90 行）；原 graded_p2_v3_3.py 不动。未运行评估。",
   "rule_layer_evidence_type": {
     "mtbc 检出≥1 条序列不删": "文献：R22 推荐15",
     "mtbc NC>0 标待复核": "项目约定",
@@ -362,12 +374,13 @@
     "炎症窗口 [-24,0]": "项目约定；动力学背景 POVOA23/SAMS17",
     "PCT 切点 0.5/0.25": "文献：PCTCN12/SCHUETZ17",
     "CRP>10": "参考区间上限，非诊断切点（PEPYS03）",
-    "IL-6>7": "Elecsys 参考区间上限；本院 ↑ 下限 10.14，不一致；平台未核到",
     "PCT 单项或三项中两项": "项目约定",
     "rescue min_ratio=2 / min_smrn_raw=5": "项目约定；方法学先例 MILLER19（RPM-r≥10，脑脊液）",
     "drop_rule 阈值组合": "项目约定（开发折、r2c 36 条误删拆解）",
     "口腔定植名单": "文献：R22 推荐13，仅适用于痰和 BALF；本数据无标本类型字段（局限）",
-    "NTM never_drop": "R22 推荐16；限定常见致病种为主口径，整类保留为保守折中备选"
+    "NTM never_drop": "R22 推荐16；限定常见致病种（医学审核定稿）",
+    "IL-6": "本院↑标记，仅描述，不参与判定；平台和单位未知；观测到标↑的最小值 10.14 pg/mL",
+    "drop_rule E2": "已删除（医学审核定稿）"
   },
   "unverified_section_D": [
     "立克次体属的属级文献：未核到",
@@ -389,5 +402,53 @@
     "drop_rule 增加 E2_medical_conflict 标注（条件本身未改）",
     "sources 规则层逐项补出处或标项目约定；pending_rule_layer 全部更新",
     "新增 unverified_section_D"
+  ],
+  "scope": "r3e 只给第 2 条「不许比 E1 更差」保护用；第 6/7/8 条已按负结果结项，不重开。",
+  "inflam_descriptive": {
+    "role": "仅描述，不参与判定",
+    "decision_effect": "炎症整体只作描述；本项改动不影响任何删除或补报判定，只影响描述口径",
+    "il6": {
+      "field": "本院↑标记；观测到标↑的最小值 10.14 pg/mL",
+      "numeric_cutoff": null,
+      "source": "本院参考区间标记，平台和单位未知；观测到标↑的最小值为 10.14 pg/mL",
+      "role": "仅描述，不参与判定"
+    },
+    "crp": {
+      "field": "本院↑标记",
+      "observed": "训练集标↑最小值 8.03，标「正常」最大值 8.0",
+      "source": "本院参考区间标记，平台和单位未知",
+      "role": "仅描述，不参与判定"
+    },
+    "pct": {
+      "field": "本院↑标记",
+      "observed": "训练集标↑最小值 0.11，标「正常」最大值 0.1",
+      "literature_cutoffs_parallel_description": {
+        "pct_ng_mL": [
+          0.25,
+          0.5
+        ],
+        "source": "PCTCN12/SCHUETZ17",
+        "role": "仅描述，不参与判定"
+      },
+      "source": "本院参考区间标记，平台和单位未知",
+      "role": "仅描述，不参与判定"
+    },
+    "window": "近窗主口径 [-24,0]（项目约定），[-48,0] 敏感性；仅用于描述"
+  },
+  "inflam_thresholds_r3d_original": {
+    "crp_mg_L": 10,
+    "pct_ng_mL_single": 0.5,
+    "pct_ng_mL_pair": 0.25,
+    "il6_pg_mL": 7
+  },
+  "inflam_thresholds_note": "r3d 的数值切点移入 inflam_thresholds_r3d_original，仅作历史记录；r3e 描述口径改按院内↑标记，PCT 0.25/0.5 作为文献切点并列描述。均不参与判定。",
+  "changes_vs_med_r3d": [
+    "version=med_r3e_20261216，status=冻结候选（待医学终审与监督员核查）；新增 scope",
+    "NTM 采用限定口径；三种限定 NTM 加入 never_drop_species_cn；整类保留备选移入 notes_history",
+    "drop_rule 删除 E2 炎症条件；新增 E2_removed 及三点理由",
+    "rescue 炎症只作描述；sources.rescue 去掉「待医学审核复核」",
+    "IL-6/CRP/PCT 描述改为本院↑标记，新增 inflam_descriptive（仅描述）；数值切点移入历史记录；IL-6 不设数值切点",
+    "missing_inflam 改为炎症任何状态都不参与判定",
+    "清理 never_drop_species_match_note 中的待定表述"
   ]
 }
\`\`\`

