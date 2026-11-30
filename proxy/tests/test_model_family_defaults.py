"""Built-in family thresholds: open-weight models trim late; mirrors tests/model-family-defaults.test.mjs."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from smarter_compact.settings import (  # noqa: E402
    DEFAULT_TRIM_AT_TOKENS, DEFAULT_TRIM_TO_TOKENS, MODEL_TRIM_AT_TOKENS, MODEL_TRIM_TO_TOKENS, Settings,
)


class ModelFamilyDefaults(unittest.TestCase):
    def setUp(self):
        self.settings = Settings.from_env({})

    def test_open_weight_families_trim_late(self):
        cases = {
            "qwen3-coder-next": 220000,
            "Qwen/Qwen3-Coder:480B": 220000,
            "qwen3-32b": 220000,
            "glm-4.6": 170000,
            "kimi-k2-instruct-0905": 220000,
            "deepseek/deepseek-chat-v3-2": 125000,
            "gpt-oss:120b": 125000,
            "llama3.3:70b": 125000,
            "mistral-small-3.2": 125000,
        }
        for model, tokens in cases.items():
            self.assertEqual(self.settings.trim_at_for(model), tokens, model)

    def test_trim_to_families(self):
        self.assertEqual(self.settings.trim_to_for("qwen3-coder-next"), 132000)
        self.assertEqual(self.settings.trim_to_for("glm-4.6"), 102000)
        self.assertEqual(self.settings.trim_to_for("deepseek-chat"), 75000)

    def test_haiku_and_unknown_keep_their_thresholds(self):
        self.assertEqual(self.settings.trim_at_for("claude-haiku-5-5"), 95000)
        self.assertEqual(self.settings.trim_to_for("claude-haiku-5-5"), 50000)
        self.assertEqual(self.settings.trim_at_for("claude-sonnet-5"), DEFAULT_TRIM_AT_TOKENS)
        self.assertEqual(self.settings.trim_to_for("claude-sonnet-5"), DEFAULT_TRIM_TO_TOKENS)

    def test_specific_names_precede_general_ones(self):
        names = [family for family, _ in MODEL_TRIM_AT_TOKENS]
        self.assertLess(names.index("qwen3-coder"), names.index("qwen"))
        self.assertLess(names.index("devstral"), names.index("mistral"))
        self.assertLess(names.index("halogen"), names.index("qwen"))
        self.assertEqual(self.settings.trim_at_for("mistral:devstral-2"), 220000)
        self.assertEqual(self.settings.trim_at_for("halogen-qwen3.8-flash-next"), 125000)

    def test_thresholds_at_or_above_default_and_above_targets(self):
        at = dict(MODEL_TRIM_AT_TOKENS)
        to = dict(MODEL_TRIM_TO_TOKENS)
        self.assertEqual(list(to), list(at))
        for family, tokens in at.items():
            if family == "haiku":
                continue
            self.assertGreaterEqual(tokens, DEFAULT_TRIM_AT_TOKENS, family)
            self.assertLess(to[family], tokens, family)

    def test_user_overrides_still_win(self):
        over = Settings.from_env({"CONTEXT_TRIM_AT_OVERRIDES": '{"qwen": 150000, "glm": 160000}'})
        self.assertEqual(over.trim_at_for("qwen3-32b"), 150000)
        self.assertEqual(over.trim_at_for("glm-4.6"), 160000)
        self.assertEqual(over.trim_at_for("kimi-k2"), 220000)

    def test_env_threshold_beats_the_family_table(self):
        env = Settings.from_env({"CONTEXT_TRIM_AT_TOKENS": "60000"})
        self.assertEqual(env.trim_at_for("qwen3-coder-next"), 60000)


if __name__ == "__main__":
    unittest.main()
