#!/usr/bin/env bash
# 自检：22 项。1—4 为环境/基础项（第 2 项依赖 config 里的 src_dir/draft_dir 存在，
# 本机若非沙箱环境会红，属预期，不算工具故障）；5—15 为能力项，必须全绿再开工。
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$HERE")"
cd "$ROOT"
FAIL=0

# v8.4 解释器探测：优先带 python-docx 的那个（build.py 出 docx 要用）
PY=""; PY_FB=""
CANDS=("python3.13" "python3.12" "python3.11" "python3.10" "python3" "python" "/e/Python314/python.exe" "E:/Python314/python.exe")
for cand in "${CANDS[@]}"; do
  command -v "$cand" >/dev/null 2>&1 || continue
  [ -z "$PY_FB" ] && PY_FB="$cand"
  if "$cand" -c "import docx" >/dev/null 2>&1; then PY="$cand"; break; fi
done
[ -z "$PY" ] && PY="$PY_FB"
if [ -z "$PY" ]; then
  echo "没有可用的 Python 解释器"; exit 1
fi
echo "== 0. 解释器"
echo "  使用：$PY（$("$PY" -c 'import sys;print(sys.version.split()[0])')）"
[ "$PY" != "$PY_FB" ] || echo "  ! 没有找到带 python-docx 的解释器，build.py 出 docx 会失败"

echo "== 1. Python 与依赖"
"$PY" -c "import sys;assert sys.version_info>=(3,8);print('  python',sys.version.split()[0])" || FAIL=1
"$PY" -c "import docx;print('  python-docx',docx.__version__ if hasattr(docx,'__version__') else 'ok')" 2>/dev/null || { echo "  ! 缺 python-docx：pip install python-docx"; FAIL=1; }

echo "== 2. 配置"
"$PY" - <<'PY'
import json,sys,os
c=json.load(open('config.json',encoding='utf-8'))
need=['book','kb_id','src_dir','draft_dir','out_dir','min_han']
miss=[k for k in need if k not in c]
if miss: print('  ! 缺少字段：',miss); sys.exit(1)
print('  书名：%s' % c['book'])
print('  知识库：%s' % c['kb_id'])
print('  原稿目录：%s %s' % (c['src_dir'], '存在' if os.path.isdir(c['src_dir']) else '不存在!'))
print('  草稿目录：%s %s' % (c['draft_dir'], '存在' if os.path.isdir(c['draft_dir']) else '不存在!'))
print('  下限：%s 汉字' % c['min_han'])
sys.exit(0 if os.path.isdir(c['src_dir']) else 1)
PY
[ $? -ne 0 ] && FAIL=1

echo "== 3. count.py 判定能力"
"$PY" - <<'PY'
import subprocess,sys,os,tempfile
ok_text = "第1章 试验\n\n" + ("他数了三遍，数出来的数是一样的，一个也没有漏。\n\n"*180)
bad_text = "第1章 试验\n\n（他站着。）\n\n（他等着。）\n"
d=tempfile.mkdtemp()
p1=os.path.join(d,'ch900.md'); p2=os.path.join(d,'ch901.md')
open(p1,'w',encoding='utf-8').write(ok_text)
open(p2,'w',encoding='utf-8').write(bad_text)
r1=subprocess.run([sys.executable,'tools/count.py',p1,'--quiet'],capture_output=True,text=True)
r2=subprocess.run([sys.executable,'tools/count.py',p2,'--quiet'],capture_output=True,text=True)
print('  合格样稿 →', 'PASS' if r1.returncode==0 else 'FAIL（工具判定异常）')
print('  不合格样稿 →', 'PASS（工具漏判）' if r2.returncode==0 else 'FAIL 正确')
sys.exit(0 if r1.returncode==0 and r2.returncode!=0 else 1)
PY
[ $? -ne 0 ] && FAIL=1

echo "== 4. extract.py 取章"
"$PY" - <<'PY'
import subprocess,sys
r=subprocess.run([sys.executable,'tools/extract.py','--scan'],capture_output=True,text=True)
lines=[l for l in r.stdout.splitlines() if l.strip()]
if lines:
    print('  可识别章节：%d 章（例：%s）' % (len(lines), lines[0].strip()[:40]))
    sys.exit(0)
