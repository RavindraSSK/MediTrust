"""Verify the shipped model card and the API's treatment of its boundaries."""

import json
import math
import unittest
from pathlib import Path

from app.risk import risk_level_from_probability

CARD = Path(__file__).resolve().parents[2] / "ml" / "models" / "model_metadata.json"


class ModelCardContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.card = json.loads(CARD.read_text(encoding="utf-8"))
        cls.thresholds = cls.card["thresholds"]
        cls.low = cls.thresholds["rule_out"]
        cls.high = cls.thresholds["rule_in"]

    def test_label_direction(self):
        self.assertTrue(self.card["label_definition"].startswith("1 = angiographic coronary artery disease"))

    def test_ordered_cutoffs(self):
        self.assertTrue(0 < self.low < self.high < 1)

    def test_rule_out_sensitivity(self):
        stats = self.thresholds["rule_out_metrics"]
        self.assertEqual(stats["threshold"], self.low)
        observed = stats["tp"] / (stats["tp"] + stats["fn"])
        self.assertAlmostEqual(observed, stats["sensitivity"])
        self.assertGreaterEqual(observed, self.thresholds["min_sensitivity"])

    def test_rule_in_specificity(self):
        stats = self.thresholds["rule_in_metrics"]
        self.assertEqual(stats["threshold"], self.high)
        observed = stats["tn"] / (stats["tn"] + stats["fp"])
        self.assertAlmostEqual(observed, stats["specificity"])
        self.assertGreaterEqual(observed, self.thresholds["min_specificity"])

    def test_bands_at_and_around_cutoffs(self):
        for cutoff, below, at in [(self.low, "Low", "Medium"), (self.high, "Medium", "High")]:
            for score, expected in [
                (math.nextafter(cutoff, 0.0), below),
                (cutoff, at),
                (math.nextafter(cutoff, 1.0), at),
            ]:
                with self.subTest(score=score):
                    level, _ = risk_level_from_probability(score, (self.low, self.high))
                    self.assertEqual(level, expected)
