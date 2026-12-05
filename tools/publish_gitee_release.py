"""在 Gitee 上为一个 tag 创建 Release 并上传源码包附件。

为什么需要：`git push --tags` 只推标签，不会建 Release 页面，也不会带附件。
本仓 149MB 里 141MB 是作品内容，所以 Release 附件**只放源码包**
（由 `tools/make_source_release.py` 生成，约 4MB）。

凭据：从 `~/.git-credentials` 读取（格式 `https://user:token@gitee.com`），
不落盘、不打印明文。找不到时提示用 --token 或环境变量 GITEE_TOKEN。

用法：
    python tools/publish_gitee_release.py --tag v1.1.0 --dry-run
    python tools/publish_gitee_release.py --tag v1.1.0
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OWNER, REPO = "siwpan98", "ai-dacao"
API = f"https://gitee.com/api/v5/repos/{OWNER}/{REPO}"


def find_token() -> str | None:
    env = os.environ.get("GITEE_TOKEN")
    if env:
        return env.strip()
    cred = os.path.join(os.path.expanduser("~"), ".git-credentials")
    if os.path.isfile(cred):
        for line in open(cred, encoding="utf-8", errors="replace"):
            m = re.match(r"https://([^:]+):([^@]+)@gitee\.com", line.strip())
            if m:
                return m.group(2)
    return None


def release_body(tag: str) -> str:
    """从 CHANGELOG 提取该版本的正文；找不到就退化为一行标题。"""
    path = os.path.join(ROOT, "CHANGELOG.md")
    if not os.path.isfile(path):
        return f"{tag} 发布。"
    text = open(path, encoding="utf-8").read()
    ver = tag.lstrip("v")
    m = re.search(rf"^## \[{re.escape(ver)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.S | re.M)
    return m.group(1).strip() if m else f"{tag} 发布。"


def api(method: str, path: str, data: dict | None = None, token: str = "") -> dict:
    body = None
    headers = {"Content-Type": "application/json"}
    if data is not None:
        data = dict(data, access_token=token)
        body = json.dumps(data, ensure_ascii=False).encode()
    req = urllib.request.Request(f"{API}{path}", data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode() or "{}")


def upload_attachment(release_id: int, file_path: str, token: str) -> dict:
    boundary = uuid.uuid4().hex
    name = os.path.basename(file_path)
    with open(file_path, "rb") as f:
        content = f.read()
    parts = [
        f"--{boundary}",
        'Content-Disposition: form-data; name="access_token"', "", token,
        f"--{boundary}",
        f'Content-Disposition: form-data; name="file"; filename="{name}"',
        "Content-Type: application/zip", "", "",
    ]
    head = "\r\n".join(parts).encode()
    tail = f"\r\n--{boundary}--\r\n".encode()
    body = head + content + tail
    req = urllib.request.Request(
        f"{API}/releases/{release_id}/attach_files",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read().decode() or "{}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--name", default="")
    ap.add_argument("--asset", default="", help="附件路径；默认按 tag 找 dist/ai-dacao-src-<tag>.zip")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--token", default="")
    args = ap.parse_args()

    token = args.token or find_token()
    if not token and not args.dry_run:
        print("找不到 Gitee token（--token / GITEE_TOKEN / ~/.git-credentials）", file=sys.stderr)
        return 2

    asset = args.asset or os.path.join(ROOT, "dist", f"ai-dacao-src-{args.tag}.zip")
    body = release_body(args.tag)
    name = args.name or f"{args.tag} · 源码版（不含作品正文）"

    if args.dry_run:
        print("=" * 60)
        print(f"POST {API}/releases")
        print(f"  tag_name: {args.tag}")
        print(f"  name: {name}")
        print(f"  body: {len(body)} 字")
        print(f"  asset: {asset} ({os.path.getsize(asset)/1048576:.2f} MB)"
              if os.path.isfile(asset) else f"  asset 缺失：{asset}")
        print("-" * 60)
        print(body[:600] + ("…" if len(body) > 600 else ""))
        print("=" * 60)
        return 0

    if not os.path.isfile(asset):
        print(f"附件不存在：{asset}\n先跑 tools/make_source_release.py --tag {args.tag}", file=sys.stderr)
        return 2

    try:
        rel = api("POST", "/releases", {
            "tag_name": args.tag,
            "name": name,
            "body": body,
            "target_commitish": "master",
            "prerelease": False,
        }, token=token)
    except Exception as exc:  # noqa: BLE001
        print(f"创建 Release 失败：{exc}", file=sys.stderr)
        return 1

    rid = rel.get("id")
    print(f"Release 已创建：{rel.get('html_url') or rel.get('id')}")
    try:
        att = upload_attachment(rid, asset, token)
        print(f"附件已上传：{att.get('name') or att.get('browser_download_url') or att}")
    except Exception as exc:  # noqa: BLE001
        print(f"附件上传失败（Release 已建，可手工补传）：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
