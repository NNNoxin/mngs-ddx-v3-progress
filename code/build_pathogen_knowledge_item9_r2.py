"""第 9 条 知识表 r2（新文件）：在 r1 基础上写入马拉色菌逐种裁定。只作标注；不覆盖 r1。"""
import copy, hashlib, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "config/pathogen_knowledge_item9_r1.json"; OUT = ROOT / "config/pathogen_knowledge_item9_r2.json"
if OUT.exists(): raise SystemExit(f"拒绝覆盖 {OUT}")
kb = json.loads(SRC.read_text(encoding="utf-8"))
kb["version"] = "pathogen_knowledge_item9_r2_20261216"
kb["supersedes"] = {"file": "config/pathogen_knowledge_item9_r1.json", "sha256": hashlib.sha256(SRC.read_bytes()).hexdigest()}
kb["malassezia_review"] = {"file": "/workspace/mngs-takeover/医学审核/医学审核_马拉色菌逐种分级_20261216.md", "sha256": "8b1552ec0abad690cfe381f866ab3db44c2e5418ca673b88e6a1168739adfd43"}
FIND = "Findley K, et al. Topographic diversity of fungal and bacterial communities in human skin. Nature 2013;498(7454):367-370（PubMed 23698366 核对卷期页一致）"
RAH = "RAHIMLOU25：Rahimlou S, Amend AS, James TY. Malassezia in environmental studies is derived from human inputs. mBio 2025;16(6):e0114225（r3f 已引用）"
kb["C_species_overrides"] = [
 {"name": "球形马拉色菌", "level": "C", "reason": "人体皮肤优势真菌之一；医学审核未核到新生儿血流感染病例；FDMS0000459 SMRN 3 对 NC 122 支持污染",
  "evidence_record": {"numbers_file": "results/e1_floor_guard_r3c_allrestore/review_allowed_gold_P2_r2rule_v2_放行条件.tsv", "lines": [15, 33], "sha256": "f753d4d7788e7a947cb0b1aced8eacfed27304df23fb03b51427c05e4032ebfe",
    "cross_check": "results/plan_9_10_11/e1_gold_items_all_train.tsv 第 383 行 smrn=3.0 nc=122.0 gold P2 e1 pred_P2",
    "train_membership": "split_train.tsv 第 256 行 = FDMS0000459"},
  "source": FIND + "；" + RAH},
 {"name": "限制性马拉色菌", "level": "C", "reason": "皮肤最常见的马拉色菌；医学审核未核到新生儿血流感染病例",
  "evidence_record": {"related_case": "FDMS0000481 限制性马拉色菌 SMRN 4 对 NC 23",
    "numbers_file": "results/e1_floor_guard_r3c_allrestore/review_allowed_gold_P2_r2rule_v2_放行条件.tsv", "lines": [17, 35],
    "cross_check": "results/plan_9_10_11/e1_gold_items_all_train.tsv 第 402 行 smrn=4.0 nc=23.0",
    "train_membership": "split_train.tsv 第 271 行 = FDMS0000481"},
  "source": FIND + "；" + RAH},
 {"name": "合轴马拉色菌", "level": "C", "source": "沿用 r3f skin_fungi 名单"},
 {"name": "马拉色菌属", "level": "C", "match": "genus", "source": "沿用 r3f skin_fungi 名单（未定种）"}]
for it in kb["B"]["items"]:
    if it["name"] == "糠枇马拉色菌":
        it["source"] = "Surmont I, Gavilanes A, Vandepitte J, et al. Malassezia furfur fungaemia in infants receiving intravenous lipid emulsions. A rarity or just underestimated? Eur J Pediatr 1989;148:435-438（出版方页面核对卷、页；期号未显示，不写）"
        it["source_status"] = "已核实（出版方页面）"
        it["match_note"] = "只限糠枇马拉色菌这一种，不泛化到马拉色菌属"
kb["B"]["items"].append({"name": "厚皮马拉色菌", "match": "exact", "latin": "Malassezia_pachydermatis",
  "source": "Chang HJ, Miller HL, Watkins N, et al. An epidemic of Malassezia pachydermatis in an intensive care nursery associated with colonization of health care workers' pet dogs. N Engl J Med 1998;338(11):706-711（PubMed 9494146 核对卷期页一致）",
  "source_status": "已核实（PubMed）", "note": "species_names.tsv 中没有厚皮马拉色菌条目，漏斗三组中也没有该菌；列入只为完整记录，B 级只限表里列明的种"})
kb["malassezia_notes"] = [
 "C 级不等于删除：FDMS0000459 球形马拉色菌、FDMS0000481 限制性马拉色菌的金标仍是 P2，主口径仍是 A 层全部恢复；写入「金标口径问题」局限。",
 "「本审核未核到」指没有找到新生儿血流感染的病例文献，不代表文献证明它从不致病；以后若核到可靠病例，再改为 B。",
 "B 级只限表里列明的种，不许泛化到属级。"]
OUT.write_text(json.dumps(kb, ensure_ascii=False, indent=2), encoding="utf-8")
print(hashlib.sha256(OUT.read_bytes()).hexdigest())
