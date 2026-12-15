#!/usr/bin/env python3
"""med_r3e 冻结候选生成与核对（新文件）。
- 以 config/medical_rules_med_r3d.json 为基础，生成 <outdir>/medical_rules_med_r3e.json；
- 医学审核三项定稿：NTM 限定口径；整条删除 drop_rule E2（炎症不作删除/补报条件）；IL-6 不设数值切点，按院内↑标记，仅描述；
- 核对：无「待补文献」；判定路径不含炎症/IL-6；列出全部「未核到」并标注是否参与判定；
- 断言 code/graded_p2_v3_3c.py 的判定语句不读炎症字段；断言第 2 条保护 r2 的判定不读炎症。
- --outdir 指定输出目录；目录已存在则报错退出。不改任何已有文件；不调用大模型；只读训练集 labs 的院内标记，不读测试集。
r3e 只给第 2 条「不许比 E1 更差」保护用；第 6/7/8 条已按负结果结项，不重开。"""
from __future__ import annotations
import argparse, ast, copy, hashlib, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import paths_v3 as P  # noqa: E402

ROOT = HERE.parent
R3D = ROOT / "config" / "medical_rules_med_r3d.json"
G3C = ROOT / "code" / "graded_p2_v3_3c.py"
GUARD2 = ROOT / "code" / "e1_floor_guard_v3_r2.py"
R3D_SHA = "5cb725cc9974d1dea1e2010956b521084d0dba6d408935003f72a278570f99b2"
SCOPE = "r3e 只给第 2 条「不许比 E1 更差」保护用；第 6/7/8 条已按负结果结项，不重开。"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def write_new(p: Path, text: str):
    if p.exists():
        raise SystemExit(f"拒绝覆盖已有文件：{p}")
    p.write_text(text, encoding="utf-8")


def lab_flags():
    import pandas as pd
    labs = pd.read_parquet(P.MNGS1200 / "labs.parquet")
    tr = set(pd.read_csv(P.TRAIN_SPLIT, sep="\t").studyID)
    lt = labs[labs.study_id.isin(tr)]
    out = {"labs_columns": list(labs.columns)}
    for key, item in (("crp", "C反应蛋白"), ("pct", "降钙素原测定(快速法)"), ("il6", "白细胞介素-6检测(快速法)")):
        s = lt[lt["item"] == item].copy()
        s["v"] = pd.to_numeric(s.value.astype(str).str.replace(r"^[<>＜＞≤≥]", "", regex=True))
        st = s.status.astype(str)
        out[key] = {"item": item, "train_rows": int(len(s)),
                    "status_counts": {k: int(v) for k, v in s.status.value_counts(dropna=False).items()},
                    "has_hospital_up_flag": bool((st == "↑").any()),
                    "min_value_flagged_up": float(s[st == "↑"].v.min()) if (st == "↑").any() else None,
                    "max_value_flagged_normal": float(s[st == "正常"].v.max()) if (st == "正常").any() else None}
    return out


