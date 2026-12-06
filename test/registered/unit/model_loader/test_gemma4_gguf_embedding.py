import unittest
from types import SimpleNamespace
from unittest.mock import patch

import torch
from transformers import AutoConfig

from sglang.srt.layers.quantization.gguf import (
    GGUFConfig,
    GGUFEmbeddingMethod,
    GGUFLinearMethod,
)
from sglang.srt.models.gemma4_causal import Gemma4GGUFTextEmbedding
from sglang.test.ci.ci_register import register_cpu_ci
from sglang.test.test_utils import CustomTestCase

register_cpu_ci(est_time=1, suite="base-a-test-cpu")


class TestGemma4GGUFEmbedding(CustomTestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = AutoConfig.from_pretrained(
            "/data/sglang-hicache/gemma4-12b/model",
            trust_remote_code=True,
            local_files_only=True,
        )

    def test_custom_embedding_selects_gguf_method_and_keeps_packed_weights(self):
        embedding = Gemma4GGUFTextEmbedding(
            self.config.vocab_size,
            self.config.hidden_size,
            embed_scale=self.config.hidden_size**0.5,
            quant_config=GGUFConfig(),
            prefix="model.embed_tokens",
        )
        method = embedding.quant_method
        self.assertIsInstance(method, GGUFEmbeddingMethod)
        embedding.quant_method = method
        embedding.qweight.tensor_shape = (self.config.vocab_size, self.config.hidden_size)
        embedding.qweight.materialize((4, 8), dtype=torch.uint8)
        embedding.qweight.data.copy_(
            torch.arange(32, dtype=torch.uint8).reshape(4, 8)
        )
        embedding.qweight_type.data.fill_(14)
        embedding.qweight_type.weight_type = 14
        method.params_dtype = torch.bfloat16

        with patch(
            "sglang.srt.layers.vocab_parallel_embedding.get_parallel",
            return_value=SimpleNamespace(tp_group=None),
        ), patch(
            "sglang.srt.layers.quantization.gguf.apply_gguf_embedding",
            return_value=torch.ones((2, self.config.hidden_size), dtype=torch.bfloat16),
        ) as embedding_kernel:
            result = embedding(torch.tensor([1, 2]))
        self.assertTrue(
            torch.equal(result, torch.full_like(result, self.config.hidden_size**0.5))
        )
        embedding_kernel.assert_called_once()

        method.process_weights_after_loading(embedding)
        self.assertTrue(hasattr(embedding, "qweight"))
        self.assertTrue(hasattr(embedding, "qweight_type"))
        self.assertFalse(hasattr(embedding, "dequantized_weight"))

    def test_tied_gguf_lm_head_uses_packed_matmul(self):
        layer = object.__new__(Gemma4GGUFTextEmbedding)
        torch.nn.Module.__init__(layer)
        layer.num_embeddings = 4
        layer.qweight = torch.nn.Parameter(
            torch.zeros((4, 8), dtype=torch.uint8), requires_grad=False
        )
        layer.qweight_type = SimpleNamespace(weight_type=14)
        x = torch.randn(3, self.config.hidden_size)
        expected = torch.randn(3, 4)
        with patch(
            "sglang.srt.layers.quantization.gguf.fused_mul_mat_gguf",
            return_value=expected,
        ) as matmul:
            actual = GGUFLinearMethod.apply(None, layer, x)
        self.assertIs(actual, expected)
        matmul.assert_called_once_with(x, layer.qweight, 14)


if __name__ == "__main__":
    unittest.main()