print('  ! 原稿目录里没有识别到章标题（需 # 第 N 章 或 第N章）')
sys.exit(1)
PY
[ $? -ne 0 ] && FAIL=1

echo "== 5. style.py 风格红线判定能力"
"$PY" - <<'PY'
import subprocess,sys,os,tempfile
# 好稿：段落 45 字以上、句子 20 字上下、含长句
good_para = ("他站在案边把册翻开翻到补名那一页，这一页写满了四十一格，四十一格是三天补的，他用指头一格一格点过去，点完把册角压回砚底下压得跟昨夜一样平。")
good = "第1章 试验\n\n" + (good_para + "\n\n") * 48
# 电报体：一句一段、句长 5 字左右、模板词密集
bad = "第1章 试验\n\n" + ("（他站着。）\n\n" if False else "他站着。\n\n他数。\n\n三样。\n\n他记下。\n\n因为。\n\n") * 260
d=tempfile.mkdtemp()
p1=os.path.join(d,'ch902.md'); p2=os.path.join(d,'ch903.md')
open(p1,'w',encoding='utf-8').write(good)
open(p2,'w',encoding='utf-8').write(bad)
r1=subprocess.run([sys.executable,'tools/style.py',p1],capture_output=True,text=True)
r2=subprocess.run([sys.executable,'tools/style.py',p2],capture_output=True,text=True)
print('  铺写样稿 →', 'PASS' if r1.returncode==0 else 'FAIL（工具误判：' + r1.stdout.strip().splitlines()[-1] + '）')
print('  电报体样稿 →', 'PASS（工具漏判）' if r2.returncode==0 else 'FAIL 正确')
sys.exit(0 if r1.returncode==0 and r2.returncode!=0 else 1)
PY
[ $? -ne 0 ] && FAIL=1

echo "== 6. gate.py 质量门判定能力（HARD 抓硬伤 / SOFT 抓节奏与套用）"
"$PY" - <<'PY'
import subprocess,sys,os,tempfile
d=tempfile.mkdtemp()
A="他把那页纸摊在案上，用镇纸压住两个角，又从怀里取出那锭墨，墨底下的印在灯下显出两指宽的边，这一点边比纸上的字更让他心里有数。"
B="风从门缝里进来，灯焰歪了一下又直起来，他把手按在纸上，纸角没有再动，案面的灰上留下一道浅浅的指痕。"
C="他数了三遍，数出来的数一样。"
D="灯不摇。"
seg=[A+C, B+D, A+D, B+C]
good="第900章 试验\n\n"+"\n\n".join("　　"+seg[i%4] for i in range(52))
tel="第901章 试验\n\n"+"\n\n".join("　　（他站着。）" for _ in range(300))
unit="　　他数了一遍，数完把数记在纸上，这一样就进账了；他又数第二遍，第二遍的数与第一遍一样，他把笔搁下；他把笔尖朝里搁好，灯焰直着，油面平着，他没有再动。"
ai="第902章 试验\n\n"+"\n\n".join(unit for _ in range(48))
p1=os.path.join(d,'ch900.md');p2=os.path.join(d,'ch901.md');p3=os.path.join(d,'ch902.md')
for p,txt in ((p1,good),(p2,tel),(p3,ai)):
    open(p,'w',encoding='utf-8').write(txt)
r1=subprocess.run([sys.executable,'tools/gate.py',p1,'--quiet'],capture_output=True,text=True)
r2=subprocess.run([sys.executable,'tools/gate.py',p2,'--quiet'],capture_output=True,text=True)
r3=subprocess.run([sys.executable,'tools/gate.py',p3],capture_output=True,text=True)
print('  铺写样稿 →', 'PASS' if r1.returncode==0 else 'FAIL（误判）')
print('  电报体样稿 →', 'PASS（漏判）' if r2.returncode==0 else 'FAIL 正确')
ok3 = (r3.returncode==0 and 'WARN' in r3.stdout and ('CV' in r3.stdout or '单调' in r3.stdout or '模板' in r3.stdout))
print('  AI 腔样稿（句长均匀）→', 'WARN 正确' if ok3 else 'FAIL（未识别节奏问题）')
sys.exit(0 if r1.returncode==0 and r2.returncode!=0 and ok3 else 1)
PY
[ $? -ne 0 ] && FAIL=1

