#!/usr/bin/env bash
# pipeline.sh —— 一条命令跑完：预检 → 质量门 → 出件 → 上传 → 汇总
#
# 用法
#   bash tools/pipeline.sh --start 331 --end 332
#   bash tools/pipeline.sh --start 331 --end 332 --upload
#   bash tools/pipeline.sh --start 331 --end 332 --upload --strict
#   bash tools/pipeline.sh --start 331 --end 332 --skip-selftest
#
# 退出码：0 全部通过；1 预检失败；2 质量门失败；3 出件失败
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
cd "$ROOT" || exit 3

START=""; END=""; UPLOAD=""; STRICT=""; SKIP=""; TTS=""
while [ $# -gt 0 ]; do
  case "$1" in
    --start) START="$2"; shift 2;;
    --end) END="$2"; shift 2;;
    --upload) UPLOAD="--upload"; shift;;
    --strict) STRICT="--strict"; shift;;
    --skip-selftest) SKIP="1"; shift;;
    --tts) TTS="1"; shift;;
    *) echo "未知参数：$1"; exit 1;;
  esac
done
[ -z "$START" ] && { echo "用法：bash tools/pipeline.sh --start 331 --end 332 [--upload] [--strict]"; exit 1; }
[ -z "$END" ] && END="$START"

DRAFT=$(python3 -c "import json;print(json.load(open('config.json',encoding='utf-8'))['draft_dir'])")
PRE=$(python3 -c "import json;print(json.load(open('config.json',encoding='utf-8')).get('chapter_prefix','ch'))")
REP=$(python3 -c "import json;print(json.load(open('config.json',encoding='utf-8')).get('report_dir','/sandbox/workspace/reports'))")
mkdir -p "$REP"

echo "=============================================="
echo " 流水线 第${START}—${END}章"
echo " 草稿目录：$DRAFT"
echo " 报告目录：$REP"
echo "=============================================="

# ---------- 0 自检 ----------
if [ -z "$SKIP" ]; then
  echo
  echo "[0/4] 工具自检"
  if ! bash tools/selftest.sh >/tmp/selftest.log 2>&1; then
    echo "  自检有红项，先修（详见 /tmp/selftest.log），或加 --skip-selftest 跳过"; exit 1
  fi
  echo "  六项全绿"
fi

# ---------- 1 预检 ----------
echo
echo "[1/4] 预检：文件、标题、字数"
PRE_FAIL=0
for n in $(seq "$START" "$END"); do
  f="$DRAFT/${PRE}${n}.md"
  if [ ! -f "$f" ]; then echo "  ✗ 缺草稿 $f"; PRE_FAIL=1; continue; fi
  python3 - "$f" "$n" <<'PY' || PRE_FAIL=1
import sys,re
f,n=sys.argv[1],int(sys.argv[2])
t=open(f,encoding='utf-8').read()
first=[x.strip() for x in t.split('\n') if x.strip()][0]
h=len(re.findall(r'[\u4e00-\u9fff]',t))
bad=[]
if not re.match(r'^第\s*%d\s*章'%n, first): bad.append('标题不是“第%d章 …”'%n)
if h<3000: bad.append('汉字%d<3000'%h)
if '（' in t or '）' in t: bad.append('含全角括号')
if bad:
    print('  ✗ ch%d：%s'%(n,'；'.join(bad))); sys.exit(1)
print('  · ch%d 汉字%d 标题正常'%(n,h))
PY
done
if [ $PRE_FAIL -ne 0 ]; then echo "预检失败：先修上面几项再跑"; exit 1; fi

# ---------- 2 质量门 ----------
echo
echo "[2/4] 质量门（HARD+SOFT+跨章+保真）"
if [ "$START" = "$END" ]; then TAG="第${START}章"; else TAG="第${START}至${END}章"; fi
MD="$REP/gate-${TAG}.md"
JSON="$REP/gate-${TAG}.json"
if ! python3 tools/gate.py --start "$START" --end "$END" $STRICT --md "$MD" --json "$JSON"; then
  echo
  echo "质量门未通过：看 $MD 的逐章告警；HARD 项必须改，SOFT 项建议改"
  exit 2
fi

# ---------- 3 出件 ----------
echo
echo "[3/4] 出件"
if ! python3 tools/build.py --start "$START" --end "$END" $UPLOAD $STRICT; then
  echo "出件失败"; exit 3
fi

# ---------- 3.5 语音与章末（INFO，不阻断） ----------
if [ -n "$TTS" ]; then
  echo
  echo "[3.5] 朗读校对（TTS）"
  python3 - "$START" "$END" "$DRAFT" "$PRE" <<'PY'
import sys,os,shutil,subprocess
s,e,d,pre=int(sys.argv[1]),int(sys.argv[2]),sys.argv[3],sys.argv[4]
eng=None
for c in ('edge-tts','espeak-ng','espeak','say'):
    if shutil.which(c): eng=c; break
if not eng:
    print("  未检测到 TTS 引擎（edge-tts / espeak-ng / say），跳过"); sys.exit(0)
outdir=os.path.join("/sandbox/workspace","tts"); os.makedirs(outdir,exist_ok=True)
for n in range(s,e+1):
    f=os.path.join(d,'%s%d.md'%(pre,n))
    if not os.path.exists(f): continue
    txt=open(f,encoding='utf-8').read()
    tmp=os.path.join(outdir,'ch%d.txt'%n); open(tmp,'w',encoding='utf-8').write(txt)
    mp3=os.path.join(outdir,'ch%d.mp3'%n)
    try:
        if eng=='edge-tts':
            subprocess.run([eng,'-f',tmp,'--voice','zh-CN-YunxiNeural','--write-media',mp3],check=True)
        elif eng=='say':
            subprocess.run([eng,'-o',mp3,'-f',tmp],check=True)
        else:
            subprocess.run([eng,'-v','zh','-s','150','-w',mp3,'-f',tmp],check=True)
        print("  ch%d → %s"%(n,mp3))
    except Exception as ex:
        print("  ch%d 合成失败：%s"%(n,ex))
PY
fi

echo
echo "[3.6] 语音声纹（INFO）"
python3 tools/voice.py --start "$START" --end "$END" || true

# ---------- 4 汇总 ----------
echo
echo "[4/4] 汇总"
python3 - "$JSON" <<'PY'
import json,sys
d=json.load(open(sys.argv[1],encoding='utf-8'))
rows=d['rows']
hard=[r for r in rows if r.get('hard')]
warn=[r for r in rows if r.get('warn')]
print("  章数 %d；HARD 失败 %d；SOFT 告警 %d" % (len(rows),len(hard),len(warn)))
for r in rows:
    tag='FAIL' if r.get('hard') else ('WARN' if r.get('warn') else 'PASS')
    print("  ch%-4d %-4s 汉字%5d 句长%5.1f 段长%5.1f CV%.2f 分号%3d 模板%4.1f 指纹%5.1f" % (
        r['ch'],tag,r['n'],r['mean'],r['avg_p'],r['cv'],r['semi'],r['pat'],r.get('deslop',0)))
PY
echo
echo "  外检建议（可选，人工）：取本批最长一章贴朱雀检测，AI 率 >30% 回看该段指纹；判断依据见 docs/09 第八节"
echo "  报告：$MD"
echo "  JSON：$JSON"
echo "  完成。"
