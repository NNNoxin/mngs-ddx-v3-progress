#!/usr/bin/env python3
"""med_r3d 草案生成与核查（新文件）。
- 以 config/medical_rules_med_r3c.json 为基础生成 config/medical_rules_med_r3d.json（草案，未冻结）；
- 出处文本逐字取自 /workspace/mngs-takeover/医学审核/med_r3b_出处定稿_20261216.md §5（并校验每条文本都出现在定稿原文中），§D 未核到项写「未核到」；
- 提供支持 exact_only 标记的名单匹配函数 match_entry_r3d；
- 统计训练集（E1 折外候选/报告）NTM 两种口径 never_drop 命中数、删除规则是否用炎症、IL-6 本院参考上限。
不改任何已有文件；不调用大模型；只读训练集（split_train.tsv）病例，不读测试集。"""
from __future__ import annotations
import copy, hashlib, json, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import paths_v3 as P  # noqa: E402
import eval_oof as EO  # noqa: E402
import medical_rules_r3 as M  # noqa: E402

ROOT = HERE.parent
SRC_DOC = Path("/workspace/mngs-takeover/医学审核/med_r3b_出处定稿_20261216.md")
R3C = ROOT / "config" / "medical_rules_med_r3c.json"
R3D = ROOT / "config" / "medical_rules_med_r3d.json"
OUT = ROOT / "results" / "med_r3d_sources_audit"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def safe_write(p: Path, text: str):
    if p.exists():
        raise SystemExit(f"拒绝覆盖已有文件：{p}")
    p.write_text(text, encoding="utf-8")


