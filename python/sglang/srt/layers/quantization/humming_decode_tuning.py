"""Guarded CTA2 tuning for Gemma4's Humming decode bucket."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)
DECODE_M = 32


def safe_cta2_config(meta, lo: int, hi: int, config: dict) -> dict:
    """Double CTAs only for the M=32 bucket when two tiles fit shared memory.

    Start with Humming's device/shape heuristic and preserve it unchanged unless
    the historical CTA2 optimization is both targeted and within the same SMEM
    ceiling used by Humming's launch policy.
    """
    if not (lo < DECODE_M <= hi):
        return config
    try:
        from humming.config import GemmType
        from humming.tune import get_heuristics_class
        from humming.utils.smem import estimate_smem_size_layer

        required = estimate_smem_size_layer(
            meta,
            tuple(config["block_shape"]),
            GemmType.DENSE,
            config["num_stages"],
        )
        limit = get_heuristics_class().max_smem_size
    except Exception as exc:
        logger.warning(
            "Humming CTA2 safety check unavailable; keeping heuristic: %r", exc
        )
        return config
    if 2 * required > limit:
        logger.info(
            "Humming CTA2 skipped for M=%d: 2x shared memory %.0f > limit %.0f",
            DECODE_M,
            2 * required,
            limit,
        )
        return config
    return {**config, "num_ctas_per_sm": 2}
