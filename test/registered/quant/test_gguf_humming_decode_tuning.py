"""T020.3 — the optional b32 decode override of Humming's tuning heuristic."""

import json
import os
import unittest
from unittest import mock

import torch

from sglang.srt.environ import envs
from sglang.test.ci.ci_register import register_cuda_ci

register_cuda_ci(est_time=30, stage="base-b", runner_config="1-gpu-small")

try:
    import humming  # noqa: F401
    from humming import dtypes
    from humming.config.enum import WeightScaleType
    from humming.schema import HummingWeightSchema
    from humming.transform import prepare_layer_config

    HAVE_HUMMING = True
except Exception:  # noqa: BLE001
    HAVE_HUMMING = False


def _meta(n=30720, k=3840):
    schema = HummingWeightSchema(
        quant_method="humming",
        b_dtype=dtypes.uint4,
        bs_dtype=dtypes.bfloat16,
        weight_scale_group_size=32,
        weight_scale_type=WeightScaleType.GROUP,
        has_zero_point=False,
    )
    return prepare_layer_config(
        shape_n=n,
        shape_k=k,
        weight_schema=schema,
        input_schema=None,
        pad_n_to_multiple=256,
        pad_k_to_multiple=128,
        torch_dtype=torch.bfloat16,
    )


class _Layer(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.humming_metas = {"": _meta()}


@unittest.skipUnless(HAVE_HUMMING and torch.cuda.is_available(), "needs humming + CUDA")
class TestDecodeTuningConfig(unittest.TestCase):
    def setUp(self):
        from sglang.srt.layers.quantization import gguf_humming

        self.mod = gguf_humming
        self.layer = _Layer()

    def test_off_by_default(self):
        with mock.patch.dict(os.environ, {"SGLANG_HUMMING_DECODE_TUNING": ""}):
            self.assertIsNone(self.mod._decode_tuning_config(self.layer))

    def test_only_the_m32_bucket_changes(self):
        with mock.patch.dict(os.environ, {"SGLANG_HUMMING_DECODE_TUNING": "cta2"}):
            out = self.mod._decode_tuning_config(self.layer)
        self.assertIsInstance(out, str, "must stay a JSON string for a cheap cache key")
        configs = json.loads(out)
        # launcher semantics: lo < shape_m <= hi
        touched = [c for c in configs if c[0] < self.mod.DECODE_M <= c[1]]
        self.assertEqual(len(touched), 1, configs)
        self.assertEqual(touched[0][2]["num_ctas_per_sm"], 2)
        for lo, hi, cfg in configs:
            if cfg is touched[0][2]:
                continue
            self.assertNotEqual(cfg["num_ctas_per_sm"], 2)

    def test_bucket_keeps_the_heuristic_everything_else(self):
        from humming.tune import get_heuristics_config

        with mock.patch.dict(os.environ, {"SGLANG_HUMMING_DECODE_TUNING": "cta2"}):
            patched = json.loads(self.mod._decode_tuning_config(self.layer))
        base = get_heuristics_config(
            self.layer.humming_metas[""],
            use_f16_accum=envs.SGLANG_HUMMING_USE_F16_ACCUM.get(),
            gemm_type="dense",
        )
        self.assertEqual([(c[0], c[1]) for c in patched], [(c[0], c[1]) for c in base])
        for new, old in zip(patched, base):
            if old[0] < self.mod.DECODE_M <= old[1]:
                self.assertEqual(list(new[2]["block_shape"]), list(old[2]["block_shape"]))
                self.assertEqual(new[2]["num_stages"], old[2]["num_stages"])
                self.assertEqual(new[2]["use_stream_k"], old[2]["use_stream_k"])
            else:
                # the override travels as JSON, so tuples come back as lists
                self.assertEqual(new[2], json.loads(json.dumps(old[2])))


if __name__ == "__main__":
    unittest.main()
