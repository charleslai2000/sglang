"""bench_serving must not materialise a GGUF checkpoint just to check for a chat template.

``--model`` doubles as the model label for the ``sglang`` backend, so a GGUF
deployment naturally passes the ``.gguf`` file. ``check_chat_template`` used to
hand that path to ``AutoTokenizer.from_pretrained``, which reads and expands the
whole file in host memory. Measured on the 12B Q4_0 checkpoint (T020): client RSS
grew at ~2.3 GB/s to 19 GB and the process was OOM-killed before the first
request, so every ``bench_serving`` cell against a GGUF deployment failed.
"""

import unittest
from unittest import mock

from sglang.benchmark import serving
from sglang.test.ci.ci_register import register_cpu_ci
from sglang.test.test_utils import CustomTestCase

register_cpu_ci(est_time=5, suite="base-a-test-cpu")


class TestCheckChatTemplateGGUF(CustomTestCase):
    def test_gguf_path_skips_tokenizer_load(self):
        with mock.patch.object(serving, "AutoTokenizer") as auto:
            self.assertFalse(serving.check_chat_template("/models/x-q4_0.GGUF"))
        auto.from_pretrained.assert_not_called()

    def test_trailing_gguf_variants_still_skipped(self):
        for path in ("/m/a.gguf", "a.Gguf", "dir/with.dots/model.gguf"):
            with mock.patch.object(serving, "AutoTokenizer") as auto:
                self.assertFalse(serving.check_chat_template(path))
            auto.from_pretrained.assert_not_called()

    def test_non_gguf_path_still_consults_tokenizer(self):
        fake = mock.Mock()
        fake.init_kwargs = {"chat_template": "{{ messages }}"}
        with mock.patch.object(serving, "AutoTokenizer") as auto:
            auto.from_pretrained.return_value = fake
            self.assertTrue(serving.check_chat_template("/models/dir"))
        auto.from_pretrained.assert_called_once()

    def test_directory_named_gguf_is_not_a_file_path(self):
        # A directory that merely ends in ".gguf" is pathological, but the guard
        # is path-based: the cheap answer is still the correct one, and the
        # tokenizer is not consulted.
        with mock.patch.object(serving, "AutoTokenizer") as auto:
            self.assertFalse(serving.check_chat_template("/models/odd.gguf"))
        auto.from_pretrained.assert_not_called()


if __name__ == "__main__":
    unittest.main()
