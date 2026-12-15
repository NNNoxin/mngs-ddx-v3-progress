"""第 9 条 新生儿血标本病原知识表 r1（新文件）：按医学审核 2026-12-16 裁定分 A/B/C/D 四级，只作标注。
不删、不补、不改 P1/P2；不调用大模型；不读测试集；不覆盖已有文件。"""
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import medical_rules_r3 as M
ROOT = Path(__file__).resolve().parents[1]
R3F = ROOT / "config/medical_rules_med_r3f.json"
OUT = ROOT / "config/pathogen_knowledge_item9_r1.json"
if OUT.exists(): raise SystemExit(f"拒绝覆盖 {OUT}")
r = M.load_rules(R3F)
CONS = "中华医学会儿科学分会新生儿学组, 中国医师协会新生儿科医师分会感染专业委员会. 新生儿败血症诊断及治疗专家共识（2019年版）. 中华儿科杂志 2019;57(4):252-257. DOI 10.3760/cma.j.issn.0578-1310.2019.04.005"
A = {"level": "A_明确致病", "never_drop_species_cn": r["never_drop_species_cn"], "mtbc": "结核分枝杆菌复合群（含 paths_v3.MTBC_CN_MEMBERS）",
     "source": "沿用 r3f never_drop_species_sources 与 sources.never_drop_types.mtbc 逐条出处",
     "note": "never_drop 只是不删、不升级、不补报；此处仅作标注"}
B_items = [
 {"name": "大肠埃希菌", "match": "exact", "source": CONS + "；「三、病原菌」：国内 EOS 以肠杆菌属为主（如大肠埃希菌）", "source_status": "已核实原文"},
 {"name": "无乳链球菌", "match": "exact", "source": CONS + "；「三、病原菌」：GBS（B 族链球菌），无乳链球菌即 GBS", "source_status": "已核实原文；种名对应为分类学常识"},
 {"name": "肺炎克雷伯菌", "match": "exact", "source": CONS + "；「三、病原菌」：气管插管机械通气患儿以 G- 菌如铜绿假单胞菌、肺炎克雷伯菌、沙雷菌等多见", "source_status": "已核实原文"},
 {"name": "金黄色葡萄球菌", "match": "exact", "source": CONS + "；「三、病原菌」：国内 LOS 除 CONS 外，金黄色葡萄球菌主要见于皮肤化脓性感染", "source_status": "已核实原文"},
 {"name": "凝固酶阴性葡萄球菌", "match": "list:colonizer_or_reagent_cn.skin_CoNS", "members_r3f": r["colonizer_or_reagent_cn"]["skin_CoNS"],
  "source": CONS + "；「三、病原菌」：LOS 国外以 CONS 主要是表皮葡萄球菌为最多，多见于早产儿，尤其长期动脉或静脉置管者；国内 LOS 除 CONS 外……",
  "source_status": "已核实原文（CONS 整体）；skin_CoNS 名单中除表皮葡萄球菌外各种归入 CONS 为分类学常识",
  "note": "从 C 改列 B，注：依赖置管等临床信息（医学审核裁定）。名单外的其他凝固酶阴性葡萄球菌（如溶血葡萄球菌、科氏葡萄球菌、路邓葡萄球菌）本次不扩入，留 D，是否纳入交医学审核"},
 {"name": "肠球菌属", "match": "genus_suffix:肠球菌", "source": "医学审核举例；2019 共识「三、病原菌」原文未提及肠球菌", "source_status": "出处待核"},
 {"name": "念珠菌属", "match": "genus_suffix:念珠菌", "source": "医学审核举例；2019 共识主要讨论细菌性脓毒症，「三、病原菌」原文未提及念珠菌", "source_status": "出处待核"},
 {"name": "糠枇马拉色菌", "match": "exact", "source": "医学审核：可在接受静脉脂肪乳的新生儿中引起导管相关真菌血症；2019 共识原文未提及马拉色菌。数据中写法为「糠枇马拉色菌」",
  "source_status": "出处待核", "note": "从 C（skin_fungi）改列 B；球形、限制性马拉色菌仍按皮肤背景留 C"},
]
C = {"level": "C_常见污染或背景", "lists": {k: v for k, v in r["colonizer_or_reagent_cn"].items()},
     "moved_to_B": {"skin_CoNS": "全部改列 B", "skin_fungi": "仅糠枇马拉色菌改列 B"},
     "source": "沿用 r3f sources.colonizer_or_reagent_cn",
     "R22_applicability": "凡引用 R22（中华临床感染病杂志 2022;15(2):90-102，呼吸道标本共识）处，本项目为血标本，属间接引用"}
kb = {"version": "pathogen_knowledge_item9_r1_20261216", "based_on": {"file": "config/medical_rules_med_r3f.json", "sha256": hashlib.sha256(R3F.read_bytes()).hexdigest()},
      "medical_review": {"file": "/workspace/mngs-takeover/医学审核/医学审核_优化9_10_11开工计划_20261216.md", "sha256": "b763bb3a7a8b9b42125db28e2fb8d4a9f8dff72a3fbcdaad7cd65cb991dc5414"},
      "specimen": "据数据说明全部为新生儿血标本（mac_inputs2/README L1；kg_output/KG_Introduction.md L5/L107/L181）",
      "priority": "A > B > C > D（A 先判，其次 B，再次 C，其余 D）",
      "usage": "只作标注和描述，不删除、不补报、不改 P1/P2；不凭模型分或频数升级；不为提高命中扩大 A/B 名单",
      "A": A, "B": {"level": "B_条件致病", "items": B_items}, "C": C, "D": {"level": "D_未定", "rule": "其余全部归 D"}}
OUT.write_text(json.dumps(kb, ensure_ascii=False, indent=2), encoding="utf-8")
print(hashlib.sha256(OUT.read_bytes()).hexdigest())