def build(flags):
    d = json.loads(R3D.read_text(encoding="utf-8"))
    assert sha(R3D) == R3D_SHA, "r3d sha 与登记不符"
    e = copy.deepcopy(d)
    e["version"] = "med_r3e_20261216"
    e["status"] = "冻结候选（待医学终审与监督员核查）"
    e["scope"] = SCOPE
    e["based_on"] = {"file": "config/medical_rules_med_r3d.json", "sha256": R3D_SHA}
    e["supersedes"] = "不取代任何已有文件；med_r3（e7115b14…1c24）仍是已冻结版本；r3b/r3b_final/r3b2/r3c/r3d 保留不改。r3e 提交后不得修改，要改只能另出 r3f。"
    e["draft_note"] = "med_r3e：在 r3d 基础上落实医学审核三项定稿（NTM 限定口径、删除 drop_rule E2、IL-6 按院内↑标记仅描述）。" + SCOPE
    for k in ("frozen_note_r3c_original",):
        e.pop(k, None)

    # ---- 1 NTM 限定口径
    old_ntm = d["never_drop_ntm_rule"]
    e["never_drop_ntm_rule"] = {
        "policy": "species_limited",
        "protected_groups": ["鸟胞分枝杆菌复合群", "脓肿分枝杆菌复合群", "堪萨斯分枝杆菌"],
        "species_limited_cn": ["鸟分枝杆菌", "脓肿分枝杆菌", "堪萨斯分枝杆菌"],
        "match_note": old_ntm["species_limited_note"],
        "source": "中华临床感染病杂志 2022;15(2):90-102 推荐16（NTM需结合排名与种类别；非致病性NTM表2为±）",
        "not_protected_note": "不受保护不等于必须删：不在限定名单内的 NTM（如奥布、慕尼黑、楚布分枝杆菌）照常走 SMRN/NC 删除规则，并受「唯一/最强 P2 不删」等其他条件约束。",
        "recall_note": "FDMS0000787 脓肿分枝杆菌是金标准 P2，但 E1 未报出，属 E1 漏检（召回问题）。never_drop 只能保护 E1 已报出的条目，因此两种口径下它都是漏检。作为 NTM 漏检单独一例记录，不为它增加规则。",
        "notes_history": {
            "r3d_alternative_whole_class": old_ntm.get("alternative_whole_class"),
            "r3d_pending": old_ntm.get("pending"),
            "decision": "医学审核定稿：采用限定口径；「整类保留」备选从生效逻辑中移除，仅在此留历史记录。整类口径的训练集命中数作为敏感性分析列在交付文附录。",
        },
    }
    e["never_drop_types_ntm_removed_note"] = "never_drop_types 不含整类 ntm；NTM 只按 never_drop_ntm_rule 的限定种保护"
    names3 = e["never_drop_ntm_rule"]["species_limited_cn"]
    for n in names3:
        if n not in e["never_drop_species_cn"]:
            e["never_drop_species_cn"].append(n)
    for n in names3:
        e["never_drop_species_sources"][n] = e["never_drop_ntm_rule"]["source"] + "；只不删、不升级"

    # ---- 2 删除 drop_rule E2
    dr = e["drop_rule"]
    e2 = [c for c in dr["drop_only_if_all"] if c.startswith("E2")]
    assert len(e2) == 1
    dr["drop_only_if_all"] = [c for c in dr["drop_only_if_all"] if not c.startswith("E2")]
    dr.pop("E2_medical_conflict", None)
    dr["E2_removed"] = {
        "removed_condition": e2[0],
        "decision": "医学审核定稿：整条删除 E2。炎症既不当删除条件，也不当补报条件。",
        "reasons": [
            "PCTCN12：约一半细菌性肺炎患者 PCT<0.5 ng/mL，PCT 低不能排除细菌性肺炎，「炎症不支持」不能作为删除细菌条目的证据",
            "本数据中近窗炎症对补报无区分力：已报对的金标准 P2 炎症支持率 7/32=22%，背景 200/546=37%，背景反而更高",
            "两次试跑中因炎症条件删掉的条目里，金标准 P2 分别占 3/10（r3b2 试跑，results/graded_p2_r3/run）和 5/11（r2c 中带「炎症不高」条款触发的删除）",
        ],
    }
    db = dr.get("design_basis_r2c_misdrop", {})
    if "saved_by_E2" in db:
        db["saved_by_E2_note"] = "历史设计依据；E2 已删除，不再参与判定"

    # rescue：炎症不参与补报
    rs = e["rescue"]
    rs["require_inflam_support"] = False
    rs["inflam_secondary"] = {"role": "仅描述性记录，不否决、不加分、不作为补报依据（医学审核定稿）"}
    rs.pop("inflam_secondary_r3c_original", None)
    e["sources"]["rescue"] = "依据 124 例归因分布 + 医学审核定稿（med_r3）；炎症不参与补报（医学审核定稿：炎症只作描述）"
    e["rescue_inflam_code_status"] = "code/graded_p2_v3_3c.py 已删去删除规则的炎症条件（原 55–56 行）与补报的炎症否决（原 90 行）；原 graded_p2_v3_3.py 不动。未运行评估。"
    e["missing_inflam"] = "unknown：炎症只作描述，任何炎症状态都不参与删除或补报判定"

    # ---- 3 IL-6 / CRP / PCT 描述口径
    f = flags
    e["inflam_descriptive"] = {
        "role": "仅描述，不参与判定",
        "decision_effect": "炎症整体只作描述；本项改动不影响任何删除或补报判定，只影响描述口径",
        "il6": {"field": "本院↑标记；观测到标↑的最小值 10.14 pg/mL",
                "numeric_cutoff": None,
                "source": "本院参考区间标记，平台和单位未知；观测到标↑的最小值为 10.14 pg/mL",
                "role": "仅描述，不参与判定"},
        "crp": {"field": "本院↑标记",
                "observed": f"训练集标↑最小值 {f['crp']['min_value_flagged_up']}，标「正常」最大值 {f['crp']['max_value_flagged_normal']}",
                "source": "本院参考区间标记，平台和单位未知",
                "role": "仅描述，不参与判定"},
        "pct": {"field": "本院↑标记",
                "observed": f"训练集标↑最小值 {f['pct']['min_value_flagged_up']}，标「正常」最大值 {f['pct']['max_value_flagged_normal']}",
                "literature_cutoffs_parallel_description": {"pct_ng_mL": [0.25, 0.5], "source": "PCTCN12/SCHUETZ17", "role": "仅描述，不参与判定"},
                "source": "本院参考区间标记，平台和单位未知",
                "role": "仅描述，不参与判定"},
        "window": "近窗主口径 [-24,0]（项目约定），[-48,0] 敏感性；仅用于描述",
    }
    e["inflam_thresholds_r3d_original"] = e.pop("inflam_thresholds")
    e["inflam_thresholds_note"] = "r3d 的数值切点移入 inflam_thresholds_r3d_original，仅作历史记录；r3e 描述口径改按院内↑标记，PCT 0.25/0.5 作为文献切点并列描述。均不参与判定。"
    e["inflam_rule"] = "仅描述：CRP、PCT、IL-6 按本院↑标记描述；PCT 0.25/0.5 为文献切点并列描述。炎症不参与删除或补报判定。"
    s = e["sources"]
    s["inflam_thresholds"] = {
        "il6": "本院参考区间标记，平台和单位未知；观测到标↑的最小值为 10.14 pg/mL",
        "crp": "本院参考区间标记，平台和单位未知；文献参考：Pepys MB, Hirschfield GM. J Clin Invest 2003;111(12):1805-1812（CRP>10 为参考区间上限，非诊断切点）",
        "pct": "本院参考区间标记，平台和单位未知；文献切点 0.25/0.5 ng/mL 并列描述：" + d["sources"]["inflam_thresholds"]["pct"],
        "组合规则": "r3d 的「PCT 单项或三项中两项」组合为项目约定；r3e 中炎症只作描述，该组合不参与判定",
    }
    e["rule_layer_evidence_type"]["IL-6"] = e["rule_layer_evidence_type"].pop("IL-6>7")
    e["rule_layer_evidence_type"]["IL-6"] = "本院↑标记，仅描述，不参与判定；平台和单位未知；观测到标↑的最小值 10.14 pg/mL"
    e["rule_layer_evidence_type"]["NTM never_drop"] = "R22 推荐16；限定常见致病种（医学审核定稿）"
    e["rule_layer_evidence_type"]["drop_rule E2"] = "已删除（医学审核定稿）"

    # 清理 r3d 中遗留的待定表述
    e["never_drop_species_match_note"] = ("数据中病毒写作「人类腺病毒3型」「猴腺病毒27型」「甲型流感病毒H1N1」「甲型流感病毒H3N2」等，精确名匹配不上。"
                                          "病毒匹配方式与猴腺病毒是否计入：r3e 不新增病毒匹配规则，维持 r3d 名单原样（精确名 + 属级词干规则），该问题只记录。"
                                          "格特隐球菌与新生隐球菌/隐球菌属共用出处（医学审核定稿 A13）。肺孢子菌属未在 r3d 生效名单中。NTM 按 never_drop_ntm_rule 限定种。")
    e["changes_vs_med_r3d"] = [
        "version=med_r3e_20261216，status=冻结候选（待医学终审与监督员核查）；新增 scope",
        "NTM 采用限定口径；三种限定 NTM 加入 never_drop_species_cn；整类保留备选移入 notes_history",
        "drop_rule 删除 E2 炎症条件；新增 E2_removed 及三点理由",
        "rescue 炎症只作描述；sources.rescue 去掉「待医学审核复核」",
        "IL-6/CRP/PCT 描述改为本院↑标记，新增 inflam_descriptive（仅描述）；数值切点移入历史记录；IL-6 不设数值切点",
        "missing_inflam 改为炎症任何状态都不参与判定",
        "清理 never_drop_species_match_note 中的待定表述",
    ]
    return e


