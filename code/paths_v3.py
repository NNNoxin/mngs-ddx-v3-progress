"""DDx v3 路径：不覆盖 v2；新产物只写入 DDx_v3_优化/。"""
from __future__ import annotations
from pathlib import Path

V3_ROOT = Path(__file__).resolve().parents[1]
V2_ROOT = V3_ROOT.parent / "DDx_v2_实验"
V2_CODE = V2_ROOT / "code"
V2_RESULTS = V2_ROOT / "results"
V2_BADCASE = V2_ROOT / "badcase_v2"
V2_RAW = V2_ROOT / "raw_llm"

TAKEOVER = Path("/workspace/mngs-takeover")
MNGS1200 = TAKEOVER / "mac_inputs2" / "mngs1200"
LABELS = MNGS1200 / "sample_results_de_20250720.tsv"
TRAIN_SPLIT = MNGS1200 / "split_train.tsv"
TEST_SPLIT = MNGS1200 / "split_test.tsv"  # 只作存在性记录，本批评测绝不读取其用例做新指标
CANDIDATES = MNGS1200 / "candidates.parquet"
SPECIES = TAKEOVER / "mac_inputs" / "species_names.tsv"

CONFIG = V3_ROOT / "config"
RESULTS = V3_ROOT / "results"
EVAL_DIR = RESULTS / "eval_oof"
GATE_DIR = RESULTS / "fact_gate"
SKEL_DIR = RESULTS / "skeleton"
REPLAY_DIR = RESULTS / "replay_approx"

TERMINOLOGY = CONFIG / "terminology.json"
DEFINITIONS = CONFIG / "definitions.json"

PHASE1_E1_FOLD0 = V2_RESULTS / "phase1" / "e1_preds_fold0.json"
PHASE1_E1_FOLD1 = V2_RESULTS / "phase1" / "e1_preds_fold1.json"
NOTES_POOL80 = V2_RESULTS / "phase2" / "notes_final.json"
NOTES_ACCEPTED11 = V2_RESULTS / "notes_for_test.json"
NOTES_ENRICHED = V2_RESULTS / "phase1" / "notes_enriched.json"
ANALYSIS_JSON = V2_BADCASE / "analysis.json"
ALIASES_JSON = V2_ROOT / "artifacts" / "aliases.json"

MTBC_CN = "结核分枝杆菌复合群"
MTBC_CN_MEMBERS = {
    "结核分枝杆菌", "坎那分枝杆菌", "羚羊分枝杆菌", "牛分枝杆菌", "非洲分枝杆菌",
    "田鼠分枝杆菌", "卷鼠分枝杆菌", "山羊分枝杆菌", "结核分枝杆菌复合群",
}
MTBC_LAT = {
    "Mycobacterium_tuberculosis", "Mycobacterium_canettii", "Mycobacterium_bovis",
    "Mycobacterium_africanum", "Mycobacterium_microti", "Mycobacterium_orygis",
    "Mycobacterium_pinnipedii", "Mycobacterium_caprae", "Mycobacterium_mungi",
    "Mycobacterium_suricattae",
}