# ---------- 出处文本（逐字来自定稿 §5） ----------
R22 = "中华医学会细菌感染与耐药防治分会. 呼吸系统感染中宏基因组测序技术临床应用与结果解读专家共识. 中华临床感染病杂志 2022;15(2):90-102. DOI 10.3760/cma.j.issn.1674-2397.2022.02.002"
TONGSHANG = "同上 中华临床感染病杂志 2022;15(2):90-102"
SRC = {
    "嗜肺军团菌": R22 + "（推荐14、表2：军团菌属检出即使序列数少仍需考虑致病；提醒军团菌存在水源污染可能，判读需谨慎）",
    "军团菌属": R22 + "（推荐14、表2：军团菌属检出即使序列数少仍需考虑致病；提醒军团菌存在水源污染可能，判读需谨慎）",
    "肺炎衣原体": TONGSHANG + " 推荐14（常见呼吸道确定致病病原体）；肺炎支原体表2中BALF与痰为＋（可能有意义）",
    "肺炎支原体": TONGSHANG + " 推荐14（常见呼吸道确定致病病原体）；肺炎支原体表2中BALF与痰为＋（可能有意义）",
    "鹦鹉热衣原体": TONGSHANG + " 推荐14、表2（鹦鹉热衣原体BALF ＋＋）",
    "贝氏柯克斯体": "同上 推荐14；Zhang X, et al. Clinical usefulness of metagenomic next-generation sequencing for Rickettsia and Coxiella burnetii diagnosis. Eur J Clin Microbiol Infect Dis 2023;42(6):681-689. DOI 10.1007/s10096-023-04586-w",
    "恙虫病东方体": "Liu X, et al. The Early Diagnosis of Scrub Typhus by Metagenomic Next-Generation Sequencing. Front Public Health 2021;9:755228. DOI 10.3389/fpubh.2021.755228（1-460条；1-2条序列仅判疑似，其中1条的病例最终诊断非恙虫病，须结合临床）",
    "立克次体属": "Zhang X, et al. Eur J Clin Microbiol Infect Dis 2023;42(6):681-689（出处仅到具体种：日本、黑龙江、霍尼立克次体）；属级为工程约定，非文献",
    "单核细胞增生李斯特菌": "中华医学会神经病学分会感染性疾病与脑脊液细胞学学组. 中枢神经系统感染性疾病的脑脊液宏基因组学第二代测序应用专家共识. 中华神经科杂志 2021;54(12):1234-1240. DOI 10.3760/cma.j.cn113694-20210730-00532（脑脊液检出非定植且环境少见微生物如李斯特菌应考虑致病；特异性序列数可低至8个）",
    "土拉弗朗西斯菌": "中华临床感染病杂志 2022;15(2):90-102 推荐14（少见的呼吸道确定病原体）；国家卫生健康委. 人间传染的病原微生物目录. 国卫科教发〔2023〕24号（第二类，仅作辅助，按生物安全危害分类）",
    "炭疽芽孢杆菌": "中华临床感染病杂志 2022;15(2):90-102 表2（各标本类型均为＋＋）；国卫科教发〔2023〕24号 第二类；Liu Y, et al. Infect Drug Resist 2023;16:3601-3606. DOI 10.2147/IDR.S411717（952条高序列数病例；低序列数需种水平复核，近缘种误判文献未核到）",
    "类鼻疽伯克霍尔德菌": "中华临床感染病杂志 2022;15(2):90-102 推荐14；国卫科教发〔2023〕24号 第二类；仅限种级精确匹配，伯克霍尔德菌属为常见试剂/环境污染属（Salter SJ, et al. BMC Biol 2014;12:87. DOI 10.1186/s12915-014-0087-z）",
    "新生隐球菌/格特隐球菌/隐球菌属": "Perfect JR, et al. Clin Infect Dis 2010;50(3):291-322. DOI 10.1086/649858（明确涵盖 C. gattii，为治疗指南）；mNGS解读依据：中华临床感染病杂志 2022;15(2):90-102 表2、推荐14（隐球菌属）及中华检验医学杂志 2021;44(2):107-120 共识33",
}
RULE_SRC = {
    "mtbc_detect_min_reads_1_never_drop": "中华临床感染病杂志 2022;15(2):90-102 推荐15（MTBC即使序列数极少仍需考虑致病，污染可能性低，至少1条特异性序列即视为阳性）；Shi Y, Li P. 下呼吸道感染宏基因组二代测序检测出低序列数病原体的诊断价值与思考. 中华结核和呼吸杂志 2023;46(4):311-314. DOI 10.3760/cma.j.cn112147-20221129-00939",
    "mtbc_nc_gt_0_flag": "项目约定，非文献（R22 要求低序列数MTBC回溯质控并以PCR/Xpert验证，方向一致）",
    "mtbc_use_inflammation_false": "Kang YA, et al. Korean J Intern Med 2009;24(4):337-342. DOI 10.3904/kjim.2009.24.4.337（结核PCT中位0.029 ng/mL，CRP中位5.27 mg/dL，CRP仍高于参考区间）；Ugajin M, et al. Eur Respir J 2011;37(2):371-375. DOI 10.1183/09031936.00011910（结核PCT通常不高）。注：无文献支持「结核CRP常常不高」，不得如此表述",
    "skin_fungi": "Rahimlou S, Amend AS, James TY. Malassezia in environmental studies is derived from human inputs. mBio 2025;16(6):e0114225. DOI 10.1128/mbio.01142-25（皮肤最常见真菌，宏基因组数据中与人源污染一致）；临床mNGS专门文献：未核到；具体名单为项目约定",
    "oral_commensal": "中华临床感染病杂志 2022;15(2):90-102 推荐13（痰/BALF检出草绿色链球菌、韦荣球菌属、罗氏菌属等上呼吸道定植菌，考虑定植可能大）；轻型/口腔/缓症/唾液/副血链球菌归入草绿色链球菌群为审核判断；仅适用于痰和BALF",
    "skin_other.奥斯陆莫拉菌": "Du J, et al. Background Filtering of Clinical Metagenomic Sequencing with a Library Concentration-Normalized Model. Microbiol Spectr 2022;10(5):e01779-22. DOI 10.1128/spectrum.01779-22（Moraxella osloensis 为临床mNGS显著背景污染物）",
    "名单整体": "中华检验医学杂志 2021;44(2):107-120 共识25（实验室应建立自己的背景微生物数据库）；名单取舍为项目约定",
    "inflam_window_hours": "项目约定，非文献；动力学背景：Póvoa P, et al. Intensive Care Med 2023;49(2):142-153. DOI 10.1007/s00134-022-06956-y（CRP半衰期19 h；PCT半衰期22-35 h）；Samsudin I, Vasikaran SD. Clin Biochem Rev 2017;38(2):59-68",
    "pct": "降钙素原急诊临床应用专家共识组. 降钙素原(PCT)急诊临床应用的专家共识. 中华急诊医学杂志 2012;21(9):944-951. DOI 10.3760/cma.j.issn.1671-0282.2012.09.005（脓毒症诊断界值>0.5 ng/mL；呼吸道感染 0.25-0.5 可能、>0.5 很可能存在需治疗的细菌感染；约50%细菌性肺炎PCT<0.5，PCT低不能排除细菌感染）；Samsudin & Vasikaran 2017 同上；Schuetz P, et al. Cochrane Database Syst Rev 2017;(10):CD007498. DOI 10.1002/14651858.CD007498.pub3",
    "crp": "Pepys MB, Hirschfield GM. C-reactive protein: a critical update. J Clin Invest 2003;111(12):1805-1812（健康成人第99百分位10 mg/L；参考区间上限，非诊断切点）",
    "il6": "Roche Diagnostics. Fact Sheet for Healthcare Providers: Elecsys IL-6, FDA EUA, 2020-06-02（817名健康人第95百分位7 pg/mL；仅适用Elecsys平台；参考区间上限，非诊断切点；本项目检测平台未核到）",
    "组合规则": "项目约定，非文献",
    "rescue_min_ratio_and_min_smrn_raw": "方法学先例：Miller S, et al. Genome Res 2019;29(5):831-842. DOI 10.1101/gr.238170.118（RPM-r = RPM样本/RPM阴性对照，NTC最小RPM设为1，RPM-r≥10判检出，用于脑脊液）；Wilson MR, et al. N Engl J Med 2019;380(24):2327-2340. DOI 10.1056/NEJMoa1803396（按预设阈值报告）。本项目 (SMRN+1)/(NC+1)≥2 为原始序列数比值，未按RPM归一，数值2与min_smrn_raw=5均为项目约定，非文献",
    "drop_rule": "项目约定（开发折、r2c 36条误删拆解），非文献；仅「样本读数应高于阴性对照」思路参考 Miller S, et al. Genome Res 2019;29(5):831-842",
    "ntm": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）；整类never_drop是保守折中，非「NTM检出即致病」",
}
UNVERIFIED_D = [
    "立克次体属的属级文献：未核到",
    "炭疽芽孢杆菌与蜡样芽胞杆菌群近缘种误判的文献：未核到",
    "临床 mNGS 报告中马拉色菌作为背景菌的专门文献：未核到",
    "奥斯陆莫拉菌作为真感染病原的文献：未核到",
    "该项目 IL-6 检测平台与 Elecsys 是否一致：定稿记为未核到；本次工程核查见 il6_platform_audit（平台名称仍未核到，本院 ↑ 标记下限为 10.14 pg/mL）",
    "WILSON19 补充附录里的具体阈值数值：未核到",
    "「结核患者 CRP 常常不高」的文献：没有找到，且已有数据与之相反（KANG09）；该说法已撤回",
]