INFLAM_WORDS = ("infl", "il6", "il-6", "crp", "pct", "炎症")


def decision_view(e):
    """r3e 中参与判定的字段（never_drop、drop、rescue 条件、定植名单禁止补报）。"""
    return {
        "never_drop_types": e["never_drop_types"],
        "never_drop_species_cn": e["never_drop_species_cn"],
        "never_drop_ntm_rule.species_limited_cn": e["never_drop_ntm_rule"]["species_limited_cn"],
        "never_drop_match_flags": e["never_drop_match_flags"],
        "mtbc_rule": {k: e["mtbc_rule"][k] for k in ("detect_min_reads", "never_drop", "use_inflammation", "auto_rescue")},
        "drop_rule.drop_only_if_all": e["drop_rule"]["drop_only_if_all"],
        "rescue_conditions": {k: e["rescue"][k] for k in ("allowed_strata", "disabled_strata", "min_ratio", "min_smrn_raw",
                                                           "require_nc_lt_smrn", "require_inflam_support", "forbid_colonizers",
                                                           "require_rank1_by_e1_p_any", "require_named_species",
                                                           "forbid_never_drop_upgrade", "max_per_case", "only_e1_negative_cases")},
        "colonizer_or_reagent_cn": e["colonizer_or_reagent_cn"],
    }


