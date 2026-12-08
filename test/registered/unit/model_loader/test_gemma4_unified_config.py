from types import SimpleNamespace

import torch
from transformers import Gemma4UnifiedAudioConfig, Gemma4UnifiedConfig

from sglang.srt.hf_transformers.common import _CONFIG_REGISTRY
from sglang.srt.models.gemma4_causal import Gemma4TextScaledWordEmbedding
from sglang.srt.models.gemma4_unified import Gemma4UnifiedMultimodalEmbedder
from sglang.srt.runtime_context import get_parallel
from sglang.test.ci.ci_register import register_cpu_ci
from sglang.test.test_utils import CustomTestCase

register_cpu_ci(est_time=5, suite="base-a-test-cpu")


class TestGemma4UnifiedConfig(CustomTestCase):
    def test_registry_preserves_unified_audio_projection_dimension(self):
        config_cls = _CONFIG_REGISTRY["gemma4_unified"]
        self.assertTrue(issubclass(config_cls, Gemma4UnifiedConfig))

        config = config_cls.from_dict(
            {
                "model_type": "gemma4_unified",
                "text_config": {"model_type": "gemma4_unified_text"},
                "vision_config": {"model_type": "gemma4_unified_vision"},
                "audio_config": {
                    "model_type": "gemma4_unified_audio",
                    "audio_embed_dim": 640,
                },
            }
        )
        self.assertIsInstance(config, Gemma4UnifiedConfig)
        self.assertIsInstance(config.audio_config, Gemma4UnifiedAudioConfig)
        self.assertEqual(config.audio_config.audio_embed_dim, 640)
        self.assertEqual(config.audio_config.output_proj_dims, 640)
        group = type("Group", (), {"is_first_rank": True, "world_size": 1})()
        with get_parallel().override(pp_group=group):
            embedder = Gemma4UnifiedMultimodalEmbedder(
                config.audio_config, SimpleNamespace(hidden_size=3840)
            )
        self.assertEqual(
            tuple(embedder.embedding_projection.weight.shape), (3840, 640)
        )

    def test_unquantized_embedding_does_not_require_gguf_quant_method(self):
        embedding = Gemma4TextScaledWordEmbedding(8, 4, padding_idx=0)
        embedding.weight.data.copy_(
            torch.arange(32, dtype=embedding.weight.dtype).reshape(8, 4)
        )
        input_ids = torch.tensor([1, 3])
        actual = embedding(input_ids)
        expected = embedding.weight[input_ids] * embedding.embed_scale
        self.assertTrue(torch.equal(actual, expected))


if __name__ == "__main__":
    import unittest

    unittest.main()