def verify_sources_verbatim():
    doc = SRC_DOC.read_text(encoding="utf-8")
    bad = []
    for k, v in list(SRC.items()) + list(RULE_SRC.items()):
        # 「同上」展开前的原文须在定稿中；其余逐字比对
        if v not in doc:
            bad.append(k)
    if bad:
        raise SystemExit(f"出处文本与定稿不一致：{bad}")
    return len(SRC) + len(RULE_SRC)


# ---------- exact_only 匹配 ----------
def match_entry_r3d(name, entry, canon, match_flags=None):
    """与 medical_rules_r3.match_entry 相同，但 match_flags[entry].exact_only=true 时：
    只做种名精确匹配（含别名规范化后相等），不做任何属级/词干/包含匹配。"""
    mf = (match_flags or {}).get(entry) or {}
    if mf.get("exact_only"):
        names = {entry, *mf.get("aliases", [])}
        return name in names or canon(name) in {canon(x) for x in names}
    return M.match_entry(name, entry, canon)


def build_r3d():
    r3c = json.loads(R3C.read_text(encoding="utf-8"))
    d = copy.deepcopy(r3c)
    d["version"] = "med_r3d_20261216_draft"
    d["status"] = "草案，未冻结：出处已按医学审核 med_r3b_出处定稿_20261216 写入；NTM 口径、drop_rule E2 炎症条件、IL-6 切点待医学审核/监督确认；未冻结前不得用于折外评估"
    d["based_on"] = {"file": "config/medical_rules_med_r3c.json", "sha256": sha(R3C)}
    d["source_authority"] = {"file": str(SRC_DOC), "sha256": sha(SRC_DOC)}
    d["supersedes"] = "不取代任何已冻结文件；med_r3（e7115b14…1c24）仍是唯一已冻结版本；med_r3b/_final/r3b2/r3c 保留不改"
    d["draft_note"] = "med_r3d 草案：在 med_r3c 草案基础上写入医学审核出处定稿。r3c 原 draft_note 误写为「med_r3b2 冻结版」，本版更正为草案说明。"
    d.pop("frozen_note", None)
    d["frozen_note_r3c_original"] = r3c.get("frozen_note")

    # never_drop 12 项回到生效名单
    pend = list(r3c["never_drop_species_pending_remove"])
    assert len(pend) == 12
    d["never_drop_species_cn"] = list(r3c["never_drop_species_cn"]) + pend
    d["never_drop_species_pending_remove"] = []
    d["never_drop_species_pending_note"] = "med_r3c 中暂移出的 12 项，医学审核定稿 §0/§2 建议全部保留；已回到 never_drop_species_cn。语义：只不删、不升级。"
    d["never_drop_species_restored_from_pending"] = pend

    srcs = dict(r3c["never_drop_species_sources"])
    for k in pend:
        srcs[k] = SRC[k]
    srcs["肺炎支原体"] = SRC["肺炎支原体"] + "；附加条件：只不删，不能因为在名单中升级"
    srcs["恙虫病东方体"] = SRC["恙虫病东方体"] + "；附加条件：序列数低（1–2 条）时标「待复核」，只不删，不升级"
    srcs["立克次体属"] = SRC["立克次体属"] + "；属级文献：未核到"
    srcs["格特隐球菌"] = SRC["新生隐球菌/格特隐球菌/隐球菌属"] + "；与新生隐球菌/隐球菌属共用出处（定稿 A13）"
    srcs["新生隐球菌"] = SRC["新生隐球菌/格特隐球菌/隐球菌属"]
    srcs["隐球菌属"] = SRC["新生隐球菌/格特隐球菌/隐球菌属"]
    d["never_drop_species_sources"] = srcs

    d["never_drop_match_flags"] = {
        "类鼻疽伯克霍尔德菌": {"exact_only": True, "aliases": [],
                          "reason": "只按种名精确匹配；禁止按「伯克霍尔德菌属」或其他伯克霍尔德菌泛配（SALTER14 将 Burkholderia 列为常见试剂/污染属）"},
        "立克次体属": {"exact_only": False, "genus_match": True,
                   "reason": "属级为工程约定，出处仅到种级（ZHANG23：日本、黑龙江、霍尼立克次体）；属级文献未核到。只不删、不升级"},
    }
    d["never_drop_species_aliases"] = {
        "贝氏柯克斯体": ["贝纳柯克斯体", "伯氏考克斯氏体"],
    }
    d["never_drop_species_conditions"] = {
        "肺炎支原体": "只不删，不升级（R22 表2 中 BALF 与痰为＋，可能有意义）",
        "恙虫病东方体": "序列数低（LIU21 中 1–2 条仅判疑似）时标「待复核」；只不删，不升级",
        "立克次体属": "属级为工程约定；只不删，不升级",
        "类鼻疽伯克霍尔德菌": "exact_only：仅种名精确匹配",
        "炭疽芽孢杆菌": "LIU23 为 952 条高序列数病例；个位数序列需实验室种水平复核（审核判断）；与蜡样芽胞杆菌群近缘种误判文献：未核到",
        "单核细胞增生李斯特菌": "出处针对脑脊液等无菌体液；非脑脊液标本无直接出处，仍只做不删",
        "嗜肺军团菌/军团菌属": "R22 提醒军团菌存在水源污染可能；只不删，不升级",
        "寄生虫": "检出须标「待复核」，不因 never_drop 升级",
    }

    # NTM
    d["never_drop_types"] = ["mtbc", "parasite"]
    d["never_drop_ntm_rule"] = {
        "policy": "species_limited",
        "species_limited_cn": ["鸟分枝杆菌", "脓肿分枝杆菌", "堪萨斯分枝杆菌"],
        "species_limited_note": "按 R22 推荐16 的常见致病 NTM：鸟胞分枝杆菌复合群、脓肿分枝杆菌复合群、堪萨斯分枝杆菌。训练集 E1 候选中只出现「鸟分枝杆菌」「脓肿分枝杆菌」「堪萨斯分枝杆菌」三种写法；复合群其他成员（如胞内分枝杆菌、马赛分枝杆菌、博莱分枝杆菌）在训练集候选中未出现，若后续出现按复合群成员计入。龟分枝杆菌、偶发分枝杆菌等不计入。",
        "alternative_whole_class": "备选：NTM 整类保留 never_drop，作为保守折中；sources 须写明「不删」是保守折中，不是医学上「NTM 检出即致病」",
        "pending": "采用限定种还是整类，待医学审核确认；本草案主口径为限定种",
    }
    d["never_drop_types_ntm_removed_note"] = "never_drop_types 去掉整类 ntm，改由 never_drop_ntm_rule 按种限定（草案）"

    # mtbc 理由
    d["mtbc_rule"] = dict(r3c["mtbc_rule"])
    d["mtbc_rule"]["use_inflammation_false_reason"] = "CRP 组间重叠大，不能用于单例判断；PCT 在结核中通常不升高（KANG09/UGAJIN11/PCTCN12）。撤回「结核常 CRP 正常或仅轻度升高」的说法。"

    # 炎症角色
    d["inflam_role"] = "近窗炎症（检测前 24h，[-24,0]）在本数据中对补报无区分力（已报对 P2 支持率 7/32=22%，背景 200/546=37%），不作补报依据，也不作加分项，只作为描述性信息保留；不用于结核。「炎症不支持」也不能作为删除细菌条目的证据（约 50% 细菌性肺炎 PCT<0.5，PCTCN12）。"
    rs = d["rescue"]
    rs["inflam_secondary_r3c_original"] = rs.get("inflam_secondary")
    rs["inflam_secondary"] = {"role": "仅描述性记录，不否决、不加分、不作为补报依据（医学审核定稿）",
                              "note": "r3c 的 not_support=否决 / support=仅加分记录 与医学定稿冲突，已停用；代码尚未接入本草案"}
    d["rescue_inflam_code_status"] = "graded_p2_v3_3.py 第 90 行仍按 ist != not_support 否决补报；本草案未接入推理，改代码须另出新文件"

    # drop_rule E2 冲突标注（不改条件本身，标为待处理）
    d["drop_rule"] = copy.deepcopy(r3c["drop_rule"])
    d["drop_rule"]["E2_medical_conflict"] = "E2 把「近窗炎症已知且 not_support」作为删除的必要条件，等于把「炎症不支持」当作删除证据；与医学审核定稿「炎症不支持不能作为删除细菌条目的强证据」「炎症只作描述」冲突。本草案不擅自改判定条件，标为待医学审核/监督决定是否删除 E2；未处理前本草案不得冻结。"

    # sources
    s = copy.deepcopy(r3c["sources"])
    s["never_drop_species_cn"] = "逐条见 never_drop_species_sources；12 项出处来自医学审核定稿 §5"
    s["never_drop_types"] = dict(s["never_drop_types"])
    s["never_drop_types"]["ntm"] = s["never_drop_types"]["ntm"] + "；" + RULE_SRC["ntm"]
    s["mtbc_rule"] = {
        "detect_min_reads_1_never_drop": RULE_SRC["mtbc_detect_min_reads_1_never_drop"] + "（有文献支持）",
        "nc_gt_0_flag": RULE_SRC["mtbc_nc_gt_0_flag"],
        "use_inflammation_false": RULE_SRC["mtbc_use_inflammation_false"],
    }
    col = dict(s["colonizer_or_reagent_cn"])
    col["skin_fungi"] = RULE_SRC["skin_fungi"]
    col["oral_commensal"] = RULE_SRC["oral_commensal"] + "；局限：本数据没有标本类型字段，无法确认是否为痰/BALF"
    col["skin_other"] = "Hall & Lyman 2006（丙酸杆菌/微球菌/棒状杆菌）；奥斯陆莫拉菌：" + RULE_SRC["skin_other.奥斯陆莫拉菌"] + "；奥斯陆莫拉菌作为真感染病原的文献：未核到"
    col["skin_CoNS"] = col["skin_CoNS"] + "；R22 推荐13 亦把凝固酶阴性葡萄球菌列为上呼吸道定植菌（限痰/BALF）"
    col["名单整体"] = RULE_SRC["名单整体"]
    col["语义"] = "定植名单只禁止自动补报，不用于删除、降级或改 P1/P2；名单不缩小（医学审核定稿）"
    s["colonizer_or_reagent_cn"] = col
    s["inflam_window_hours"] = RULE_SRC["inflam_window_hours"]
    s["inflam_thresholds"] = {"pct": RULE_SRC["pct"], "crp": RULE_SRC["crp"],
                              "il6": RULE_SRC["il6"] + "；工程核查：labs 无平台/单位/参考区间字段；训练集 IL-6「↑」最小值为 10.14 pg/mL，「正常」最大值为 9.82，7<IL-6<10.14 的 63 条读数均标「正常」，与 Elecsys 7 不一致；平台名称未核到",
                              "组合规则": RULE_SRC["组合规则"]}
    s["rescue_min_ratio"] = RULE_SRC["rescue_min_ratio_and_min_smrn_raw"]
    s["drop_rule"] = RULE_SRC["drop_rule"]
    s["inflam_role"] = "医学审核定稿（漏斗 G5）：近窗炎症对补报无区分力，只作描述性信息"
    d["sources"] = s
    d["rule_layer_evidence_type"] = {
        "mtbc 检出≥1 条序列不删": "文献：R22 推荐15",
        "mtbc NC>0 标待复核": "项目约定",
        "mtbc 不按炎症处理": "文献：KANG09/UGAJIN11/PCTCN12（CRP 组间重叠大；PCT 在结核中通常不升高）",
        "炎症窗口 [-24,0]": "项目约定；动力学背景 POVOA23/SAMS17",
        "PCT 切点 0.5/0.25": "文献：PCTCN12/SCHUETZ17",
        "CRP>10": "参考区间上限，非诊断切点（PEPYS03）",
        "IL-6>7": "Elecsys 参考区间上限；本院 ↑ 下限 10.14，不一致；平台未核到",
        "PCT 单项或三项中两项": "项目约定",
        "rescue min_ratio=2 / min_smrn_raw=5": "项目约定；方法学先例 MILLER19（RPM-r≥10，脑脊液）",
        "drop_rule 阈值组合": "项目约定（开发折、r2c 36 条误删拆解）",
        "口腔定植名单": "文献：R22 推荐13，仅适用于痰和 BALF；本数据无标本类型字段（局限）",
        "NTM never_drop": "R22 推荐16；限定常见致病种为主口径，整类保留为保守折中备选",
    }
    d["pending_rule_layer"] = {k: "已按医学审核定稿补出处，见 sources / rule_layer_evidence_type" for k in r3c["pending_rule_layer"]}
    d["unverified_section_D"] = UNVERIFIED_D
    d["changes_vs_med_r3c"] = [
        "12 个 pending_remove 物种回到 never_drop_species_cn，逐条写入定稿 §5 出处",
        "新增 never_drop_match_flags：类鼻疽伯克霍尔德菌 exact_only",
        "新增 never_drop_species_aliases：贝氏柯克斯体别名",
        "新增 never_drop_species_conditions：肺炎支原体、恙虫病东方体等附加条件",
        "never_drop_types 去掉整类 ntm，新增 never_drop_ntm_rule（限定常见致病种；整类为备选）",
        "mtbc_rule 增加 use_inflammation_false_reason（更正 CRP 理由）",
        "inflam_role 改为只作描述性信息；rescue.inflam_secondary 停用否决与加分",
        "drop_rule 增加 E2_medical_conflict 标注（条件本身未改）",
        "sources 规则层逐项补出处或标项目约定；pending_rule_layer 全部更新",
        "新增 unverified_section_D",
    ]
    return d