def check_json(e):
    txt = json.dumps(e, ensure_ascii=False)
    res = {"pending_source_待补文献_count": txt.count("待补文献"), "pending_待补_count": txt.count("待补")}
    dv = decision_view(e)
    hits = []
    def walk(o, p):
        if isinstance(o, dict):
            for k, v in o.items():
                if any(w in str(k).lower() for w in INFLAM_WORDS) and not (p.endswith("rescue_conditions") and k == "require_inflam_support" and v is False) and not (p.endswith("mtbc_rule") and k == "use_inflammation" and v is False):
                    hits.append(p + "." + k)
                walk(v, p + "." + k)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, p + f"[{i}]")
        elif isinstance(o, str) and any(w in o.lower() for w in INFLAM_WORDS):
            hits.append(p + "=" + o)
    walk(dv, "")
    res["decision_view"] = dv
    res["inflammation_refs_in_decision_view"] = hits
    # 未核到
    occ = []
    def walk2(o, p):
        if isinstance(o, dict):
            for k, v in o.items():
                walk2(v, p + "." + k)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk2(v, p + f"[{i}]")
        elif isinstance(o, str):
            for _ in range(o.count("未核到")):
                occ.append(p)
    walk2(e, "")
    res["unverified_occurrences"] = occ
    return res