echo "== 7. deslop.py AI 指纹判定能力"
"$PY" - <<'PY'
import subprocess,sys,os,tempfile
d=tempfile.mkdtemp()
# 干净稿：句长起伏、无指纹词
A="他把那页纸摊在案上，用镇纸压住两个角，又从怀里取出那锭墨，墨底下的印在灯下显出两指宽的边，这一点边比纸上的字更让他心里有数。"
B="风从门缝里进来，灯焰歪了一下又直起来，他把手按在纸上，纸角没有再动。"
clean="第950章 试验\n\n"+"\n\n".join("　　"+(A+B if i%2 else B+A) for i in range(52))
# 脏稿：堆 A 级词 + 本书指纹密集
bad_unit="　　他数了一遍，数完把数记下；嘴角勾起，眼中闪过一丝笑意，心中暗道这一样要记；他数第二遍，一遍两遍，数进栏里。"
slop="第951章 试验\n\n"+"\n\n".join(bad_unit for _ in range(50))
p1=os.path.join(d,'ch950.md');p2=os.path.join(d,'ch951.md')
open(p1,'w',encoding='utf-8').write(clean); open(p2,'w',encoding='utf-8').write(slop)
r1=subprocess.run([sys.executable,'tools/deslop.py',p1],capture_output=True,text=True)
r2=subprocess.run([sys.executable,'tools/deslop.py',p2],capture_output=True,text=True)
ok1=r1.returncode==0
ok2=r2.returncode!=0 and ('A级' in r2.stdout or '指纹分' in r2.stdout)
print('  干净样稿 →', 'PASS' if ok1 else 'FAIL（误判）')
print('  指纹样稿 →', 'WARN 正确' if ok2 else 'FAIL（漏判）')
sys.exit(0 if ok1 and ok2 else 1)
PY
[ $? -ne 0 ] && FAIL=1

echo "== 8. voice.py 声纹判定能力"
"$PY" - <<'PY'
import subprocess,sys,os,tempfile
d=tempfile.mkdtemp()
# 有起伏的对白：长短不一、标签多样
good="第960章 试验\n\n" + "\n\n".join([
 "　　"+("他说，账上没有这一行，我数了三遍，三遍都是一个数。" if i%4==0 else
        "那人说，你数错了。" if i%4==1 else
        "他说，我数了三十七年，头一回见这样的册子，纸是湿的，字也是湿的。" if i%4==2 else
        "那人问，湿的册子，你打算怎么办。") for i in range(40)])
# 全部同长的纸片人对白
flat="第961章 试验\n\n" + "\n\n".join("　　他说，好。" for _ in range(40))
p1=os.path.join(d,'ch960.md');p2=os.path.join(d,'ch961.md')
open(p1,'w',encoding='utf-8').write(good); open(p2,'w',encoding='utf-8').write(flat)
r1=subprocess.run([sys.executable,'tools/voice.py',p1,'--strict'],capture_output=True,text=True)
r2=subprocess.run([sys.executable,'tools/voice.py',p2,'--strict'],capture_output=True,text=True)
ok1=(r1.returncode==0)
ok2=(r2.returncode!=0)
print('  有声纹样稿 →', 'PASS' if ok1 else 'FAIL（误判）')
print('  纸片人样稿 →', 'WARN 正确' if ok2 else 'FAIL（漏判）')
sys.exit(0 if ok1 and ok2 else 1)
PY
[ $? -ne 0 ] && FAIL=1