def audit(d):
    import pandas as pd
    train = EO.read_train_ids()
    preds = EO.merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    gold = EO.load_gold(train)
    alias = EO.expand_aliases()
    canon = lambda x: EO.canonicalize(x, alias)
    res = {}

    # ---- NTM 两种口径
    common = set(d["never_drop_ntm_rule"]["species_limited_cn"])
    rows = []
    for sid in train:
        p = preds[sid]
        anns = {a["species"]: a["label"] for a in p.get("annotations") or []}
        g1 = {canon(x) for x in gold[sid]["P1"]}
        g2 = {canon(x) for x in gold[sid]["P2"]}
        for nm, sc in (p.get("scores") or {}).items():
            if sc.get("type") != "ntm":
                continue
            cn = canon(nm)
            rows.append({"study_id": sid, "species": nm, "e1_label": anns.get(nm, "none"),
                         "gold": "P2" if cn in g2 else "P1" if cn in g1 else "bg",
                         "smrn": sc.get("smrn"), "nc": sc.get("nc"), "common_pathogenic": nm in common})
    df = pd.DataFrame(rows)
    rep = df[df.e1_label.isin(["P1", "P2"])]
    res["ntm"] = {
        "candidate_rows_type_ntm": {"whole_class": int(len(df)), "species_limited": int(df.common_pathogenic.sum()),
                                    "difference": int(len(df) - df.common_pathogenic.sum()),
                                    "cases_whole_class": int(df.study_id.nunique())},
        "E1_reported_ntm_items(never_drop实际能保护的对象)": {
            "whole_class": int(len(rep)), "species_limited": int(rep.common_pathogenic.sum()),
            "difference": int(len(rep) - rep.common_pathogenic.sum()),
            "by_gold_whole_class": dict(Counter(rep.gold)),
            "detail": rep.to_dict("records")},
        "gold_ntm_items": df[df.gold != "bg"][["study_id", "species", "e1_label", "gold"]].to_dict("records"),
        "species_limited_breakdown_candidates": dict(Counter(df[df.common_pathogenic].species)),
        "ntm_species_in_candidates": dict(Counter(df.species)),
    }

    # ---- exact_only 验证
    names = sorted({nm for sid in train for nm in (preds[sid].get("scores") or {})})
    mf = d["never_drop_match_flags"]
    burk = [n for n in names if "伯克霍尔德" in n]
    res["exact_only_check"] = {
        "burkholderia_names_in_train_candidates": {n: None for n in burk},
        "exact_only_matches_for_类鼻疽伯克霍尔德菌": [n for n in burk if match_entry_r3d(n, "类鼻疽伯克霍尔德菌", canon, mf)],
        "hypothetical_genus_entry_伯克霍尔德菌属_matches(旧匹配逻辑)": [n for n in burk if M.match_entry(n, "伯克霍尔德菌属", canon)],
        "hypothetical_genus_entry_with_exact_only": [n for n in burk if match_entry_r3d(n, "伯克霍尔德菌属", canon, {"伯克霍尔德菌属": {"exact_only": True}})],
        "立克次体属_matches": [n for n in names if match_entry_r3d(n, "立克次体属", canon, mf)],
    }
    # 12 项在训练集候选中的命中
    hits = {}
    for e in d["never_drop_species_restored_from_pending"]:
        hits[e] = [n for n in names if match_entry_r3d(n, e, canon, mf)]
    res["restored_12_matches_in_train_candidates"] = hits

    # ---- IL-6
    labs = pd.read_parquet(P.MNGS1200 / "labs.parquet")
    lt = labs[labs.study_id.isin(set(train))]
    il6 = lt[lt["item"] == "白细胞介素-6检测(快速法)"].copy()
    il6["v"] = pd.to_numeric(il6["value"].astype(str).str.replace(r"^[<>＜＞≤≥]", "", regex=True))
    by = {}
    for st, g in il6.groupby(il6.status.astype(str)):
        by[st] = {"n": int(len(g)), "min": float(g.v.min()), "max": float(g.v.max())}
    res["il6_platform_audit"] = {
        "labs_columns": list(labs.columns),
        "unit_field_present": False, "reference_range_field_present": False, "platform_field_present": False,
        "item_name": "白细胞介素-6检测(快速法)",
        "train_rows": int(len(il6)), "train_cases": int(il6.study_id.nunique()),
        "status_by": by,
        "normal_rows_gt_7": int(((il6.status == "正常") & (il6.v > 7)).sum()),
        "rows_between_7_and_10.14": int(((il6.v > 7) & (il6.v < 10.14)).sum()),
        "censored_values": dict(Counter(il6.value.astype(str)[il6.value.astype(str).str.contains(r"[<>]")])),
        "conclusion": "本院 IL-6 ↑ 标记下限 10.14 pg/mL，与 Elecsys 参考上限 7 pg/mL 不一致；检测平台名称在数据与项目文档中未核到",
    }
    return res, df


def main():
    n_ok = verify_sources_verbatim()
    if OUT.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{OUT}")
    d = build_r3d()
    safe_write(R3D, json.dumps(d, ensure_ascii=False, indent=2) + "\n")
    res, df = audit(d)
    OUT.mkdir(parents=True)
    res["sources_verbatim_checked"] = n_ok
    res["inputs_sha256"] = {str(R3C.relative_to(ROOT)): sha(R3C), str(SRC_DOC): sha(SRC_DOC),
                            "config/medical_rules.json": sha(ROOT / "config/medical_rules.json")}
    res["output_sha256"] = {"config/medical_rules_med_r3d.json": sha(R3D)}
    res["api_calls"] = 0
    res["test_split_read"] = False
    safe_write(OUT / "audit.json", json.dumps(res, ensure_ascii=False, indent=2, default=str) + "\n")
    df.to_csv(OUT / "ntm_train_candidates.tsv", sep="\t", index=False)
    print(json.dumps({k: res[k] for k in ("ntm", "exact_only_check", "il6_platform_audit", "output_sha256")}, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()