def ast_decision_check(path: Path, func: str, decision_targets: set):
    """检查函数内给判定变量赋值、或判定 if 条件中是否引用炎症名字。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == func)
    bad, checked = [], []
    def names(node):
        out = set()
        for n in ast.walk(node):
            if isinstance(n, ast.Name):
                out.add(n.id)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                out.add(n.value)
            elif isinstance(n, ast.Attribute):
                out.add(n.attr)
        return out
    def infl_names(ns):
        return sorted(x for x in ns if x in ("ist", "infl", "high", "inflam") or x.lower().startswith("inflam") or x in ("il6", "crp", "pct"))
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign):
            tg = {t.id for t in n.targets if isinstance(t, ast.Name)}
            dict_keys = set()
            if isinstance(n.value, ast.Dict):
                dict_keys = {k.value for k in n.value.keys if isinstance(k, ast.Constant)}
            if tg & decision_targets or (tg & {"checks"}):
                checked.append((n.lineno, sorted(tg)))
                h = infl_names(names(n.value))
                if "checks" in tg and "inflam" in dict_keys:
                    h.append("checks.inflam")
                if h:
                    bad.append((n.lineno, h))
        if isinstance(n, ast.If):
            h = infl_names(names(n.test))
            if h:
                bad.append((n.lineno, h))
    return {"file": str(path.relative_to(ROOT)), "function": func, "decision_assignments_checked": checked, "inflammation_in_decision": bad}


def guard_check():
    tree = ast.parse(GUARD2.read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "layer_a")
    bad = []
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign):
            tg = {t.id for t in n.targets if isinstance(t, ast.Name)}
            if tg & {"ok", "a0", "a1", "a2", "a3"}:
                ns = {x.id for x in ast.walk(n.value) if isinstance(x, ast.Name)}
                if ns & {"st", "a3"} or "a3" in tg:
                    bad.append((n.lineno, sorted(tg)))
    return {"file": str(GUARD2.relative_to(ROOT)), "inflammation_in_decision": bad}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    out = Path(a.outdir)
    out = out if out.is_absolute() else ROOT / out
    if out.exists():
        raise SystemExit(f"拒绝覆盖已有目录：{out}")
    flags = lab_flags()
    e = build(flags)
    chk = check_json(e)
    code_chk = {
        "graded_p2_v3_3c": ast_decision_check(G3C, "grade_case", {"drop", "would_drop_rule", "cond_strong", "cond_ratio"}),
        "e1_floor_guard_v3_r2": guard_check(),
    }
    assert chk["pending_source_待补文献_count"] == 0, chk
    assert not chk["inflammation_refs_in_decision_view"], chk["inflammation_refs_in_decision_view"]
    assert e["rescue"]["require_inflam_support"] is False
    assert not any(c.startswith("E2") for c in e["drop_rule"]["drop_only_if_all"])
    assert not code_chk["graded_p2_v3_3c"]["inflammation_in_decision"], code_chk
    assert not code_chk["e1_floor_guard_v3_r2"]["inflammation_in_decision"], code_chk
    assert e["inflam_descriptive"]["il6"]["numeric_cutoff"] is None
    out.mkdir(parents=True)
    txt = json.dumps(e, ensure_ascii=False, indent=2) + "\n"
    write_new(out / "medical_rules_med_r3e.json", txt)
    report = {"scope": SCOPE, "lab_hospital_flags_train": flags, "json_checks": chk, "code_checks": code_chk,
              "inputs_sha256": {"config/medical_rules_med_r3d.json": sha(R3D), "code/graded_p2_v3_3c.py": sha(G3C),
                                "code/e1_floor_guard_v3_r2.py": sha(GUARD2), "code/build_med_r3e.py": sha(Path(__file__))},
              "output_sha256": {"medical_rules_med_r3e.json": hashlib.sha256(txt.encode("utf-8")).hexdigest()},
              "api_calls": 0, "test_split_read": False}
    write_new(out / "r3e_checks.json", json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"out": str(out), "output_sha256": report["output_sha256"],
                      "pending": chk["pending_source_待补文献_count"], "infl_in_decision": chk["inflammation_refs_in_decision_view"],
                      "unverified_n": len(chk["unverified_occurrences"]), "code_checks": code_chk,
                      "flags": {k: flags[k] for k in ("crp", "pct", "il6")}}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