echo "== 9. brief.py 情报卡（v5.9 能力自测）"
"$PY" - <<'PY'
import subprocess,sys,os,tempfile,json
d=tempfile.mkdtemp()
# 临时造一个只有第 342 章的原稿 + 指向它的临时 config（不依赖沙箱真实目录）
open(os.path.join(d,'src.md'),'w',encoding='utf-8').write(
  '# 第342章 试\n\n（他数火头。）（一处。）（两处。）\n\n（他数了三十三遍。）（三十三个。）\n')
cfg={'src_dir':d,'draft_dir':d,'chapter_prefix':'ch','min_han':3000}
cpath=os.path.join(d,'cfg.json'); json.dump(cfg,open(cpath,'w',encoding='utf-8'))
code=('import sys,json;sys.path.insert(0,"tools");'
      'import brief;brief.cfg=lambda:json.load(open(%r,encoding="utf-8"));'
      'md=brief.build_brief(342);print(md)'%cpath)
r=subprocess.run([sys.executable,'-c',code],capture_output=True,text=True)
ok=('数字清单' in r.stdout and '事实清单' in r.stdout and '三十三' in r.stdout)
print('  情报卡生成（数字带出处）→', 'PASS' if ok else 'FAIL '+r.stdout[-120:]+r.stderr[-120:])
sys.exit(0 if ok else 1)
PY
[ $? -ne 0 ] && FAIL=1

echo "== 10. deliver.py 交付说明（v5.9）"
"$PY" tools/deliver.py --help >/dev/null 2>&1 && echo "  PASS（可加载）" || { echo "  FAIL"; FAIL=1; }

echo "== 11. earcheck.py 耳校（v5.9 能力自测）"
"$PY" - <<'PY'
import sys,os,tempfile,json
sys.path.insert(0,'tools'); import earcheck as E
good=['他站在案边把册翻开，一页一页数过去，数到三十三那页才停手，把册角压回砚底下。']
bad=['他站着。','他等着。','他数着。','他看着。']
lp,run=E.check(good); lp2,run2=E.check(bad)
print('  长句稿 →', 'PASS' if not lp and not run else 'FAIL（误判）')
print('  碎句稿 →', 'PASS' if len(run2)>=1 else 'FAIL（漏判）')
sys.exit(0 if (not lp and not run and len(run2)>=1) else 1)
PY
[ $? -ne 0 ] && FAIL=1

echo "== 12. semidup.py 语义重复（含跨章真比对回归）"
"$PY" - <<'PY'
import sys;sys.path.insert(0,'tools');import semidup as S
A='他数了三遍，数出来的数是一样的，一共三十三个，一个也不差。'
B='他数了三遍，数出来的数是一样的，一共三十三个，一个也没差。'
X='窗纸被风顶起一角，又落回去，案上的灰动了一动。'
inside=S.pairs([(24,A),(24,X),(24,B)])
cross=S.pairs([(24,A)],cross=[(24,B)])
ok_in=any(r[0] for r in inside)
# 回归：跨章必须真的拿本章句 vs 前章句（修复前 cross 被忽略，结果为空）
ok_cross=len(cross)>0 and all(r[3]==A and r[4]==B for r in cross)
print('  章内重复 →', 'PASS' if ok_in else 'FAIL')
print('  跨章真比对 →', 'PASS' if ok_cross else 'FAIL（cross 未生效或 s1/s2 颠倒）')
sys.exit(0 if ok_in and ok_cross else 1)
PY
[ $? -ne 0 ] && FAIL=1

echo "== 13. skills.py 触发体检（v5.9）"
"$PY" tools/skills.py --only 蜀山润色 >/dev/null 2>&1; rc=$?
"$PY" tools/skills.py --help >/dev/null 2>&1; rc2=$?
[ $rc2 -eq 0 ] && echo "  PASS（可加载，无匹配目录时返回 $rc 属正常）" || { echo "  FAIL"; FAIL=1; }

echo "== 14. skillintake.py 接入评估（v5.9）"
"$PY" tools/skillintake.py --help >/dev/null 2>&1 && echo "  PASS（可加载）" || { echo "  FAIL"; FAIL=1; }

echo "== 15. skillmount.sh 可执行"
[ -x tools/skillmount.sh ] && echo "  PASS" || { echo "  FAIL：不可执行"; FAIL=1; }

