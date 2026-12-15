#!/usr/bin/env python3
"""med_r3f 生成与核对（新文件）。以 config/medical_rules_med_r3e.json 为基础，按医学终审 R1–R4 修改。
- 输出到 --outdir；目录已存在则报错退出。不改任何已有文件；不调用大模型；不读测试集。
- R3 立克次体统计只用训练集：split_train.tsv、candidates.parquet（按训练集过滤）、species_names.tsv、E1 训练集折外预测。
r3f 只给第 2 条「不许比 E1 更差」保护用；第 6/7/8 条已按负结果结项，不重开。"""
from __future__ import annotations
import argparse, copy, hashlib, json, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import paths_v3 as P  # noqa: E402
import eval_oof as EO  # noqa: E402
import medical_rules_r3 as M  # noqa: E402

ROOT = HERE.parent
R3E = ROOT / "config" / "medical_rules_med_r3e.json"
R3E_SHA = "d657584aa3acd8dbda2bea3a119b801c260ec4bf3ae0eac6e60e6e0703b18363"
ALIAS_MAP = ROOT / "results" / "graded_p2_r3" / "run" / "medical_alias_map.json"
V2_ALIASES = P.ALIASES_JSON
SCOPE = ("r3f 只给第 2 条「不许比 E1 更差」保护用；第 6/7/8 条已按负结果结项，不重开。"
         "第 2 条主口径关闭补报，只保留删除与保护；补报只作附录里的敏感性分析，只在开发折上跑。")

# R2：按分类学预先写定，不看数据
NTM_LIMITED = {
    "鸟胞分枝杆菌复合群": ["鸟分枝杆菌", "胞内分枝杆菌", "嵌合分枝杆菌"],
    "脓肿分枝杆菌复合群": ["脓肿分枝杆菌", "马赛分枝杆菌", "博莱分枝杆菌"],
    "堪萨斯分枝杆菌": ["堪萨斯分枝杆菌"],
}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def rickettsia_train():
    import pandas as pd
    tr = set(EO.read_train_ids())
    sp = pd.read_csv(P.SPECIES, sep="\t")
    cand = pd.read_parquet(P.CANDIDATES)
    cand = cand[cand.study_id.isin(tr)]
    preds = EO.merge_fold_preds([P.PHASE1_E1_FOLD0, P.PHASE1_E1_FOLD1])
    alias = EO.expand_aliases()
    canon = lambda x: EO.canonicalize(x, alias)
    rc = cand[cand.Species.astype(str).str.startswith("Rickettsia")]
    rows = []
    for (lat, cn), g in rc.groupby(["Species", "Chinese"]):
        cn = str(cn)
        genus_hit = bool(M.match_entry(cn, "立克次体属", canon))
        e1_scores = sum(1 for sid in tr if cn in (preds[sid].get("scores") or {})) if cn != "-" else None
        e1_rep = sum(1 for sid in tr for a in (preds[sid].get("annotations") or []) if a["species"] == cn) if cn != "-" else None
        rows.append({"latin": lat, "chinese_in_data": cn, "candidate_rows": int(len(g)),
                     "candidate_cases": sorted(set(g.study_id)),
                     "genus_rule_立克次体属_matches": genus_hit,
                     "e1_score_entries_with_this_chinese_name": e1_scores,
                     "e1_reported_entries_with_this_chinese_name": e1_rep})
    return sorted(rows, key=lambda r: r["latin"])


PATHOGENICITY = {
    "Rickettsia_felis": {"cn": "猫蚤立克次体", "judgement": "对人致病（蚤传斑点热病原）",
                         "basis": "Parola P. Rickettsia felis: from a rare disease in the USA to a common cause of fever in sub-Saharan Africa. Clin Microbiol Infect 2011;17(7):996-1000（综述：人蚤传斑点热病原）；医学审核出处定稿：ZHANG23 检出的立克次体为日本、黑龙江、霍尼立克次体，立克次体属级为工程约定",
                         "action": "保留 never_drop（只不删、不升级）；属级为工程约定"},
    "Rickettsia_raoultii": {"cn": "-（数据中无中文名）", "judgement": "对人致病（蜱传淋巴结病/SENLAT、DEBONY 病原之一）",
                            "basis": "Mediannikov O, et al. Rickettsia raoultii sp. nov. Int J Syst Evol Microbiol 2008；CDC EID 2014;20(5)「Human Infections with Rickettsia raoultii, China」",
                            "action": "数据中文名为「-」，属级中文词干匹配不到它；不改判定，记录此匹配缺口"},
    "Rickettsia_argasii": {"cn": "立克次体*", "judgement": "对人致病性未确立：仅从澳洲蝙蝠软蜱（Argas dewae）分离，未找到人类感染报道；也没有证据表明它是对人不致病的蜱内共生体",
                           "basis": "Izzard L, et al. Isolation of a divergent strain of Rickettsia japonica from Dew's Australian bat argasid ticks (Argas (Carios) dewae) in Victoria, Australia. Ticks Tick Borne Dis 2018;9(6):1484-1488. DOI 10.1016/j.ttbdis.2018.07.007（ATCC VR-1665 分离自蝙蝠软蜱）",
                           "action": "数据中文名「立克次体*」不以「立克次体」结尾，属级规则匹配不到；不满足「蜱内共生、对人不致病」的改只记录条件，不改判定，列为待医学审核确认"},
}


