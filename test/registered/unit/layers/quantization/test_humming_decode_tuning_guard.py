import unittest
from unittest.mock import patch

from sglang.srt.layers.quantization.humming_decode_tuning import safe_cta2_config
from sglang.test.ci.ci_register import register_cpu_ci
from sglang.test.test_utils import CustomTestCase

register_cpu_ci(est_time=5, suite="base-a-test-cpu")


class TestHummingDecodeTuningGuard(CustomTestCase):
    def test_cta2_applied_when_two_tiles_fit(self):
        with patch(
            "humming.utils.smem.estimate_smem_size_layer", return_value=40_000
        ), patch("humming.tune.get_heuristics_class") as heuristics:
            heuristics.return_value.max_smem_size = 100_000
            config = {
                "block_shape": (32, 64, 128),
                "num_stages": 3,
                "num_ctas_per_sm": 1,
            }
            result = safe_cta2_config(object(), 16, 32, config)
            self.assertEqual(result["num_ctas_per_sm"], 2)
            self.assertEqual(config["num_ctas_per_sm"], 1)

    def test_cta2_rejected_when_shared_memory_exceeds_limit(self):
        with patch(
            "humming.utils.smem.estimate_smem_size_layer", return_value=60_000
        ), patch("humming.tune.get_heuristics_class") as heuristics:
            heuristics.return_value.max_smem_size = 100_000
            config = {
                "block_shape": (32, 64, 128),
                "num_stages": 3,
                "num_ctas_per_sm": 1,
            }
            self.assertIs(safe_cta2_config(object(), 16, 32, config), config)

    def test_only_the_bucket_containing_m32_is_eligible(self):
        config = {
            "block_shape": (32, 64, 128),
            "num_stages": 3,
            "num_ctas_per_sm": 1,
        }
        with (
            patch("humming.utils.smem.estimate_smem_size_layer", return_value=10_000),
            patch("humming.tune.get_heuristics_class") as heuristics,
        ):
            heuristics.return_value.max_smem_size = 100_000
            self.assertIs(safe_cta2_config(object(), 32, 64, config), config)
            self.assertEqual(
                safe_cta2_config(object(), 16, 32, config)["num_ctas_per_sm"], 2
            )


if __name__ == "__main__":
    unittest.main()