echo "== 16. brief.py 场景骨架单（v6.3）"
"$PY" - <<'PYEOF'
import json, os, subprocess, sys, shutil
c = json.load(open('config.json', encoding='utf-8'))
dd, sd = c.get('draft_dir') or '', c.get('src_dir') or ''
os.makedirs(sd or '.', exist_ok=True); os.makedirs(dd or '.', exist_ok=True)
chs = sorted([f for f in os.listdir(dd) if f.startswith('ch') and f.endswith('.md')],
             key=lambda f: int(f[2:-3])) if os.path.isdir(dd) else []
tmp = []
if chs:
    n = chs[-1][2:-3]
else:
    n = '910'
    a = os.path.join(sd, 'selftest-第910章.md'); b = os.path.join(dd, 'ch910.md')
    shutil.copy('tools/fixtures/src_910.md', a); shutil.copy('tools/fixtures/ch910.md', b)
    tmp = [a, b]
out = subprocess.run([sys.executable, 'tools/brief.py', n], capture_output=True, text=True).stdout
ok = '场景骨架单' in out and '扩写量分配' in out
for x in tmp:
    if os.path.exists(x): os.remove(x)
print('  %s（第 %s 章%s）' % ('PASS' if ok else 'FAIL：第七/八节未输出', n,
      '，用 fixture 临时跑' if tmp else ''))
sys.exit(0 if ok else 1)
PYEOF
[ $? -ne 0 ] && FAIL=1

echo "== 17. firstpass.py 首稿体检（v6.3）"
"$PY" - <<'PYEOF'
import json, os, subprocess, sys, shutil
c = json.load(open('config.json', encoding='utf-8'))
dd, sd = c.get('draft_dir') or '', c.get('src_dir') or ''
os.makedirs(sd or '.', exist_ok=True); os.makedirs(dd or '.', exist_ok=True)
chs = sorted([f for f in os.listdir(dd) if f.startswith('ch') and f.endswith('.md')],
             key=lambda f: int(f[2:-3])) if os.path.isdir(dd) else []
tmp = []
if chs:
    n = chs[-1][2:-3]
else:
    n = '910'
    a = os.path.join(sd, 'selftest-第910章.md'); b = os.path.join(dd, 'ch910.md')
    shutil.copy('tools/fixtures/src_910.md', a); shutil.copy('tools/fixtures/ch910.md', b)
    tmp = [a, b]
r = subprocess.run([sys.executable, 'tools/firstpass.py', n], capture_output=True, text=True)
ok = '平行垫段' in r.stdout and '句长' in r.stdout
for x in tmp:
    if os.path.exists(x): os.remove(x)
print('  %s（第 %s 章，退出码 %d 属正常%s）' % ('PASS' if ok else 'FAIL：输出缺字段', n,
      r.returncode, '，用 fixture 临时跑' if tmp else ''))
sys.exit(0 if ok else 1)
PYEOF
[ $? -ne 0 ] && FAIL=1

echo "== 18. profile.py 分类配置（v7.0）"
"$PY" tools/profile.py check >/dev/null 2>&1 && echo "  PASS（config.json 与分类同步）" || { echo "  FAIL：根配置与 profiles/ 不同步，跑 "$PY" tools/profile.py use <分类>"; FAIL=1; }

echo "== 19. pack.py 打包冒烟（v7.5）"
"$PY" - <<'PYEOF'
import os, subprocess, sys, tempfile
d = tempfile.mkdtemp()
r = subprocess.run([sys.executable, 'tools/pack.py', '--out-dir', d, '--date', '20260101'], capture_output=True, text=True)
zips = [f for f in os.listdir(d) if f.endswith('.zip')]
ok = r.returncode == 0 and len(zips) == 1 and os.path.getsize(os.path.join(d, zips[0])) > 10000
if ok:
    os.remove(os.path.join(d, zips[0]))
os.rmdir(d)
print('  %s（%s）' % ('PASS' if ok else 'FAIL：' + (r.stderr or '无输出')[:60], zips[0] if zips else '未生成'))
sys.exit(0 if ok else 1)
PYEOF
[ $? -ne 0 ] && FAIL=1