def build(rick):
    assert sha(R3E) == R3E_SHA, "r3e sha 与登记不符"
    d = json.loads(R3E.read_text(encoding="utf-8"))
    e = copy.deepcopy(d)
    e["version"] = "med_r3f_20261216"
    e["status"] = "冻结候选（按医学终审 R1–R4 修订，待医学复核与监督员核查）"
    e["scope"] = SCOPE
    e["based_on"] = {"file": "config/medical_rules_med_r3e.json", "sha256": R3E_SHA}
    e["medical_review"] = {"file": "/workspace/mngs-takeover/医学审核/医学审核_med_r3e终审_20261216.md",
                           "sha256": "9ca8cc2e263b8fc973d5308e7ceb06c0ec16177c7b66934e4a9dc68b465fd99d"}
    e["supersedes"] = "不取代任何已有文件；r3e 及其他规则文件保留不改。"

    # R1
    old = e["sources"]["never_drop_types"]["ntm"]
    phrase = "；整类never_drop是保守折中，非「NTM检出即致病」"
    assert phrase in old
    e["sources"]["never_drop_types"]["ntm"] = old.replace(phrase, "") + "；r3f 采用限定口径：never_drop 只保留鸟胞分枝杆菌复合群、脓肿分枝杆菌复合群、堪萨斯分枝杆菌（医学审核定稿与终审 A1）"
    e["never_drop_ntm_rule"]["notes_history"]["r3e_sources_whole_class_phrase"] = "整类never_drop是保守折中，非「NTM检出即致病」（r3e sources.never_drop_types.ntm 原文，r3f 移入历史记录）"

    # R2
    nr = e["never_drop_ntm_rule"]
    flat = [n for g in NTM_LIMITED.values() for n in g]
    nr["species_limited_by_group"] = NTM_LIMITED
    nr["species_limited_cn"] = flat
    nr["match_note"] = ("按 R22 推荐16 的常见致病 NTM：鸟胞分枝杆菌复合群、脓肿分枝杆菌复合群、堪萨斯分枝杆菌。"
                        "species_limited_cn 按分类学预先写定复合群成员（鸟胞分枝杆菌复合群：鸟分枝杆菌、胞内分枝杆菌、嵌合分枝杆菌；"
                        "脓肿分枝杆菌复合群：脓肿分枝杆菌、马赛分枝杆菌、博莱分枝杆菌；堪萨斯分枝杆菌），不依据数据。"
                        "匹配代码只按名单中的名称匹配，不会自动把复合群其他成员计入；名单以外的名称（含只写到复合群或亚种拉丁名而无对应中文名的情况）不受保护。"
                        "龟分枝杆菌、偶发分枝杆菌等不计入。")
    nr["mabc_subspecies_check"] = ("脓肿分枝杆菌复合群包括 M. abscessus subsp. abscessus、subsp. massiliense、subsp. bolletii，中文名按医学终审写为脓肿分枝杆菌、马赛分枝杆菌、博莱分枝杆菌，已全部列入。"
                                   "species_names.tsv 中没有单独的 M. massiliense / M. bolletii 条目；若数据以其他中文写法出现，不会被匹配，需另行补充名单（出新版本）。")
    for n in flat:
        if n not in e["never_drop_species_cn"]:
            e["never_drop_species_cn"].append(n)
        e["never_drop_species_sources"].setdefault(n, nr["source"] + "；复合群成员，按分类学预先写定；只不删、不升级")

    # R3
    e["genus_match_semantics"] = e["genus_match_semantics"].replace(
        "results/graded_p2_r3/medical_alias_map.json",
        "results/graded_p2_r3/run/medical_alias_map.json（r3 实际输出路径；匹配代码为 code/medical_rules_r3.py 的 match_entry/build_alias_map；名称规范化别名表为 DDx_v2_实验/artifacts/aliases.json，只含结核分枝杆菌复合群）")
    e["alias_and_match_paths"] = {
        "match_code": "code/medical_rules_r3.py（match_entry、build_alias_map；属级规则：名单项以「属」结尾时按去掉「属」的词干做后缀匹配）",
        "alias_map_output": "results/graded_p2_r3/run/medical_alias_map.json",
        "alias_map_output_sha256": sha(ALIAS_MAP),
        "canonical_alias_table": "DDx_v2_实验/artifacts/aliases.json",
        "canonical_alias_table_sha256": sha(V2_ALIASES),
        "correction": "r3d/r3e 中写的 results/graded_p2_r3/medical_alias_map.json 不存在，实际路径为 results/graded_p2_r3/run/medical_alias_map.json",
    }
    table = []
    for r in rick:
        p = PATHOGENICITY.get(r["latin"], {"judgement": "未评估", "basis": "未核到", "action": "待医学审核"})
        table.append(dict(r, **p))
    e["rickettsia_genus_rule"] = {
        "label": "属级为工程约定",
        "match_rule": "never_drop_species_cn 中「立克次体属」按词干「立克次体」后缀匹配",
        "train_species_table": table,
        "record_only_species": [],
        "record_only_note": "训练集中没有蜱内共生、对人不致病的立克次体种（如 R. bellii 未出现），因此没有种被改为只记录。R. argasii（立克次体*）对人致病性未确立，但也没有证据表明对人不致病，且当前属级规则匹配不到它，列为待医学审核确认。",
        "matching_gaps": "训练集 3 个立克次体条目中，属级规则只匹配到「猫蚤立克次体」；「立克次体*」（R. argasii）和「-」（R. raoultii）匹配不到。r3f 不扩展匹配，只记录。",
    }
    e["never_drop_match_flags"]["立克次体属"]["label"] = "属级为工程约定"
    e["never_drop_species_sources"]["立克次体属"] = e["never_drop_species_sources"]["立克次体属"] + "；属级为工程约定（监督员要求标明）"

    # R4
    rs = e["rescue"]
    rs["enabled_main"] = False
    rs["main_scope_note"] = "第 2 条主口径关闭补报，只保留删除与保护（医学终审 R4）"
    rs["appendix_sensitivity"] = {"enabled": True, "folds": "只在开发折上跑", "role": "附录敏感性分析，不进入主口径结果"}
    e["rescue_inflam_code_status"] = e.get("rescue_inflam_code_status", "") + "；注意：code/graded_p2_v3_3c.py 仍会执行 rescue 段，r3f 未改该代码；接入 r3f 的第 2 条保护代码必须读取 rescue.enabled_main=false 并关闭补报，须另出新文件。"

    e["changes_vs_med_r3e"] = [
        "R1：sources.never_drop_types.ntm 删除「整类never_drop是保守折中」并改为限定口径表述；原句移入 notes_history",
        "R2：species_limited_cn 补入胞内分枝杆菌、嵌合分枝杆菌、马赛分枝杆菌、博莱分枝杆菌，并同步加入 never_drop_species_cn；match_note 改为准确描述",
        "R3：更正别名映射路径；新增 alias_and_match_paths 与 rickettsia_genus_rule（训练集种名表、属级为工程约定）",
        "R4：rescue.enabled_main=false，补报只作开发折附录敏感性分析；scope 更新",
    ]
    return e


