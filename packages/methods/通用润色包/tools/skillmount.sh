#!/usr/bin/env bash
# skillmount.sh —— 外来 skill 一键挂载（v5.8）
# 用法：bash tools/skillmount.sh <zip 或 目录>
# 做三件事：解包 → 拷进 workspace/skills → 逐个 ima_skill_create 注册 → 体检
set -u
SRC="${1:-}"
DEST=/sandbox/workspace/skills
[ -z "$SRC" ] && { echo "用法: bash tools/skillmount.sh <zip|目录>"; exit 2; }
[ ! -e "$SRC" ] && { echo "找不到 $SRC"; exit 2; }
mkdir -p "$DEST"

TMP=""
if [ -d "$SRC" ]; then
  ROOT="$SRC"
else
  TMP=$(mktemp -d)
  unzip -q "$SRC" -d "$TMP" || { echo "解压失败"; exit 1; }
  ROOT="$TMP"
fi

n=0
while IFS= read -r f; do
  d=$(dirname "$f")
  b=$(basename "$d")
  # 顶层若多包了一层目录，取 SKILL.md 所在目录名作为技能目录
  rm -rf "$DEST/$b"
  cp -r "$d" "$DEST/$b"
  echo "→ 注册 $b"
  ima_skill_create -d "$DEST/$b" 2>&1 | tail -1
  n=$((n+1))
done < <(find "$ROOT" -name SKILL.md -not -path "*/node_modules/*")

[ -n "$TMP" ] && rm -rf "$TMP"
echo ""
echo "共处理 $n 个技能。下面是触发体检："
python3 "$(dirname "$0")/skills.py" --dir "$DEST"
