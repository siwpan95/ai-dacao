#!/usr/bin/env python3
"""抓取公版中文小说正文（2026-12-06，目标域语料管道）。

为什么用 xuges.com：`guji_puller` 已证明该站可达（维基文库在本网络被重置）；
`gdwx/`（古典文学）下的作品全部公版：聊斋志异（志怪）、封神演义（神魔）、西游记。
**不碰 `wuxia/`（金庸/古龙有版权）。**

正文提取规则（实测单章）：页面 GBK 编码，去掉 script/style/标签后，
跳过「站名/栏目/上页/下页」等导航行，第一个非导航行是章节名，其后是正文段落。

纪律：
- 限速 0.8s/请求（礼貌抓取），断点续抓（文件已存在即跳过）；
- 只落纯文本 + manifest，正文文件 gitignore（可重抓）；
- 每条记录 source_url，便于追溯与删改。

    python tools/crawl_corpus.py --book lzzy --limit 512
"""
from __future__ import annotations

import argparse, json, re, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

UA = {"User-Agent": "Mozilla/5.0 (compatible; corpus-builder/1.0)"}
BOOKS = {
    "lzzy": ("gdwx/lzzy", "聊斋志异"),   # 志怪（目标域最近）
    "fsyy": ("gdwx/xs/sm/fsyy", "封神演义"),  # 神魔
    "xyj": ("gdwx/xyj", "西游记"),       # 神魔
}
NAV = {"虚阁网", "古典文学", "聊斋志异", "封神演义", "西游记", "上页", "下页", "目录",
       "回目录", "上一页", "下一页", "&gt;", ">", "返回"}


def _cjk_ratio(text: str) -> float:
    if not text:
        return 0.0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    return cjk / len(text)


def decode_any(raw: bytes) -> str:
    """站点页面声明 gb2312（实测 001/003/005 都是），且个别页的 GBK 字节恰好构成合法
    UTF-8 序列——单纯按中文占比择优会选错（001 就曾被解成乱码）。
    因此**优先信 meta charset 声明**，gb2312/gbk 一律用 gb18030（其超集）解。"""
    match = re.search(rb'charset=["\']?([\w-]+)', raw[:2048], re.I)
    declared = match.group(1).decode("ascii", errors="ignore").lower() if match else ""
    if declared in ("gb2312", "gbk", "gb18030"):
        try:
            return raw.decode("gb18030")
        except UnicodeDecodeError:
            pass
    if declared in ("utf-8", "utf8"):
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            pass
    for enc in ("gb18030", "utf-8"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def fetch(url: str, retries: int = 2) -> str:
    for attempt in range(retries + 1):
        try:
            raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25).read()
            return decode_any(raw)
        except Exception as exc:
            if attempt >= retries:
                raise
            time.sleep(1.5 * (attempt + 1))
    return ""


def chapter_links(index_html: str, base: str) -> list[tuple[str, str]]:
    out = []
    for href, title in re.findall(r'href=["\']([^"\']+\.htm)["\'][^>]*>([^<]{2,40})<', index_html):
        name = title.strip()
        if not name or name in NAV or len(name) > 30:
            continue
        out.append((href if href.startswith("http") else f"{base}/{href.lstrip('./')}", name))
    # 去重保序
    seen, uniq = set(), []
    for url, name in out:
        if url in seen:
            continue
        seen.add(url)
        uniq.append((url, name))
    return uniq


def extract_body(html: str) -> tuple[str, str]:
    txt = re.sub(r"<script.*?</script>|<style.*?</style>", "", html, flags=re.S | re.I)
    txt = re.sub(r"<br\s*/?>|</p>", "\n", txt, flags=re.I)
    txt = re.sub(r"<[^>]+>", "\n", txt)
    lines = [l.strip() for l in txt.splitlines() if l.strip() and l.strip() not in NAV]
    if not lines:
        return "", ""
    title = lines[0][:40]
    body = [l for l in lines[1:] if len(l) >= 15 and "虚阁网" not in l and "www." not in l]
    return title, "\n".join(body)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--book", default="lzzy", choices=sorted(BOOKS))
    ap.add_argument("--limit", type=int, default=9999)
    ap.add_argument("--delay", type=float, default=0.8)
    args = ap.parse_args()

    rel, cn = BOOKS[args.book]
    base = f"https://www.xuges.com/{rel}"
    out_dir = ROOT / "data" / "corpus" / args.book
    out_dir.mkdir(parents=True, exist_ok=True)

    index = fetch(f"{base}/index.htm")
    links = chapter_links(index, base)
    print(f"{cn}: {len(links)} 章 → {out_dir}")

    ok = skip = fail = 0
    manifest = []
    for index_no, (url, name) in enumerate(links[: args.limit], 1):
        target = out_dir / f"{index_no:03d}.txt"
        if target.is_file() and target.stat().st_size > 100:
            skip += 1
            manifest.append({"n": index_no, "name": name, "file": target.name, "url": url})
            continue
        try:
            html = fetch(url)
            title, body = extract_body(html)
            if len(body) < 80:
                fail += 1
                continue
            target.write_text(f"{title}\n\n{body}", encoding="utf-8")
            manifest.append({"n": index_no, "name": name, "file": target.name, "url": url,
                             "chars": len(body)})
            ok += 1
        except Exception as exc:
            fail += 1
            print(f"  章 {index_no} 失败：{type(exc).__name__}")
        if ok % 20 == 0 and ok:
            print(f"  ...已抓 {ok}（跳过 {skip}，失败 {fail}）")
        time.sleep(args.delay)

    (out_dir / "manifest.json").write_text(
        json.dumps({"book": args.book, "title": cn, "chapters": len(manifest),
                    "fetched": ok, "skipped": skip, "failed": fail,
                    "source": base, "license": "公版（作者逝世逾 50 年）",
                    "items": manifest},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"book": cn, "chapters": len(manifest), "fetched": ok,
                      "skipped": skip, "failed": fail}, ensure_ascii=False))
    return 0 if ok or skip else 1


if __name__ == "__main__":
    sys.exit(main())
