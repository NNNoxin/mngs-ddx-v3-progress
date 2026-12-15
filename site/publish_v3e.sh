#!/usr/bin/env bash
# r3e 独立发布脚本：不调用 build_site.py（会读 DDx_v2_实验/ 下文件），改用 build_site_v3e.py，用量作为参数传入。
# 全程不打开 / 列 / stat DDx_v2_实验/（干跑里有审计钩子证明，见 publish_dryrun_check_v3e.py）。publish.sh、publish_v3.sh、build_site.py 均不改、不再运行。
# 用法：publish_v3e.sh "提交说明" <api_used> <api_cap> [extras.txt] [--dry-run-only]
#   extras.txt：每行一个相对 v3 目录的文件路径，原样（保留目录结构）复制进仓库一并提交；无此参数则只同步站点、code/、config/。
#   --dry-run-only：只做干跑验证（渲染到临时目录并对比），不重写 site/public、不提交、不推送。
set -euo pipefail
SITE="/workspace/mngs-takeover/new-chat/outputs/coco接管_20261210/DDx_v3_优化/site"
V3="$(dirname "$SITE")"
PY=/workspace/mngs-takeover/venv-mngs/bin/python
MSG="${1:?用法：publish_v3e.sh 提交说明 api_used api_cap [extras.txt] [--dry-run-only]}"
USED="${2:?缺 api_used}"
CAP="${3:?缺 api_cap}"
EXTRAS=""; DRYONLY=0
for a in "${@:4}"; do
  if [ "$a" = "--dry-run-only" ]; then DRYONLY=1; else EXTRAS="$a"; fi
done
[[ "$USED" =~ ^[0-9]+$ && "$CAP" =~ ^[0-9]+$ ]] || { echo "api_used/api_cap 必须是非负整数" >&2; exit 3; }
[ "$USED" -le "$CAP" ] || { echo "api_used 不能大于 api_cap" >&2; exit 3; }
NOTE="（累计用量取自交接文档 L9「2515/3600」，v3 各轮 0 调用；真跑前须孙米子本人确认）"
cd "$SITE"
# 1 干跑：渲染到临时目录，与「原 build_site.py + 垫片」逐字节对比，并与已发布副本对比；任何一项不过（或碰了 v2 目录）就退出
$PY -B publish_dryrun_check_v3e.py "$V3/results/entry_r3e/publish_dryrun_$(date +%Y%m%d_%H%M%S)" "$USED" "$CAP"
if [ "$DRYONLY" = 1 ]; then echo "DRY_RUN_ONLY_OK"; exit 0; fi
# 2 正式渲染到 site/public
$PY -B build_site_v3e.py --pub-dir "$SITE/public" --api-used "$USED" --api-cap "$CAP" --api-note "$NOTE"
cd repo
# 3 同步站点与代码快照（只新增/更新，仓库里不删除历史文件）
cp -r "$SITE/public/." .
mkdir -p code config site
cp "$V3"/code/*.py code/
cp "$V3"/config/*.json config/
cp "$SITE/build_site_v3e.py" "$SITE/build_site_v3e.diff" "$SITE/publish_v3e.sh" "$SITE/publish_dryrun_check_v3e.py" "$SITE/site_log.json" site/
if [ -n "$EXTRAS" ]; then
  while IFS= read -r f; do
    [ -z "$f" ] && continue
    case "$f" in *DDx_v2_实验*) echo "拒绝：extras 含 DDx_v2_实验 路径：$f" >&2; exit 3;; esac
    (cd "$V3" && cp --parents "$f" "$SITE/repo/")
  done < "$EXTRAS"
fi
if git diff --quiet && git diff --cached --quiet && [ -z "$(git status --porcelain)" ]; then
  echo "NO_CHANGE"; exit 0
fi
git add -A
git -c user.name="mNGS优化·项目分身" -c user.email="bot@local" commit -q -m "$MSG"
git -c credential.https://github.com.helper= -c credential.https://github.com.helper='!/usr/local/bin/gh auth git-credential' push -q origin main
git log --oneline -1
