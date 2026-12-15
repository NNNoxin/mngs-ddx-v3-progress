"""第 9 条 知识表 r3（新文件）：r2 + 肠球菌属、念珠菌属出处核实 + 厚皮马拉色菌「数据中 0 条」写明。不覆盖 r1/r2。"""
import hashlib, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "config/pathogen_knowledge_item9_r2.json"; OUT = ROOT / "config/pathogen_knowledge_item9_r3.json"
if OUT.exists(): raise SystemExit(f"拒绝覆盖 {OUT}")
kb = json.loads(SRC.read_text(encoding="utf-8"))
kb["version"] = "pathogen_knowledge_item9_r3_20261216"
kb["supersedes"] = {"file": "config/pathogen_knowledge_item9_r2.json", "sha256": hashlib.sha256(SRC.read_bytes()).hexdigest()}
for it in kb["B"]["items"]:
    if it["name"] == "肠球菌属":
        it["source"] = "Kariniotaki C, Thomou C, Gkentzi D, et al. Neonatal Sepsis: A Comprehensive Review. Antibiotics (Basel) 2024;14(1):6（MDPI 页面 25 December 2024；卷期按页面与 URL 2079-6382/14/1/6，文章号 6）。原文：「Other Gram-positive bacteria associated with LOS are Staphylococcus aureus, Enterococcus spp., and G.B. Strep.」"
        it["source_status"] = "已核实（出版方页面）"
    if it["name"] == "念珠菌属":
        it["source"] = "Kariniotaki C, et al. Antibiotics (Basel) 2024;14(1):6：「Candida spp. are the third most common cause of LOS in VLBW infants, with Candida parapsilosis emerging as a major pathogen in neonates with central venous catheters」；Dermitzaki N, Baltogianni M, et al. Invasive Candida Infections in Neonatal Intensive Care Units: Risk Factors and New Insights in Prevention. Pathogens 2024;13(8):660. DOI 10.3390/pathogens13080660：「Candida albicans is the most frequently isolated strain in neonatal invasive infections, followed by Candida parapsilosis」"
        it["source_status"] = "已核实（出版方页面 / PMC）"
    if it["name"] == "厚皮马拉色菌":
        it["data_count"] = "species_names.tsv 中「厚皮」0 条、pachydermatis 0 条；漏斗三组 0 条。补入不影响任何数字"
kb["B_pending_sources"] = [i["name"] for i in kb["B"]["items"] if "待核" in i["source_status"]]
kb["B_genus_level_note"] = "肠球菌属、念珠菌属为医学审核举例时按属列出；马拉色菌的 B 级只限糠枇、厚皮两种，不泛化到属级"
OUT.write_text(json.dumps(kb, ensure_ascii=False, indent=2), encoding="utf-8")
print(hashlib.sha256(OUT.read_bytes()).hexdigest(), kb["B_pending_sources"])
