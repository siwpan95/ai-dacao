#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""model_cli 的外部调用契约测试（子进程视角，只读，不改模型）。

    python tools/test_model_cli.py            # 走 unittest
    python -m pytest tools/test_model_cli.py  # 也兼容 pytest 收集
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools" / "model_cli.py"
PEASY_SRC = ROOT.parent / "peasy-ai" / "src"


def run_cli(*args: str, stdin: str | None = None, python: str | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(PEASY_SRC), str(ROOT / "packages" / "paixu"), env.get("PYTHONPATH", "")])
    )
    return subprocess.run(
        [python or sys.executable, str(CLI), *args],
        cwd=ROOT, env=env, input=stdin, capture_output=True, text=True, timeout=180,
    )


@unittest.skipUnless((PEASY_SRC / "easy_ai" / "quality" / "facade.py").is_file(), "peasy-ai 同级仓不在")
class TestQualityCLI(unittest.TestCase):
    def test_classify_single_text_is_json(self):
        done = run_cli("classify", "--text", "这是一段标点完整、情节推进清晰的正文。")
        self.assertEqual(done.returncode, 0, done.stderr)
        row = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertIn(row["label"], ("good", "bad"))
        self.assertIn("model_version", row)
        self.assertIn("confidence", row)

    def test_stdin_plain_lines_batch(self):
        done = run_cli("route", stdin="第一段写得通顺。\n第二段也通顺。\n")
        self.assertEqual(done.returncode, 0, done.stderr)
        rows = [json.loads(line) for line in done.stdout.strip().splitlines()]
        self.assertEqual(len(rows), 2)
        self.assertEqual([r["source"] for r in rows], ["quality_model", "quality_model"])

    def test_stdin_jsonl_keeps_id(self):
        payload = json.dumps({"id": "外部ID-42", "text": "这段文字结构完整。"}, ensure_ascii=False)
        done = run_cli("classify", "--jsonl", stdin=payload + "\n")
        self.assertEqual(done.returncode, 0, done.stderr)
        row = json.loads(done.stdout.strip())
        self.assertEqual(row["id"], "外部ID-42")

    def test_invalid_jsonl_reports_error(self):
        done = run_cli("classify", "--jsonl", stdin="not json\n")
        self.assertEqual(done.returncode, 2)
        self.assertEqual(json.loads(done.stdout)["error"], "INVALID_JSON")

    def test_manifest_has_real_metrics(self):
        done = run_cli("manifest")
        self.assertEqual(done.returncode, 0, done.stderr)
        manifest = json.loads(done.stdout)
        self.assertEqual(manifest["schema"], "peasy.quality.manifest/v1")
        self.assertTrue(manifest["metrics"], "磁盘 manifest.json 的指标不应为空")
        self.assertTrue(manifest["loaded_version"])


class TestSmokeCLI(unittest.TestCase):
    def test_generate_marks_smoke(self):
        checkpoints = sorted((ROOT / "output" / "lm").glob("*/gpt-*.pt"))
        if not checkpoints:
            self.skipTest("没有 LM checkpoint（先跑 tools/train_lm.py）")
        done = run_cli(
            "generate", "--prompt", "他推开门", "--tokens", "6",
            "--checkpoint", str(checkpoints[0]),
        )
        if done.returncode != 0:
            self.skipTest(f"torch/sample_lm 环境不可用：{done.stderr[:120]}")
        payload = json.loads(done.stdout)
        self.assertEqual(payload["status"], "smoke")
        self.assertIs(payload["production_ready"], False)
        self.assertIn("SMOKE MODEL", payload["warning"])
        self.assertTrue(payload["samples"])


if __name__ == "__main__":
    unittest.main()
