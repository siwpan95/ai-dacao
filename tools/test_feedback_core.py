# -*- coding: utf-8 -*-
"""feedback 双入口一致性测试（2026-12-06 复核 2.1 修复的验收用例）。

核心断言：`role="bad"` 必须收**真负样本**（reject/negative/低分 audit），
绝不能把 accept/top 好样本标成 bad——那是 DPO 学反的直接来源。
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stack.services.feedback_core import label_of, select_feedback  # noqa: E402

ROWS = [
    {"id": "a1", "text": "好样本甲", "role": "accept", "p_good": 0.92},
    {"id": "a2", "text": "好样本乙", "role": "top", "p_good": 0.85},
    {"id": "a3", "text": "低分 accept", "role": "accept", "p_good": 0.60},
    {"id": "b1", "text": "坏样本甲", "role": "reject", "p_good": 0.12},
    {"id": "b2", "text": "坏样本乙", "role": "negative", "p_good": 0.05},
    {"id": "b3", "text": "高分 reject", "role": "reject", "p_good": 0.70},
    {"id": "c1", "text": "待复核低分", "role": "audit", "p_good": 0.30},
    {"id": "c2", "text": "待复核高分", "role": "audit", "p_good": 0.88},
]


class TestFeedbackCore(unittest.TestCase):
    def test_good_selection(self):
        picked = select_feedback(ROWS, role="good")
        self.assertEqual([r["id"] for r in picked], ["a1", "a2"])
        self.assertNotIn("a3", [r["id"] for r in picked], "p_good<0.8 的 accept 不得进 good")

    def test_bad_selection_is_real_negative(self):
        picked = select_feedback(ROWS, role="bad")
        ids = [r["id"] for r in picked]
        self.assertEqual(ids[0], "b2", "按 p_good 升序，最差在前")
        self.assertIn("b1", ids)
        self.assertIn("c1", ids, "低分 audit 可作负样本")
        # 关键：绝不允许好样本进 bad
        for bad_id in ("a1", "a2", "a3"):
            self.assertNotIn(bad_id, ids, f"{bad_id} 是 accept 系，不得进 bad")
        self.assertNotIn("c2", ids, "高分 audit 不得进 bad")

    def test_good_bad_disjoint(self):
        good = {r["id"] for r in select_feedback(ROWS, role="good")}
        bad = {r["id"] for r in select_feedback(ROWS, role="bad")}
        self.assertEqual(good & bad, set(), "good 与 bad 必须互斥")

    def test_role_bad_label_is_bad(self):
        self.assertEqual(label_of("bad"), "bad")
        self.assertEqual(label_of("good"), "good")

    def test_invalid_role_raises(self):
        with self.assertRaises(ValueError):
            select_feedback(ROWS, role="audit")
        with self.assertRaises(ValueError):
            label_of("bad2")

    def test_empty_pool_returns_empty(self):
        self.assertEqual(select_feedback([], role="bad"), [])
        empty_roles = [{"id": "x", "text": "t", "role": "accept", "p_good": 0.99}]
        self.assertEqual(select_feedback(empty_roles, role="bad"), [],
                         "只有好样本时 bad 必须为空，不能拿好的凑")


if __name__ == "__main__":
    unittest.main()
