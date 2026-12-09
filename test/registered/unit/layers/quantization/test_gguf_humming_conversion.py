import unittest
from unittest.mock import patch

import torch

from sglang.srt.layers.quantization.gguf_humming import (
    _decode,
    _pack_weight_humming,
    maybe_convert_layer,
)


class TestGGUFHummingDecode(unittest.TestCase):
    def test_q4_0_nibble_order_and_scale(self):
        # One GGML Q4_0 block: fp16 scale=0.5, then 16 bytes with low nibbles
        # for values 0..15 and high nibbles for values 15..0.
        block = torch.zeros((1, 18), dtype=torch.uint8)
        block[0, :2] = torch.tensor([0x00, 0x38], dtype=torch.uint8)  # 0.5 fp16
        low = torch.arange(16, dtype=torch.uint8)
        high = torch.arange(15, -1, -1, dtype=torch.uint8)
        block[0, 2:] = low | (high << 4)
        values, scales = _decode(block)
        self.assertEqual(values.shape, (1, 32))
        self.assertEqual(values[0, :16].tolist(), list(range(16)))
        self.assertEqual(values[0, 16:].tolist(), list(range(15, -1, -1)))
        self.assertEqual(scales.item(), 0.5)

    def test_pack_preserves_unsigned_ggml_symbols(self):
        values = torch.arange(32, dtype=torch.int32).remainder(16).reshape(1, 32)
        expected = torch.tensor([[0, 1, 2, 3, 4, 5, 6, 7] * 4], dtype=torch.int32)
        fake_ops = type("FakeOps", (), {})()
        fake_ops.pack_weight = lambda tensor, bits: tensor.clone()
        with patch.dict("sys.modules", {"humming": type("H", (), {"ops": fake_ops})()}):
            packed = _pack_weight_humming(values)
        self.assertTrue(torch.equal(packed, expected))

    def test_rejects_incomplete_block(self):
        with self.assertRaisesRegex(ValueError, "whole number of blocks"):
            _decode(torch.zeros((1, 17), dtype=torch.uint8))

    def test_rejects_non_uint8(self):
        with self.assertRaisesRegex(TypeError, "rank-2 uint8"):
            _decode(torch.zeros((1, 18), dtype=torch.float16))

    def test_chunked_decode_matches_whole_matrix(self):
        torch.manual_seed(17)
        blocks = torch.zeros((7, 3, 18), dtype=torch.uint8)
        blocks[:, :, :2] = torch.tensor([0x00, 0x38], dtype=torch.uint8)
        blocks[:, :, 2:] = torch.randint(0, 256, (7, 3, 16), dtype=torch.uint8)
        qweight = blocks.view(7, 54)
        whole_values, whole_scales = _decode(qweight)
        for chunk_rows in (1, 3, 5, 16):
            chunked_values = torch.cat(
                [
                    _decode(qweight[start : start + chunk_rows])[0]
                    for start in range(0, qweight.shape[0], chunk_rows)
                ],
                dim=0,
            )
            chunked_scales = torch.cat(
                [
                    _decode(qweight[start : start + chunk_rows])[1]
                    for start in range(0, qweight.shape[0], chunk_rows)
                ],
                dim=0,
            )
            self.assertTrue(torch.equal(chunked_values, whole_values))
            self.assertTrue(torch.equal(chunked_scales, whole_scales))

    def test_embedding_is_not_converted_to_linear_humming(self):
        from sglang.srt.environ import envs
        from sglang.srt.layers.vocab_parallel_embedding import VocabParallelEmbedding

        layer = object.__new__(VocabParallelEmbedding)
        with envs.SGLANG_GGUF_HUMMING.override(True):
            self.assertFalse(maybe_convert_layer(layer, torch.bfloat16))


if __name__ == "__main__":
    unittest.main()
