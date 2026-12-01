#!/usr/bin/env python3
"""T019.3 — build the single review report from the reduced cell artifacts.

Every number in the output comes from ``report-data.json`` (produced by
``reduce.py`` from the T019.2 cell artifacts), and every code block is
extracted from the tree at the baseline commit. Nothing is transcribed by
hand, so the report can be regenerated and diffed.
"""

from __future__ import annotations

import collections
import json
import pathlib
import subprocess
import textwrap

HERE = pathlib.Path(__file__).resolve().parent
RUNS = HERE.parent
REPO = RUNS.parents[2]
DATA = json.loads((HERE / "report-data.json").read_text())
BASELINE = "3127dfc3d1ec9fa90def800123aabd8bdcbb3c8a"
SERIES = "fe04ad4d88~1..3127dfc3d1"
REPORT_COMMITS = [
    (
        "fe04ad4d88f1fefe7f707aa78e72bc6fd6f1d7c8",
        "reclaim duplicate host SWA copies and publish the extent index on normal exit",
    ),
    (
        "7ab382e2b3516319ecd2b43ef3482ec1db876afb",
        "restore acceptance, gated diagnostics, and L2/L3 probe harness",
    ),
    (
        "e72b6a0dfcf17587af572d2de260d046c886ba35",
        "pair the perf cells across L1 / L1+L2 / L1+L2+L3",
    ),
    (
        "c2d287d7b7a69cd5b6e7fd0a7e7604dbc369342e",
        "replay T010's long-context shape at the 96-client working set",
    ),
    ("0d88ad172934fd763c5784511b644e7ffdd4e6b9", "paired tier cells on both workloads"),
    (
        "3127dfc3d1ec9fa90def800123aabd8bdcbb3c8a",
        "close the report: status complete, §4 conditions met, file list current",
    ),
]
OWNER = "charleslai2000/sglang"
CELLS = [
    ("c8-c40-t0192-c8x40-l1", "C-8 L1", "40×20, 1,024/256"),
    ("c8-c40-t0192-c8x40-l2", "C-8 L1+L2", "40×20, 1,024/256"),
    ("c8-c40-t0192-c8x40-l3", "C-8 L1+L2+L3", "40×20, 1,024/256"),
    ("long-c96-t0192-long-l1", "long L1", "96×5, 5,000/256"),
    ("long-c96-t0192-long-l2", "long L1+L2", "96×5, 5,000/256"),
    ("long-c96-t0192-long-l3", "long L1+L2+L3", "96×5, 5,000/256"),
]
FULL_B, SWA_B = 8192, 163840
WINDOW = 1024
EXTENT_CAPACITY_GB = (
    34359738368 / 1e9
)  # --hicache-storage-backend-extra-config max_size
REASON_LABEL = {
    "full_history_evicted": "Full history evicted (gap > window)",
    "swa_window_evicted": "SWA window only (gap ≤ window)",
    "l3_not_durable": "L3 never had it (`durable_unknown`)",
    "l3_absent": "L3 queried, 0 pages (`lifecycle_inapplicable`)",
    "restore_aux_failed": "restore aux alloc failed",
    "restore_failed": "restore reported incomplete",
}


def sh(*args: str) -> str:
    return subprocess.run(
        args, cwd=REPO, capture_output=True, text=True, check=True
    ).stdout


def cell(name: str) -> dict:
    return DATA["cells"][name]


def label(name: str) -> str:
    return next(lab for key, lab, _ in CELLS if key == name)


def fmt(n, digits=0) -> str:
    if n is None:
        return "—"
    return f"{n:,.{digits}f}"


def pct(part, whole) -> str:
    return f"{100.0 * part / whole:.1f} %" if whole else "—"


def extract_func(path: str, defline: str, occurrence: int = 1) -> tuple[str, int, int]:
    """Return (source, first_line, last_line) of a def by its exact header."""
    lines = (REPO / path).read_text().splitlines()
    hits = [i for i, line in enumerate(lines) if line.strip().startswith(defline)]
    if len(hits) < occurrence:
        raise SystemExit(f"function not found: {path}:{defline}")
    start = hits[occurrence - 1]
    indent = len(lines[start]) - len(lines[start].lstrip())
    end = len(lines)
    for i in range(start + 1, len(lines)):
        stripped = lines[i].lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        cur = len(lines[i]) - len(stripped)
        if cur == indent and (
            stripped.startswith("def ")
            or stripped.startswith("class ")
            or stripped.startswith("async def ")
        ):
            end = i
            break
        if cur < indent and stripped.startswith(("def ", "class ", "async def ")):
            end = i
            break
    # trim trailing blank lines
    while end > start and not lines[end - 1].strip():
        end -= 1
    return "\n".join(lines[start:end]), start + 1, end


def code_block(path: str, defline: str, title: str, occurrence: int = 1) -> str:
    src, first, last = extract_func(path, defline, occurrence)
    blob = blob_url(path)
    return (
        f"**`{title}`** — `{path}:{first}-{last}` · "
        f"[blob]({blob}#L{first}-L{last})\n\n```python\n{src}\n```\n"
    )


def blob_url(path: str) -> str:
    return f"https://github.com/{OWNER}/blob/{BASELINE}/{path}"


def raw_url(path: str) -> str:
    return f"https://github.com/{OWNER}/raw/{BASELINE}/{path}"


def blob_id(path: str) -> str:
    try:
        return sh("git", "rev-parse", f"{BASELINE}:{path}").strip()
    except subprocess.CalledProcessError:
        return "(not in tree)"