echo "== 20. stats.py 批量分析（v7.8）"
"$PY" - <<'PYEOF'
import json, os, subprocess, sys, shutil
c = json.load(open('config.json', encoding='utf-8'))
dd, sd = c.get('draft_dir') or '', c.get('src_dir') or ''
os.makedirs(sd or '.', exist_ok=True); os.makedirs(dd or '.', exist_ok=True)
a = os.path.join(sd, 'selftest-第910章.md')
b = os.path.join(dd, 'ch910.md')
shutil.copy('tools/fixtures/src_910.md', a)
shutil.copy('tools/fixtures/ch910.md', b)
r = subprocess.run([sys.executable, 'tools/stats.py', '--start', '910', '--end', '910'],
                   capture_output=True, text=True)
ok = '批量统计' in r.stdout and '钩子分布' in r.stdout
for x in (a, b):
    if os.path.exists(x): os.remove(x)
print('  %s' % ('PASS' if ok else 'FAIL：' + (r.stderr or '输出缺字段')[:60]))
sys.exit(0 if ok else 1)
PYEOF
[ $? -ne 0 ] && FAIL=1

echo "== 21. stats.py 跨批对比（v8.0）"
"$PY" - <<'PYEOF'
import json, os, subprocess, sys, shutil
c = json.load(open('config.json', encoding='utf-8'))
dd, sd = c.get('draft_dir') or '', c.get('src_dir') or ''
os.makedirs(sd or '.', exist_ok=True); os.makedirs(dd or '.', exist_ok=True)
a = os.path.join(sd, 'selftest-第910章.md'); b = os.path.join(dd, 'ch910.md')
shutil.copy('tools/fixtures/src_910.md', a); shutil.copy('tools/fixtures/ch910.md', b)
r = subprocess.run([sys.executable, 'tools/stats.py', '--start', '910', '--end', '910',
                    '--prev-start', '910', '--prev-end', '910'], capture_output=True, text=True)
ok = '跨批对比' in r.stdout and '句长中位' in r.stdout
for x in (a, b):
    if os.path.exists(x): os.remove(x)
print('  %s' % ('PASS' if ok else 'FAIL：' + (r.stderr or '输出缺字段')[:60]))
sys.exit(0 if ok else 1)
PYEOF
[ $? -ne 0 ] && FAIL=1

echo "== 22. materials.py 素材卡（v8.3）"
"$PY" - <<'PYEOF'
import json, os, subprocess, sys, shutil
c = json.load(open('config.json', encoding='utf-8'))
dd, sd = c.get('draft_dir') or '', c.get('src_dir') or ''
os.makedirs(sd or '.', exist_ok=True); os.makedirs(dd or '.', exist_ok=True)
a = os.path.join(sd, 'selftest-第910章.md')
shutil.copy('tools/fixtures/src_910.md', a)
r = subprocess.run([sys.executable, 'tools/materials.py', '910'], capture_output=True, text=True)
ok = '素材卡' in r.stdout and '前文怎么写同一个物件' in r.stdout
if os.path.exists(a): os.remove(a)
print('  %s' % ('PASS' if ok else 'FAIL：' + (r.stderr or '输出缺字段')[:60]))
sys.exit(0 if ok else 1)
PYEOF
[ $? -ne 0 ] && FAIL=1

echo
echo "== 23. golden.py 金标自检（v8.4）"
"$PY" tools/golden.py > /tmp/golden_selftest.out 2>&1
if [ $? -eq 0 ] && grep -q "结论：PASS" /tmp/golden_selftest.out; then
  echo "  PASS"
else
  echo "  FAIL：$(tail -2 /tmp/golden_selftest.out | tr '\n' ' ' | cut -c1-70)"
  FAIL=1
fi
rm -f /tmp/golden_selftest.out

if [ $FAIL -eq 0 ]; then
  echo "全部通过，可以开工。"
else
  echo "有红项，先修再开工。"
fi
exit $FAIL