def checks(e):
    res = {}
    txt = json.dumps(e, ensure_ascii=False)
    res["whole_class_phrase_in_sources"] = "整类never_drop是保守折中" in json.dumps(e["sources"], ensure_ascii=False)
    res["待补文献_count"] = txt.count("待补文献")
    # 判定路径不含炎症
    dv = {"drop": e["drop_rule"]["drop_only_if_all"], "rescue_enabled_main": e["rescue"]["enabled_main"],
          "require_inflam_support": e["rescue"]["require_inflam_support"]}
    res["decision_view"] = dv
    res["inflam_in_drop_conditions"] = [c for c in e["drop_rule"]["drop_only_if_all"] if "炎症" in c or "not_support" in c]
    assert not res["whole_class_phrase_in_sources"]
    assert res["待补文献_count"] == 0
    assert not res["inflam_in_drop_conditions"]
    assert e["rescue"]["enabled_main"] is False, "主口径补报必须关闭"
    assert e["rescue"]["require_inflam_support"] is False
    assert "ntm" not in e["never_drop_types"]
    for n in ("胞内分枝杆菌", "嵌合分枝杆菌", "马赛分枝杆菌", "博莱分枝杆菌"):
        assert n in e["never_drop_species_cn"] and n in e["never_drop_ntm_rule"]["species_limited_cn"]
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    out = Path(a.outdir)
    out = out if out.is_absolute() else ROOT / out
    if out.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out}")
    rick = rickettsia_train()
    e = build(rick)
    chk = checks(e)
    out.mkdir(parents=True)
    txt = json.dumps(e, ensure_ascii=False, indent=2) + "\n"
    (out / "medical_rules_med_r3f.json").open("x", encoding="utf-8").write(txt)
    rep = {"scope": SCOPE, "checks": chk, "rickettsia_train_table": e["rickettsia_genus_rule"]["train_species_table"],
           "inputs_sha256": {"config/medical_rules_med_r3e.json": sha(R3E), "code/build_med_r3f.py": sha(Path(__file__)),
                             "results/graded_p2_r3/run/medical_alias_map.json": sha(ALIAS_MAP)},
           "output_sha256": {"medical_rules_med_r3f.json": hashlib.sha256(txt.encode()).hexdigest()},
           "api_calls": 0, "test_split_read": False}
    (out / "r3f_checks.json").open("x", encoding="utf-8").write(json.dumps(rep, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(rep, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

