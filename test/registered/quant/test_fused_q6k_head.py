"""Fused Q6_K dequant-GEMM for the tied LM head (T020.2).

The kernel replaces "dequantise the whole head into bf16 global scratch, then
cuBLAS" with "decode the packed Q6_K block in shared memory and multiply it on
tensor cores", so the decode step reads the packed weights once instead of 5.8x
their size in expanded form. These tests pin the two things that matter: the
decoded values must match the deployed llama.cpp decoder, and the dispatcher must
fall back cleanly when the fused path is off or ineligible.
"""

import os
import unittest
from unittest import mock

import torch

from sglang.srt.layers.quantization import gguf_q6k_fused
from sglang.test.ci.ci_register import register_cuda_ci
from sglang.test.test_utils import CustomTestCase

register_cuda_ci(est_time=90, stage="base-b", runner_config="1-gpu-small")

K = 3840
ROWS = 128
# The production gate is "head-sized row count" (>= 131072 rows). The synthetic
# tensor here is 128 rows, so the gate is lowered for the eligibility tests
# instead of materialising a 400 MB head in CI.
TEST_MIN_ROWS = 64


def _make_q6k_head(rows: int = ROWS, k: int = K):
    """Synthetic tensor with a valid llama.cpp Q6_K bit layout.

    gguf-py implements Q6_K dequantisation but not quantisation, and the contract
    under test is the *decode*, so the blocks are filled with random bits and only
    the two scale fields are constrained to keep the values finite and small.
    """
    blocks = k // 256
    gen = torch.Generator().manual_seed(0)
    raw = torch.randint(0, 256, (rows, blocks, 210), generator=gen, dtype=torch.uint8)
    raw = raw.clone()
    # scales: positive int8 in 1..127
    raw[:, :, 192:208] = torch.randint(
        1, 128, (rows, blocks, 16), generator=gen, dtype=torch.uint8
    )
    # super-scale: a small fp16 for every block
    d_bytes = torch.tensor([1e-4], dtype=torch.float16).view(torch.uint8)
    raw[:, :, 208:210] = d_bytes.expand(rows, blocks, 2)
    return raw.reshape(rows, blocks * 210).cuda()


class TestFusedQ6KHead(CustomTestCase):
    def setUp(self):
        if not torch.cuda.is_available():
            self.skipTest("CUDA required")
        try:
            import tilelang  # noqa: F401
        except Exception as exc:  # pragma: no cover - toolchain dependent
            self.skipTest(f"tilelang unavailable: {exc}")
        torch.cuda.set_device(0)

    def test_kernel_matches_deployed_decoder(self):
        from sglang.srt.layers.quantization.gguf import ggml_dequantize

        q = _make_q6k_head()
        x = torch.randn(32, K, device="cuda", dtype=torch.bfloat16) * 0.5
        ref_w = ggml_dequantize(q, int(gguf_q6k_fused.Q6_K), ROWS, K, torch.bfloat16)
        ref = (x.float() @ ref_w.float().T).to(torch.bfloat16)

        kernel = gguf_q6k_fused._get_kernel(32, 64, 256, 128, 1, ROWS, K)
        got = kernel(x, q, q.view(torch.int8), q.view(torch.float16))

        self.assertEqual(got.shape, (32, ROWS))
        self.assertEqual(got.dtype, torch.bfloat16)
        diff = (got.float() - ref.float()).abs().max().item()
        peak = ref.float().abs().max().item()
        # Two bf16 roundings (weights, then the accumulation) plus decode order.
        self.assertLess(diff / peak, 1e-2, f"fused vs llama.cpp decode: {diff}/{peak}")

    def test_dispatcher_falls_back_when_disabled(self):
        q = _make_q6k_head()
        x = torch.randn(32, K, device="cuda", dtype=torch.bfloat16)
        old = os.environ.get("SGLANG_GGUF_FUSED_Q6K_HEAD")
        try:
            os.environ["SGLANG_GGUF_FUSED_Q6K_HEAD"] = "0"
            with mock.patch.object(gguf_q6k_fused, "MIN_ROWS", TEST_MIN_ROWS):
                self.assertIsNone(gguf_q6k_fused.fused_q6k_mul_mat(x, q, 14))
        finally:
            if old is None:
                os.environ.pop("SGLANG_GGUF_FUSED_Q6K_HEAD", None)
            else:
                os.environ["SGLANG_GGUF_FUSED_Q6K_HEAD"] = old

    def test_eligibility_rejects_small_and_foreign_heads(self):
        q = _make_q6k_head()
        x32 = torch.randn(32, K, device="cuda", dtype=torch.bfloat16)
        with mock.patch.object(gguf_q6k_fused, "MIN_ROWS", TEST_MIN_ROWS):
            self.assertTrue(gguf_q6k_fused.fused_q6k_head_eligible(x32, q, 14))
        # not the head: too few rows, wrong quant type, wrong activation dtype,
        # and a batch outside the decode band all keep the old path.
        self.assertFalse(gguf_q6k_fused.fused_q6k_head_eligible(x32, q[:64], 14))
        self.assertFalse(gguf_q6k_fused.fused_q6k_head_eligible(x32, q, 12))
        self.assertFalse(gguf_q6k_fused.fused_q6k_head_eligible(x32.float(), q, 14))
        self.assertFalse(
            gguf_q6k_fused.fused_q6k_head_eligible(
                torch.randn(1, K, device="cuda", dtype=torch.bfloat16), q, 14
            )
        )
        self.assertFalse(
            gguf_q6k_fused.fused_q6k_head_eligible(
                torch.randn(128, K, device="cuda", dtype=torch.bfloat16), q, 14
            )
        )

    def test_padded_batch_matches_full_batch_rows(self):
        """A short batch is padded to the compiled tile; its rows must still be exact."""
        q = _make_q6k_head()
        # 16 rows is the smallest eligible batch and still below the 32-row tile
        x = torch.randn(16, K, device="cuda", dtype=torch.bfloat16) * 0.5
        from sglang.srt.layers.quantization.gguf_q6k_fused import fused_q6k_mul_mat

        old = os.environ.get("SGLANG_GGUF_FUSED_Q6K_HEAD")
        os.environ["SGLANG_GGUF_FUSED_Q6K_HEAD"] = "1"
        try:
            with mock.patch.object(gguf_q6k_fused, "MIN_ROWS", TEST_MIN_ROWS):
                short = fused_q6k_mul_mat(x, q, 14)
        finally:
            if old is None:
                os.environ.pop("SGLANG_GGUF_FUSED_Q6K_HEAD", None)
            else:
                os.environ["SGLANG_GGUF_FUSED_Q6K_HEAD"] = old
        if short is None:
            self.skipTest("fused head not eligible for this synthetic size")
        kernel = gguf_q6k_fused._get_kernel(32, 64, 256, 128, 1, ROWS, K)
        pad = torch.zeros(32 - 16, K, device="cuda", dtype=torch.bfloat16)
        full = kernel(
            torch.cat([x, pad], 0), q, q.view(torch.int8), q.view(torch.float16)
        )
        self.assertTrue(torch.equal(short, full[:16]))


if __name__ == "__main__":
    unittest.main()
