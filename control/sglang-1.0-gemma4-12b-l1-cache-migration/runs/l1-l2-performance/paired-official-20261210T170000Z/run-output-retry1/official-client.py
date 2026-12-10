import hashlib
import json
import struct
import sys

import sglang.benchmark.one_batch_server as benchmark

fixture_path = sys.argv[1]
sys.argv = [sys.argv[0], *sys.argv[2:]]
original_get_dataset = benchmark.get_dataset


def capture_official_dataset(args, tokenizer, model_id=None):
    rows = original_get_dataset(args, tokenizer, model_id=model_id)
    if args.dataset_name == "random":
        if not args.dataset_path or not __import__('os').path.isfile(args.dataset_path):
            raise RuntimeError(f"official ShareGPT dataset missing: {args.dataset_path!r}")
        prompts = [row.prompt for row in rows]
        if len(prompts) != 32 or any(not isinstance(prompt, list) for prompt in prompts):
            raise RuntimeError("official random dataset did not return 32 token-ID prompts")
        if any(len(prompt) != 1024 for prompt in prompts):
            raise RuntimeError("official random dataset prompt length differs from 1024")
        if len({tuple(prompt) for prompt in prompts}) != len(prompts):
            raise RuntimeError("official seeded random dataset produced duplicate prompts")
        payload = b"".join(struct.pack(f"<{len(prompt)}q", *prompt) for prompt in prompts)
        with open(fixture_path, "wb") as stream:
            stream.write(payload)
        with open(fixture_path + ".json", "w") as stream:
            json.dump(
                {
                    "dataset": args.dataset_name,
                    "seed": args.seed,
                    "batch_size": len(prompts),
                    "input_tokens_each": 1024,
                    "dtype": "little-endian int64",
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "prompt_sha256": [
                        hashlib.sha256(struct.pack(f"<{len(p)}q", *p)).hexdigest()
                        for p in prompts
                    ],
                },
                stream,
                indent=2,
            )
    return rows


benchmark.get_dataset = capture_official_dataset
benchmark.cli_main()
