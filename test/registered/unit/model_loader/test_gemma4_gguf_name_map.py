import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from transformers import AutoConfig, Gemma4TextConfig

from sglang.srt.model_loader.gguf_name_maps import (
    GGUF_HF_NAME_MAP_BUILDERS,
    GGUF_HF_NAME_MAP_VALIDATORS,
    build_gemma4_name_map,
    validate_gemma4_gguf_coverage,
)
from sglang.test.ci.ci_register import register_cpu_ci
from sglang.test.test_utils import CustomTestCase

register_cpu_ci(est_time=1, suite="base-a-test-cpu")

MODEL_DIR = Path("/data/sglang-hicache/gemma4-12b/model")
GGUF_PATH = MODEL_DIR / "gemma-4-12b-it-qat-q4_0.gguf"


def make_config(layer_types, num_hidden_layers=None, attention_k_eq_v=False):
    return SimpleNamespace(
        num_hidden_layers=num_hidden_layers or len(layer_types),
        layer_types=layer_types,
        attention_k_eq_v=attention_k_eq_v,
    )


class TestGemma4GGUFNameMap(CustomTestCase):
    def test_map_omits_shared_v_only_when_config_declares_tying(self):
        layer_types = ["sliding_attention", "full_attention"]
        mapping = build_gemma4_name_map(
            make_config(layer_types, attention_k_eq_v=True)
        )
        untied_mapping = build_gemma4_name_map(make_config(layer_types))

        self.assertEqual(
            mapping["blk.0.attn_v.weight"],
            "model.layers.0.self_attn.v_proj.weight",
        )
        self.assertNotIn("blk.1.attn_v.weight", mapping)
        self.assertIn("blk.1.attn_v.weight", untied_mapping)
        self.assertEqual(
            mapping["blk.1.attn_k.weight"],
            "model.layers.1.self_attn.k_proj.weight",
        )
        self.assertEqual(
            mapping["blk.1.layer_output_scale.weight"],
            "model.layers.1.layer_scalar",
        )
        self.assertEqual(mapping["token_embd.weight"], "model.embed_tokens.weight")
        self.assertEqual(mapping["output_norm.weight"], "model.norm.weight")
        self.assertEqual(mapping["output.weight"], "lm_head.weight")

    def test_map_rejects_incomplete_layer_types(self):
        with self.assertRaisesRegex(ValueError, "requires 2 layer_types"):
            build_gemma4_name_map(make_config(["full_attention"], num_hidden_layers=2))

    def test_frozen_qat_gguf_has_complete_map_and_coverage(self):
        if not GGUF_PATH.is_file():
            self.skipTest("local frozen Gemma4 GGUF is unavailable")

        raw_config = json.loads((MODEL_DIR / "config.json").read_text())
        config = AutoConfig.from_pretrained(
            MODEL_DIR, trust_remote_code=True, local_files_only=True
        )
        self.assertIsInstance(config, Gemma4TextConfig)
        self.assertEqual(config.model_type, "gemma4_text")
        self.assertEqual(len(config.layer_types), 48)
        self.assertIs(
            GGUF_HF_NAME_MAP_BUILDERS[config.model_type], build_gemma4_name_map
        )
        self.assertIs(
            GGUF_HF_NAME_MAP_VALIDATORS[config.model_type],
            validate_gemma4_gguf_coverage,
        )

        mapping = build_gemma4_name_map(config)
        self.assertEqual(len(mapping), 667)
        validate_gemma4_gguf_coverage(str(GGUF_PATH), mapping, config)
        self.assertEqual(config.num_hidden_layers, 48)
        self.assertEqual(
            set(config.layer_types), {"full_attention", "sliding_attention"}
        )
        self.assertEqual(raw_config["model_type"], config.model_type)

        # Exercise the actual loader dispatch without allocating model weights.
        from sglang.srt.model_loader.loader import GGUFModelLoader

        loader = object.__new__(GGUFModelLoader)
        model_config = SimpleNamespace(hf_config=config, model_path=str(GGUF_PATH))
        self.assertEqual(loader._get_gguf_weights_map(model_config), mapping)

    def test_coverage_rejects_missing_untied_output_tensor(self):
        if not GGUF_PATH.is_file():
            self.skipTest("local frozen Gemma4 GGUF is unavailable")
        config = AutoConfig.from_pretrained(
            MODEL_DIR, trust_remote_code=True, local_files_only=True
        )
        mapping = build_gemma4_name_map(config)
        config.tie_word_embeddings = False
        with self.assertRaisesRegex(RuntimeError, "missing 1 required tensors"):
            validate_gemma4_gguf_coverage(str(GGUF_PATH), mapping, config)

    def test_coverage_rejects_unmapped_tensor(self):
        try:
            import gguf
        except ImportError:
            self.skipTest("gguf package is unavailable")
        if not GGUF_PATH.is_file():
            self.skipTest("local frozen Gemma4 GGUF is unavailable")

        config = AutoConfig.from_pretrained(
            MODEL_DIR, trust_remote_code=True, local_files_only=True
        )
        mapping = build_gemma4_name_map(config)
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "unknown.gguf"
            writer = gguf.GGUFWriter(str(path), "gemma4")
            writer.add_tensor("unexpected.weight", np.zeros((32,), dtype=np.float32))
            writer.write_header_to_file()
            writer.write_kv_data_to_file()
            writer.write_tensors_to_file()
            writer.close()
            with self.assertRaisesRegex(RuntimeError, "no model consumer"):
                validate_gemma4_gguf_coverage(str(path), mapping, config)