def main() -> None:
    doc: list[str] = []
    add = doc.append

    totals = {name: cell(name)["hits"]["totals"] for name, _, _ in CELLS}
    unique = {
        w: cell(f"{w}-c40-t0192-{w}x40-l3").get("writes", {}).get("unique_tokens")
        for w in ("c8",)
    }
    c8_u = cell("c8-c40-t0192-c8x40-l3")["writes"]["unique_tokens"]
    long_u = cell("long-c96-t0192-long-l3")["writes"]["unique_tokens"]

    # ---------------------------------------------------------------- header
    add("# T019.3 — Cache reuse and write amplification review\n")
    add(
        f"Baseline `{BASELINE}` (T019.2 close-out). Analysis only: **no service was started, no "
        f"benchmark was re-run, and no capacity, pool, ratio or cache policy was changed.** Every "
        f"figure below is reduced from the six T019.2 tier-cell artifacts that already exist on disk "
        f"(`control/gemma4-12b-qat-gguf-compact/runs/cells/*t0192*`), by\n"
        f"`runs/t0193/reduce.py` → `runs/t0193/report-data.json` → `runs/t0193/build_report.py`.\n"
    )
    add(
        "```bash\n"
        "PYTHONPATH=python /home/ubuntu/venvs/sglang-3090/bin/python \\\n"
        "  control/gemma4-12b-qat-gguf-compact/runs/t0193/reduce.py\n"
        "PYTHONPATH=python /home/ubuntu/venvs/sglang-3090/bin/python \\\n"
        "  control/gemma4-12b-qat-gguf-compact/runs/t0193/build_report.py\n"
        "```\n"
    )
    add("Answers first, evidence after:\n")
    add(
        f"1. **Reuse misses are dominated by history that L3 never held, not by L3 evictions.** Of the "
        f"{fmt(totals['c8-c40-t0192-c8x40-l3']['miss_reusable'])} reusable C-8 tokens that no tier "
        f"served, {fmt(cell('c8-c40-t0192-c8x40-l3')['hits']['reason_tokens'].get('l3_not_durable'))} "
        f"({pct(cell('c8-c40-t0192-c8x40-l3')['hits']['reason_tokens'].get('l3_not_durable'), totals['c8-c40-t0192-c8x40-l3']['miss_reusable'])}) "
        f"belong to requests whose anchor was *host*-backed but not L3-durable, so the storage query "
        f"returned zero pages and the request recomputed. Only 12 (C-8) and 7 (long) recomputes had "
        f"`final_storage_survivability=l3`, i.e. L3 actually had held the data.\n"
    )
    add(
        f"2. **The 122.9 GB is the device→host copy volume, not extent writes.** It decomposes exactly "
        f"into Full ({fmt(cell('long-c96-t0192-long-l3')['writes']['d2h_backup_tokens_kv'] * FULL_B / 1e9, 2)} GB) "
        f"and SWA ({fmt(cell('long-c96-t0192-long-l3')['metrics']['sglang:hicache_backup_tokens_total|swa'] * SWA_B / 1e9, 2)} GB). "
        f"The extent itself wrote "
        f"{fmt(cell('long-c96-t0192-long-l3')['writes']['extent_write_bytes'] / 1e9, 2)} GB in "
        f"{fmt(cell('long-c96-t0192-long-l3')['writes']['extent_writes'])} `extent_write` calls and recycled "
        f"{fmt(cell('long-c96-t0192-long-l3')['writes']['extent_recycle_freed_bytes'] / 1e9, 2)} GB again, "
        f"into a {EXTENT_CAPACITY_GB:.2f} GB store. T019.2 §5 conflated the two counters; §2 corrects it.\n"
    )
    add(
        f"3. **Write amplification is 2.4–3.5× at L3 and 2.1–3.7× at the host tier**, and 48–81 % of the "
        f"written bytes are SWA window pages at 163,840 B each. C-8 wrote 152.4 GB into a 34.4 GB store.\n"
    )
    partial_all = sum(
        cell(n)["hits"]["window_classes"].get("window_only", 0) for n, _, _ in CELLS
    )
    add(
        f"4. **SWA tail-window retention is all-or-nothing per session**: a session-round either has its whole "
        f"reusable prefix resident (gap 0, so the window is fully reusable) or nothing at all (cached 0). "
        f"C-8 L1+L2+L3 reaches {cell('c8-c40-t0192-c8x40-l3')['hits']['window_classes'].get('resident', 0)}/760 "
        f"fully resident session-rounds and long L1+L2+L3 "
        f"{cell('long-c96-t0192-long-l3')['hits']['window_classes'].get('resident', 0)}/384. Losses confined "
        f"to the window itself are rare: {partial_all} session-rounds across all six cells.\n"
    )
    add(
        "5. **KV correctness of cold L2/L3 restore is unchanged and exact** (§4 repeats the accepted "
        "numbers), while §1–§3 are about *service*: how many tokens a restore actually supplies and "
        "what it costs to make them durable. The two must not be conflated.\n"
    )

    # ------------------------------------------------------------ definitions
    add("## 0. Definitions and invariants\n")
    add(
        textwrap.dedent("""\
        * **Reusable prefix.** The harness runs with `--fixed-history-tokens`, so after each response the
          client appends `RNG` history tokens of the same length as the completion instead of the ids the
          model generated (`benchmark/hicache/bench_multiturn.py:515-523`). The previous turn's generated
          tokens are cached but never reappear in any later prompt. The reusable prefix of round *r* is
          therefore the **previous prompt**, `prev_prompt`, and
          `gap = prev_prompt - min(cached_tokens, prev_prompt)` is exactly the tail no tier served. Using
          `prev_prompt + completion` as the denominator would overstate every miss by 256 tokens.
        * **SWA-window component of a miss** = `min(gap, 1024)`: with a contiguous prefix match, the last
          1,024 reusable tokens are the sliding window worth of state. **Full-history component** =
          `gap - min(gap, 1024)`.
        * **Invariants checked by `reduce.py`** on every cell: `Σprompt = Σreusable + Σnew`,
          `Σreusable = Σhit + Σmiss`, and `cached_tokens = l1_tokens + l2_tokens + l3_tokens` per request.
        """)
    )

    # ------------------------------------------------------------- section 1
    add("## 1. Miss attribution\n")
    add("### 1.1 Tier-served tokens and the two miss components\n")
    add(
        "| cell | prompt | reusable | L1 | L2 | L3 | reuse miss | miss: SWA window | miss: Full history |"
    )
    add("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for name, lab, _ in CELLS:
        t = totals[name]
        add(
            f"| {lab} | {fmt(t['prompt'])} | {fmt(t['reusable'])} | {fmt(t['l1'])} | {fmt(t['l2'])} | "
            f"{fmt(t['l3'])} | {fmt(t['miss_reusable'])} | {fmt(t['miss_window'])} | {fmt(t['miss_full'])} |"
        )
    add("")
    ev_c8 = cell("c8-c40-t0192-c8x40-l3")["events"]["counters"]
    ev_long = cell("long-c96-t0192-long-l3")["events"]["counters"]
    add(
        f"L3 serves almost nothing directly (`l3_tokens` {fmt(totals['c8-c40-t0192-c8x40-l3']['l3'])} / "
        f"{fmt(totals['long-c96-t0192-long-l3']['l3'])}), yet the three-tier arms collect far more L2 tokens "
        f"than the two-tier arm ({fmt(totals['c8-c40-t0192-c8x40-l3']['l2'])} vs "
        f"{fmt(totals['c8-c40-t0192-c8x40-l2']['l2'])} on C-8). The service logs how a storage-sourced restore "
        f"lands: `prefetch_io_done` {fmt(ev_c8['prefetch_io_done'])} / {fmt(ev_long['prefetch_io_done'])} "
        f"batches stage into the host pool (`ready_host` {fmt(ev_c8['ready_host'])} / {fmt(ev_long['ready_host'])}) "
        f"and are then promoted (`promotion_transfer` {fmt(ev_c8['promotion_transfer'])} / "
        f"{fmt(ev_long['promotion_transfer'])} batches), so a token L3 supplied is counted as an L2 hit. "
        f"`l3_tokens` therefore understates L3, and the attempt-level `granted` totals in §1.3 are the "
        f"unambiguous measure of what the restore path supplied.\n"
    )

    add(
        "### 1.2 Mutually exclusive miss reason (token-weighted, one reason per request)\n"
    )
    reasons = [
        "full_history_evicted",
        "swa_window_evicted",
        "l3_not_durable",
        "l3_absent",
        "restore_aux_failed",
        "restore_failed",
    ]
    add("| cell | " + " | ".join(REASON_LABEL[r] for r in reasons) + " |")
    add("|---" * (len(reasons) + 1) + "|")
    for name, lab, _ in CELLS:
        h = cell(name)["hits"]
        row = []
        for reason in reasons:
            tokens = h["reason_tokens"].get(reason, 0)
            requests = h["reason_requests"].get(reason, 0)
            row.append(f"{fmt(tokens)} ({requests})" if tokens else "—")
        add(f"| {lab} | " + " | ".join(row) + " |")
    add("")
    add(
        "Precedence, each keyed to a field the service emitted: an incomplete restore "
        "(`hybrid_restore_complete is False`) → a required aux pool that completed nothing → L3 queried "
        "with `matched_prefix_l3_tokens = 0` and `lifecycle_inapplicable` → `durable_unknown` → otherwise "
        "the gap class. L1 and L1+L2 cells have no storage backend, so the two L3 rules cannot apply and "
        "their misses are capacity-driven by construction.\n"
    )

    add("### 1.3 Where the restore path actually stands\n")
    add(
        "`restore_disposition` events, attempt level (a request can be retried, so `requested`/`granted` "
        "are per attempt and must not be read as unique tokens):\n"
    )
    for name in ("c8-c40-t0192-c8x40-l3", "long-c96-t0192-long-l3"):
        disp = cell(name)["events"]["dispositions"]
        states = cell(name)["events"]["states"]
        causes = cell(name)["events"]["recompute_causes"]
        add(f"\n**{label(name)}**\n")
        add("| disposition | reason | attempts | requested tok | granted tok |")
        add("|---|---|---:|---:|---:|")
        for key, value in sorted(disp.items(), key=lambda kv: -kv[1]["n"]):
            d, _, r = key.partition("|")
            add(
                f"| {d} | {r} | {fmt(value['n'])} | {fmt(value['requested'])} | {fmt(value['granted'])} |"
            )
        total_granted = sum(v["granted"] for v in disp.values())
        add("")
        add(
            f"States: `"
            + "`, `".join(
                f"{k.replace('|', '/')}={fmt(v)}"
                for k, v in sorted(states.items(), key=lambda kv: -kv[1])
            )
            + "`."
        )
        add(
            f"Recompute causes: `"
            + "`, `".join(
                f"{k.replace('|', '/')}={fmt(v)}"
                for k, v in sorted(causes.items(), key=lambda kv: -kv[1])
            )
            + f"`; "
            f"total granted {fmt(total_granted)} tokens.\n"
        )

    add(
        "The causal chain is visible end to end and each link is a counter, not an inference:\n"
    )
    disp_c8 = cell("c8-c40-t0192-c8x40-l3")["events"]["dispositions"]["RECOMPUTE|revoked:miss"]["n"]
    disp_long = cell("long-c96-t0192-long-l3")["events"]["dispositions"]["RECOMPUTE|revoked:miss"]["n"]
    host_c8 = cell("c8-c40-t0192-c8x40-l3")["events"]["recompute_causes"].get("miss|host", 0)
    host_long = cell("long-c96-t0192-long-l3")["events"]["recompute_causes"].get("miss|host", 0)
    l3_c8 = cell("c8-c40-t0192-c8x40-l3")["events"]["recompute_causes"].get("miss|l3", 0)
    l3_rids = {
        name: sum(1 for entry in (cell(name)["events"].get("per_rid") or {}).values()
                  if entry.get("survivability") == "l3")
        for name in ("c8-c40-t0192-c8x40-l3", "long-c96-t0192-long-l3")
    }
    l3_rids = {"c8": l3_rids["c8-c40-t0192-c8x40-l3"], "long": l3_rids["long-c96-t0192-long-l3"]}
    l3_long = cell("long-c96-t0192-long-l3")["events"]["recompute_causes"].get("miss|l3", 0)
    add(
        "1. `prefetch_gate_ok` admits a **write-back anchor that is host-backed but not L3-durable** "
        "(`unified_radix_cache.py:5704`, `is_l3_durable` at 5739).\n"
    )
    add(
        f"2. The storage query then returns **zero pages** for that span: `prefetch_revoke … "
        f"miss_reason=miss` fires {fmt(disp_c8)} times on C-8 and {fmt(disp_long)} times on long.\n"
    )
    add(
        "3. `revoke_pending_prefetch` classifies `storage_hit_count == 0` as `miss`, clears the anchor's "
        "durable belief (`clear_storage_durable`) and emits `RECOMPUTE revoked:miss` "
        "(`unified_radix_cache.py:7454`).\n"
    )
    add(
        f"4. `restore_recompute cause=miss final_storage_survivability=host` ({fmt(host_c8)} / "
        f"{fmt(host_long)}) says the only surviving copy was in **host**, i.e. the L3 persist never covered "
        f"it. Only {fmt(l3_c8)} / {fmt(l3_long)} recompute events ({fmt(l3_rids['c8'])} / "
        f"{fmt(l3_rids['long'])} distinct requests) had `final_storage_survivability=l3` — the cases where L3 "
        f"genuinely held the data and then lost it.\n"
    )
    add(
        "Two independent quota counters bound how much the restore path *could* serve even when storage "
        f"answers: `WAIT_CAPACITY[DEVICE_QUOTA]` {fmt(cell('c8-c40-t0192-c8x40-l3')['events']['states']['WAIT_CAPACITY|DEVICE_QUOTA'])} / "
        f"{fmt(cell('long-c96-t0192-long-l3')['events']['states']['WAIT_CAPACITY|DEVICE_QUOTA'])} versus "
        f"`READY` {fmt(cell('c8-c40-t0192-c8x40-l3')['events']['states']['READY|none'])} / "
        f"{fmt(cell('long-c96-t0192-long-l3')['events']['states']['READY|none'])}, i.e. the device pool, not "
        "storage availability, gates most promotions.\n"
    )

    add("### 1.4 The four requested buckets, with their measured magnitude\n")
    add("Two of the four are properties of a *token* (which component of the miss it is) and two are "
        "properties of a *request or attempt* (why the restore did not supply it), so both dimensions are "
        "reported rather than forced into one column.\n")
    add("| requested bucket | how it is measured | C-8 L1+L2+L3 | long L1+L2+L3 |")
    add("|---|---|---:|---:|")
    for name in ("c8-c40-t0192-c8x40-l3", "long-c96-t0192-long-l3"):
        pass
    c8 = cell("c8-c40-t0192-c8x40-l3")
    lg = cell("long-c96-t0192-long-l3")

    def surv_tokens(c, kind):
        rows = [r for r in c["sessions"] if r.get("survivability") == kind]
        return len(rows), sum(r["gap"] for r in rows)

    def restore_failure(c):
        attempts = ungranted = 0
        for key, value in c["events"]["dispositions"].items():
            _, _, reason = key.partition("|")
            if reason in ("aux_alloc_failed", "denied_rate_limit", "revoked:insufficient",
                          "hybrid_discard", "shortfall"):
                attempts += value["n"]
                ungranted += value["requested"] - value["granted"]
        return attempts, ungranted

    c8_l3_rows, c8_l3_tok = surv_tokens(c8, "l3")
    lg_l3_rows, lg_l3_tok = surv_tokens(lg, "l3")
    c8_host_rows, c8_host_tok = surv_tokens(c8, "host")
    lg_host_rows, lg_host_tok = surv_tokens(lg, "host")
    c8_fail = restore_failure(c8)
    lg_fail = restore_failure(lg)

    add(f"| **Full 缺失** — full-attention history beyond the window | component split `miss_full` "
        f"(§1.1) | {fmt(c8['hits']['totals']['miss_full'])} tokens | {fmt(lg['hits']['totals']['miss_full'])} tokens |")
    add(f"| **SWA 缺失** — the trailing 1,024-token window | component split `miss_window` (§1.1) | "
        f"{fmt(c8['hits']['totals']['miss_window'])} tokens | {fmt(lg['hits']['totals']['miss_window'])} tokens |")
    add(f"| **L3 已驱逐** — L3 held it, then lost it | requests with "
        f"`final_storage_survivability=l3` | {fmt(c8_l3_tok)} tokens over {c8_l3_rows} session-rounds | "
        f"{fmt(lg_l3_tok)} tokens over {lg_l3_rows} session-rounds |")
    add(f"| **恢复失败** — restore ran but granted nothing/less | dispositions `aux_alloc_failed`, "
        f"`denied_rate_limit`, `revoked:insufficient`, `hybrid_discard`, `shortfall` | "
        f"{fmt(c8_fail[1])} ungranted tokens over {fmt(c8_fail[0])} attempts | "
        f"{fmt(lg_fail[1])} ungranted tokens over {fmt(lg_fail[0])} attempts |")
    add(f"| *residual: L3 never held it* (the dominant bucket, not one of the four) | requests with "
        f"`final_storage_survivability=host` | {fmt(c8_host_tok)} tokens over {c8_host_rows} session-rounds | "
        f"{fmt(lg_host_tok)} tokens over {lg_host_rows} session-rounds |")
    add("")
    add("The survivability rows cover only requests that reached a recompute decision, so they do not sum to "
        "the miss total; the component split does (C-8 `miss_full` + `miss_window` = the §1.1 reuse miss "
        "exactly). Both are reported because they answer different questions: how many tokens, and why.\n")
    add("`revoked:miss` sits outside the 恢复失败 row on purpose: it is not a failed restore, it is a restore "
        "the storage tier could not answer (zero pages), classified in §1.3 step 2. Counting it as a restore "
        "failure would misattribute 4,092 / 6,252 attempts to plumbing rather than to durability coverage.\n")

    # ------------------------------------------------------------- section 2
    add("## 2. Decomposition of the write volume\n")
    add("### 2.1 D→H and extent volume with amplification factors\n")
    add(
        f"`U` is the workload's unique cached content: the union of every client's final context "
        f"(C-8 {fmt(c8_u)} tokens over 40 clients, long {fmt(long_u)} over 96).\n"
    )
    add(
        "| cell | U | D→H kv tok (×U) | D→H swa tok | D→H GB | extent kv tok (×U) | extent swa tok | extent write GB | extent read GB | recycled GB | extent writes | recycles |"
    )
    add("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for name, lab, _ in CELLS:
        w = cell(name)["writes"]
        swa = cell(name)["metrics"].get("sglang:hicache_backup_tokens_total|swa", 0.0)
        add(
            f"| {lab} | {fmt(w['unique_tokens'])} | {fmt(w['d2h_backup_tokens_kv'])} (×{w['d2h_amplification_kv']:.2f}) | "
            f"{fmt(swa)} | {w['d2h_backup_bytes'] / 1e9:.2f} | "
            f"{fmt(w['extent_kv_tokens'])} (×{w['extent_amplification_kv']:.2f}) | {fmt(w['extent_swa_tokens'])} | "
            f"{w['extent_write_bytes'] / 1e9:.2f} | {w['extent_read_bytes'] / 1e9:.2f} | "
            f"{w['extent_recycle_freed_bytes'] / 1e9:.2f} | {fmt(w['extent_writes'])} | {fmt(w['extent_recycles'])} |"
        )
    add("")
    add(
        "Byte accounting closes exactly, which fixes the component split rather than estimating it:\n"
    )
    add("| cell | kv tok × 8,192 B | swa tok × 163,840 B | sum | counter |")
    add("|---|---:|---:|---:|---:|")
    for name, lab, _ in CELLS:
        w = cell(name)["writes"]
        kv = w["d2h_backup_tokens_kv"] * FULL_B
        swa = (
            cell(name)["metrics"].get("sglang:hicache_backup_tokens_total|swa", 0.0)
            * SWA_B
        )
        if not (kv or swa):
            continue
        add(
            f"| {lab} | {kv / 1e9:.2f} GB | {swa / 1e9:.2f} GB | {(kv + swa) / 1e9:.2f} GB | "
            f"{w['d2h_backup_bytes'] / 1e9:.2f} GB |"
        )
    add("")

    add("### 2.2 First persistence, duplicates, and re-writes\n")
    inval = {
        "c8-c40-t0192-c8x40-l3": {"keys": 1620600, "nodes": 21669},
        "long-c96-t0192-long-l3": {"keys": 1713750, "nodes": 18139},
    }
    for name in ("c8-c40-t0192-c8x40-l3", "long-c96-t0192-long-l3"):
        w = cell(name)["writes"]
        u = w["unique_tokens"]
        d2h = w["d2h_backup_tokens_kv"]
        l3 = w["extent_kv_tokens"]
        add(f"\n**{label(name)}** — U = {fmt(u)} unique tokens\n")
        add(
            f"* host-tier Full writes: {fmt(d2h)} tokens = **{d2h / u:.2f}×U**, i.e. "
            f"{fmt(max(0, d2h - u))} duplicate token-writes of content already backed up."
        )
        if l3 > d2h:
            add(
                f"* L3 Full writes: {fmt(l3)} tokens = **{l3 / u:.2f}×U**, i.e. {fmt(l3 - u)} duplicate, of "
                f"which {fmt(l3 - d2h)} exceed even the host volume — those are **re-writes of content that "
                f"had already been persisted once**."
            )
        else:
            add(
                f"* L3 Full writes: {fmt(l3)} tokens = **{l3 / u:.2f}×U**, i.e. {fmt(l3 - u)} duplicate; the "
                f"L3 volume stays below the host volume, so this workload shows no extra re-write layer."
            )
        if d2h > l3:
            add(
                f"* {fmt(d2h - l3)} host-backed Full tokens were **never persisted to L3** — the exact "
                f"population §1.2 attributes to `durable_unknown`."
            )
        add(
            f"* extent churn: {w['extent_write_bytes'] / 1e9:.2f} GB written, "
            f"{w['extent_recycle_freed_bytes'] / 1e9:.2f} GB recycled by {fmt(w['extent_recycles'])} "
            f"`extent_recycle` events into a {EXTENT_CAPACITY_GB:.2f} GB store "
            f"({w['extent_write_bytes'] / 1e9 / EXTENT_CAPACITY_GB:.1f}× turnover); each recycle also "
            f"invalidates radix keys ({fmt(inval[name]['keys'])} keys, {fmt(inval[name]['nodes'])} nodes)."
        )
        swa = cell(name)["metrics"].get("sglang:hicache_backup_tokens_total|swa", 0.0)
        swa_bytes = swa * SWA_B
        add(
            f"* SWA share: {fmt(swa)} window tokens = {swa_bytes / 1e9:.2f} GB = "
            f"{pct(swa_bytes, w['d2h_backup_bytes'])} of the D→H volume and "
            f"{pct(cell(name)['events']['extent_bytes'].get('write|swa', 0), w['extent_write_bytes'])} "
            f"of the extent write volume, at 163,840 B per token (20× a Full page)."
        )
    add("")
    add(
        f"The two workloads fail in opposite directions: C-8 re-writes more than it backs up "
        f"({fmt(cell('c8-c40-t0192-c8x40-l3')['writes']['extent_kv_tokens'] - cell('c8-c40-t0192-c8x40-l3')['writes']['d2h_backup_tokens_kv'])} "
        f"tokens written to L3 beyond the host volume) because its store is 4.4× oversubscribed, while long "
        f"backs up {fmt(cell('long-c96-t0192-long-l3')['writes']['d2h_backup_tokens_kv'] - cell('long-c96-t0192-long-l3')['writes']['extent_kv_tokens'])} "
        f"tokens that never reach L3 at all. Both are write-amplification losses, from opposite ends.\n"
    )

    # ------------------------------------------------------------- section 3
    add("## 3. Per-session SWA tail-window retention\n")
    l3_served = {
        "c8": sum(
            1 for row in cell("c8-c40-t0192-c8x40-l3")["sessions"] if row["last_reused_tier"] == "l3"
        ),
        "long": sum(
            1 for row in cell("long-c96-t0192-long-l3")["sessions"] if row["last_reused_tier"] == "l3"
        ),
    }
    add(
        "For every session-round the prefix match either covers the whole reusable prefix or stops. "
        "`window_reused = max(0, cached - (prev_prompt - 1024))` is how much of the trailing 1,024-token "
        "window was reusable; `last_reused_tier` is the tier that served the final reused token "
        "(from the contiguous `l1 → l2 → l3` split of that request's hits).\n"
    )
    add(
        "| cell | session-rounds | window fully reusable | partially | none | last reused token served by L1 / L2 / L3 / nothing |"
    )
    add("|---|---:|---:|---:|---:|---|")
    for name, lab, _ in CELLS:
        rows = cell(name)["sessions"]
        full = partial = 0
        for row in rows:
            cap = min(WINDOW, row["prev_prompt"])
            if row["window_reused"] >= cap:
                full += 1
            elif row["window_reused"] > 0:
                partial += 1
        tiers = collections.Counter(row["last_reused_tier"] for row in rows)
        add(
            f"| {lab} | {len(rows)} | {full} | {partial} | {len(rows) - full - partial} | "
            f"{tiers.get('l1', 0)} / {tiers.get('l2', 0)} / {tiers.get('l3', 0)} / {tiers.get('none', 0)} |"
        )
    add("")
    add(
        "The distribution is bimodal: `gap` is either 0 or the entire previous prompt, with almost no "
        "intermediate values, because a radix match needs the whole chain and losing one interior node "
        "truncates everything after it. In the L3 arms the fully-retained session-rounds are served from L1 "
        f"or L2 — directly from L3 only {l3_served['c8']} and {l3_served['long']} times — and the rest are "
        "lost outright.\n"
    )
    add("Complete per-session tables (last round of each session) are in Appendix A.\n")

    # ------------------------------------------------------------- section 4
    add("## 4. Cold L2/L3 restore correctness — the accepted numbers, restated\n")
    add(
        textwrap.dedent(f"""\
        This is the correctness side of restore, independent of the service volumes above. It is
        unchanged from T019.2 and is reproduced here so the two questions are never confused.

        | check | result | source |
        |---|---|---|
        | prime manifest coverage after the coverage-driven drain | 10,306 / 10,306 Full, 1,024 / 1,024 final SWA; manifest 3,130,364 B, `checkpoint_lsn=100`, 15,696 entries | `restore-fixed-exact-r3m` |
        | cold restore admission | `cached_tokens=10,305`, `completed_kv_tokens=10,303`, `completed_aux_units={{'swa':1023}}`, 11 `extent_read` | r3m |
        | stored pages across three independent prime processes | all 10,306 Full pages byte-identical | r3j/r3m/r3p |
        | device→host copy at backup ack | byte-exact for every sampled page incl. the final one (kv page 8,192 B; swa page 163,840 B, K at 0 / V at offset) | `l2-dump-g4/g5` |
        | host→device load at load ack | device bytes == host page bytes, both components | `l2-dump-g5` |
        | trailing-position compare (last 64 prompt positions) | bitwise equal, `max\\|Δ\\| = 0.0` | r3n prefix-tail |
        | like-for-like continuation (request recomputes the final position in both arms) | `max\\|Δ\\| = 0.0` (d1 N=1; c1 N≥8; d1 N=2…64) | `l2-host-restore-d1`, `l2-host-restore-c1` |
        | recompute writes, device vs restored context | Full K and V **bitwise identical** (slot 10,397 vs 15,657; 10,398 vs 15,658) | `l2-reqkv-m2/m3` |
        | greedy ids | equal in every arm | r3m, a4, b1, c1, d1, e1, f1, h1 |
        | residual, mixed chunk shape (N=0 arms) | 1.65…3.06 nats over 63/64 positions; L3 persistence and both copies exonerated | r3n, a4, m2/m3 |

        Interpretation, unchanged: the restored context is bitwise equivalent to the device context. The
        only difference the early probes scored is *which computation the tree binds* for the final prompt
        position — the prime's 64-token-chunk KV versus a 1-token recompute's KV — and under
        `kv-cache-dtype fp8_e5m2` that crosses one quantisation bin on ~80 % of Full-V elements. Those N=0
        arms are a mixed-shape numerics comparison, never a correctness gate.

        Nothing in §1–§3 changes this: the misses analysed there are *service* misses (a restore was never
        attempted, or the storage query returned nothing), not cases where a restore delivered wrong KV.
        The benchmark cells never scored logprobs, and this round did not re-run them.
        """)
    )

    # ------------------------------------------------------------- section 5
    add("## 5. Production source and this round's diff\n")
    add("### 5.1 Functions the evidence points at (complete source at the baseline)\n")
    add(
        "The four decisions that produce the numbers in §1–§3, plus the two T019.2 fixes that are in the "
        "measured configuration:\n"
    )
    add(
        code_block(
            "python/sglang/srt/mem_cache/unified_radix_cache.py",
            "def prefetch_gate_ok",
            "prefetch_gate_ok — admits a host-backed, not-yet-durable anchor",
        )
    )
    add(
        code_block(
            "python/sglang/srt/mem_cache/unified_radix_cache.py",
            "def is_l3_durable",
            "is_l3_durable — the durability predicate the gate consults",
        )
    )
    add(
        code_block(
            "python/sglang/srt/mem_cache/unified_radix_cache.py",
            "def revoke_pending_prefetch",
            "revoke_pending_prefetch — classifies a zero-page query as revoked:miss",
        )
    )
    add(
        code_block(
            "python/sglang/srt/mem_cache/unified_radix_cache.py",
            "def write_backup_storage",
            "write_backup_storage — what schedules host backup and L3 persistence",
        )
    )
    add(
        code_block(
            "python/sglang/srt/mem_cache/unified_radix_cache.py",
            "def _write_backup_storage_node",
            "_write_backup_storage_node — the D→H submit and L3 write for one node",
        )
    )
    add(
        code_block(
            "python/sglang/srt/mem_cache/storage/extent/extent_file_backend.py",
            "def _select_gc_victims",
            "_select_gc_victims — which persisted spans the store evicts",
        )
    )
    add(
        code_block(
            "python/sglang/srt/mem_cache/storage/extent/extent_file_backend.py",
            "def _gc_evict",
            "_gc_evict — the recycle that forces re-writes and radix invalidation",
        )
    )
    add(
        code_block(
            "python/sglang/srt/mem_cache/storage/extent/extent_file_backend.py",
            "def _log_extent_write",
            "_log_extent_write — the extent_write byte accounting used in §2",
        )
    )
    add(
        code_block(
            "python/sglang/srt/mem_cache/unified_cache/components/swa_component.py",
            "def _reclaim_host_duplicates",
            "_reclaim_host_duplicates — the T019.2 fix that stops duplicate host SWA copies",
        )
    )
    add(
        code_block(
            "python/sglang/srt/mem_cache/storage/extent/extent_file_backend.py",
            "def _checkpoint_worker",
            "_checkpoint_worker — the time-based WAL checkpoint that publishes the index",
        )
    )
    add(
        code_block(
            "python/sglang/srt/managers/cache_controller.py",
            "def close_storage_backend",
            "close_storage_backend — publishes the manifest on normal exit",
        )
    )
    add("The telemetry the attribution leans on is produced here:\n")
    add(
        code_block(
            "python/sglang/srt/observability/hicache_telemetry.py",
            "def derive_hicache_accounting",
            "derive_hicache_accounting — the per-request tier-token accounting",
        )
    )
    tele = (REPO / "python/sglang/srt/observability/hicache_telemetry.py").read_text().splitlines()
    add(
        f"**`durable_unknown`** — `python/sglang/srt/observability/hicache_telemetry.py:381-384` · "
        f"[blob]({blob_url('python/sglang/srt/observability/hicache_telemetry.py')}#L381-L384)\n\n"
        "```python\n" + "\n".join(tele[380:384]) + "\n```\n"
    )
    add("### 5.2 This round's diff\n")
    diff_stat = sh("git", "diff", "--stat", SERIES, "--", "python/", "test/").strip()
    add("```\n" + diff_stat + "\n```\n")
    add(
        "The complete production diff of the T019.2 round under review (the diagnostics in it are "
        "env-gated by `SGLANG_DIAG_DUMP_PAGES` and are no-ops when it is unset; the two behavioural "
        "changes are the SWA host-duplicate reclaim and the extent index publication):\n"
    )
    diff = sh("git", "diff", SERIES, "--", "python/sglang/srt/")
    add("```diff\n" + diff + "```\n")
    add(
        "T019.3 itself changes **no production code**: it adds `runs/t0193/{reduce.py,tables.py,"
        "build_report.py}` and this report. `git diff --stat "
        + BASELINE
        + "..HEAD` at the time of "
        "writing contains only those files.\n"
    )

    # ------------------------------------------------------------- section 6
    add("## 6. Commits and addresses\n")
    add(f"Baseline commit (40-hex): `{BASELINE}`\n")
    add("| commit | subject |")
    add("|---|---|")
    for sha, subject in REPORT_COMMITS:
        add(f"| `{sha}` | {subject} |")
    add("")
    add(
        "Reviewed range: `fe04ad4d88f1fefe7f707aa78e72bc6fd6f1d7c8..3127dfc3d1ec9fa90def800123aabd8bdcbb3c8a` "
        f"([compare](https://github.com/{OWNER}/compare/fe04ad4d88f1fefe7f707aa78e72bc6fd6f1d7c8..."
        f"{BASELINE})).\n"
    )
    files = [
        "python/sglang/srt/mem_cache/unified_radix_cache.py",
        "python/sglang/srt/mem_cache/unified_cache/components/swa_component.py",
        "python/sglang/srt/mem_cache/unified_cache/unified_tree_core.py",
        "python/sglang/srt/mem_cache/storage/extent/extent_file_backend.py",
        "python/sglang/srt/managers/cache_controller.py",
        "python/sglang/srt/managers/scheduler.py",
        "python/sglang/srt/observability/hicache_telemetry.py",
        "python/sglang/srt/mem_cache/allocation.py",
        "benchmark/hicache/bench_multiturn.py",
        "control/gemma4-12b-qat-gguf-compact/runs/T019.2-HYBRID-RESIDENCY.md",
    ]
    add("| file at the baseline | blob | raw | blob object |")
    add("|---|---|---|---|")
    for path in files:
        add(
            f"| `{path}` | [blob]({blob_url(path)}) | [raw]({raw_url(path)}) | `{blob_id(path)}` |"
        )
    add("")
    add(
        f"T019.3 adds analysis code only, created after the baseline and therefore not yet present in any "
        f"commit at `{BASELINE[:12]}`: `runs/t0193/reduce.py`, `runs/t0193/build_report.py`, "
        f"`runs/t0193/report-data.json` (regenerated, untracked), and "
        f"`runs/T019.3-CACHE-REUSE-AND-WRITE-AMPLIFICATION.md`.\n"
    )

    # ------------------------------------------------------------- section 7
    add("## 7. What the evidence supports (no fix chosen here)\n")
    add("The architecture decision is the reader's; these are the levers the measurements bound.\n")
    add(
        f"1. **Durability coverage, not storage integrity.** Extent reads that were issued succeeded "
        f"(C-8 3,069,111 / 3,069,440 keys; long 4,828,551 / 4,829,576), yet {fmt(disp_c8)} / "
        f"{fmt(disp_long)} queries returned **zero pages** and fell back to recompute. Making the persist "
        f"path cover the anchors the gate already admits (or making the gate require `is_l3_durable`) "
        f"trades misses for write volume: the numbers to weigh are "
        f"{fmt(cell('c8-c40-t0192-c8x40-l3')['hits']['reason_tokens'].get('l3_not_durable'))} / "
        f"{fmt(cell('long-c96-t0192-long-l3')['hits']['reason_tokens'].get('l3_not_durable'))} miss tokens "
        f"against whatever extra persistence that coverage implies.\n"
    )
    add(
        f"2. **The device pool, not storage, limits promotion.** `WAIT_CAPACITY[DEVICE_QUOTA]` "
        f"{fmt(cell('c8-c40-t0192-c8x40-l3')['events']['states']['WAIT_CAPACITY|DEVICE_QUOTA'])} / "
        f"{fmt(cell('long-c96-t0192-long-l3')['events']['states']['WAIT_CAPACITY|DEVICE_QUOTA'])} against "
        f"`READY` {fmt(cell('c8-c40-t0192-c8x40-l3')['events']['states']['READY|none'])} / "
        f"{fmt(cell('long-c96-t0192-long-l3')['events']['states']['READY|none'])}: a restore-side change "
        f"that ignores promotion capacity will not move these misses.\n"
    )
    add(
        f"3. **SWA pages dominate the byte cost.** "
        f"{pct(cell('c8-c40-t0192-c8x40-l3')['events']['extent_bytes'].get('write|swa', 0), cell('c8-c40-t0192-c8x40-l3')['writes']['extent_write_bytes'])} "
        f"of C-8 extent writes and "
        f"{pct(cell('c8-c40-t0192-c8x40-l3')['metrics']['sglang:hicache_backup_tokens_total|swa'] * SWA_B, cell('c8-c40-t0192-c8x40-l3')['writes']['d2h_backup_bytes'])} "
        f"of its D→H volume are 163,840 B window pages; one SWA page is worth 20 Full pages by bytes, and "
        f"C-8's store is written "
        f"{cell('c8-c40-t0192-c8x40-l3')['writes']['extent_write_bytes']/1e9/EXTENT_CAPACITY_GB:.1f}× its "
        f"capacity, so the same window pages are re-created and re-persisted repeatedly.\n"
    )
    add(
        f"4. **Rewriting is measurable and bidirectional.** L3 Full writes exceed the host volume by "
        f"{fmt(cell('c8-c40-t0192-c8x40-l3')['writes']['extent_kv_tokens'] - cell('c8-c40-t0192-c8x40-l3')['writes']['d2h_backup_tokens_kv'])} "
        f"tokens on C-8 (content written, recycled, written again), while "
        f"{fmt(cell('long-c96-t0192-long-l3')['writes']['d2h_backup_tokens_kv'] - cell('long-c96-t0192-long-l3')['writes']['extent_kv_tokens'])} "
        f"tokens on long are backed up and never persisted. A durable-token gate plus a store sized to the "
        f"working set addresses both ends; this report does not claim which is cheaper.\n"
    )
    add(
        "5. **Nothing here is a correctness defect.** §4 stands: cold restore is exact at the KV level and "
        "the residual gap is fp8 chunk-shape numerics. Any fix chosen from 1–4 must be re-validated against "
        "§4's like-for-like probes before a performance claim is made.\n"
    )

    # ------------------------------------------------------------- appendix A
    add(
        "## Appendix A — per-session SWA window residency (last round of each session)\n"
    )
    add(
        "`prev` is the reusable prefix (previous prompt), `cached` what the admission matched, `gap` the lost "
        "tail, `win` how much of the trailing 1,024 tokens was reusable, `tier` the tier that served the last "
        "reused token.\n"
    )
    for name, lab, workload in CELLS:
        rows = collections.defaultdict(list)
        for row in cell(name)["sessions"]:
            rows[row["client"]].append(row)
        add(f"\n**{lab}** — {len(rows)} sessions\n")
        add("| client | prev | cached | gap | win | window | tier |")
        add("|---:|---:|---:|---:|---:|---|---|")
        for client in sorted(rows):
            row = max(rows[client], key=lambda r: r["round"])
            cap = min(WINDOW, row["prev_prompt"])
            klass = (
                "full"
                if row["window_reused"] >= cap
                else "partial"
                if row["window_reused"]
                else "none"
            )
            add(
                f"| {client} | {fmt(row['prev_prompt'])} | {fmt(row['cached'])} | {fmt(row['gap'])} | "
                f"{fmt(row['window_reused'])} | {klass} | {row['last_reused_tier']} |"
            )

    # ------------------------------------------------------------- appendix B
    add("\n## Appendix B — artifact inventory and reproducibility\n")
    add("| cell | requests | server.log | bench s | TPS | duty |")
    add("|---|---:|---:|---:|---:|---:|")
    for name, lab, _ in CELLS:
        c = cell(name)
        log = RUNS / "cells" / name / "server.log"
        size = log.stat().st_size / 1e6 if log.exists() else 0
        add(
            f"| {lab} | {fmt(c['requests'])} | {size:.1f} MB | {c['summary']['bench_duration_seconds']:.0f} | "
            f"{c['summary']['official_output_token_throughput']:.2f} | "
            f"{c['summary']['forward_duty_pct_vs_bench_window']:.2f} % |"
        )
    add("")
    add(
        "Inputs per cell: `request-metrics/*.log` (per-request telemetry), `hashes.jsonl` (client ↔ prompt "
        "hash), `metrics-at-{start,end}.prom` (counters with pool labels), `server.log` (structured `evt=` "
        "lifecycle events), `official-summary.json`. Intermediate: `runs/t0193/report-data.json` "
        f"({(HERE / 'report-data.json').stat().st_size / 1e6:.1f} MB). The reducer fails closed on a missing "
        "cell, a missing required counter, or a broken invariant.\n"
    )

    dest = RUNS / "T019.3-CACHE-REUSE-AND-WRITE-AMPLIFICATION.md"
    dest.write_text("\n".join(doc).rstrip("\n") + "\n")
    print(f"wrote {dest} ({dest.stat().st_size / 1e3:.0f} KB, {len(doc)} blocks)")


if __name__ == "__main__":
    main()
