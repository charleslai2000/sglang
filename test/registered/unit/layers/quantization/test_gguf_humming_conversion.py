import unittest
from unittest.mock import patch

import torch

from sglang.srt.layers.quantization.gguf_humming import _decode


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

    def test_rejects_incomplete_block(self):
        with self.assertRaisesRegex(ValueError, "whole number of blocks"):
            _decode(torch.zeros((1, 17), dtype=torch.uint8))

    def test_rejects_non_uint8(self):
        with self.assertRaisesRegex(TypeError, "rank-2 uint8"):
            _decode(torch.zeros((1, 18), dtype=torch.float16))


if __name__ == "__main__":
    unittest.main()
