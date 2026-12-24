#!/usr/bin/env python3
"""Locally replay a packaged eval-kit zip with DecBench's installed metrics.

Use a separate Python environment with DecBench and rust-joern installed. DATASET
is a decbench-data download of the kit's config (binaries, cfgs and manifest).
No decompiler runs here. The published source CFGs and code-only variable
matching make this a local comparison, not an official leaderboard score.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from decbench.decompilers.dockerized import split_c_functions
from decbench.evalkit.resolve import AddrLookup
from decbench.models.decompilation import DecompilationResult, DecompilerMetadata, FunctionDecompilation
from decbench.pipeline.evaluate import evaluate_decompilation
from decbench.publish.cfg_export import rebuild_cfg


PERFECT = {"ged": 0, "type_match": 1, "byte_match": 1}


def score(job):
    root, info, tool, entry, text, metrics = job
    binary = root / info["binary_path"]
    lookup = AddrLookup.for_binary(binary)
    snippets = split_c_functions(text)
    functions = {}
    for name, address in entry["functions"].items():
        addr = int(address, 16)
        original = lookup.name_for(addr)
        if original not in info["functions"] or original in functions:
            raise ValueError(f"{entry['anon_binary']} {address}: cannot match this kit to the dataset")
        # As in DecBench's eval-kit ingestion, restore the function's identifier
        # only after decompilation. No other symbols are substituted.
        code = re.sub(r"\b" + re.escape(name) + r"\b", original, snippets[name])
        functions[original] = FunctionDecompilation(name=original, address=addr, decompiled_code=code)
    result = DecompilationResult(binary_path=binary, binary_name=info["binary"], functions=functions,
                                 decompiler=DecompilerMetadata(decompiler_name=tool["name"],
                                                               decompiler_version=tool.get("version")))
    cfgs = {}
    if "ged" in metrics and info.get("source_cfg_path"):
        graphs = json.loads((root / info["source_cfg_path"]).read_text())["functions"]
        cfgs = {name: rebuild_cfg(graphs[name]) for name in functions if name in graphs}
    results = evaluate_decompilation(result, cfgs, metrics)
    rows = {name: {"binary": entry["anon_binary"], "address": hex(fn.address)}
            for name, fn in functions.items()}
    for metric, values in results.items():
        for error in values.errors:
            print(f"{entry['anon_binary']} {metric}: {error}", file=sys.stderr)
        for name, value in values.function_results.items():
            if value.metadata.get("skipped") or value.value is None or not math.isfinite(value.value):
                continue
            rows[name][metric] = value.value
            if metric == "byte_match":
                rows[name]["compiles"] = value.metadata.get("compilable", False)
            if "error" in value.metadata:
                rows[name][metric + "_error"] = value.metadata["error"]
    return list(rows.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("submission", type=Path)
    parser.add_argument("-j", "--jobs", type=int, default=4)
    parser.add_argument("-m", "--metric", action="append", choices=PERFECT)
    parser.add_argument("-o", "--output", type=Path, help="save per-function scores as JSON")
    args = parser.parse_args()
    metrics = args.metric or list(PERFECT)
    with ZipFile(args.submission) as archive:
        payload = json.loads(archive.read("results.json"))
        manifest = args.dataset / "configs" / payload["dataset"] / "manifest.json"
        data = json.loads(manifest.read_text())
        def key(b):
            return b["project"], b["opt"], b["binary"]
        index = {key(b): b for b in data["binaries"]}
        jobs = [(args.dataset, index[key(entry["binary"])], payload["decompiler"], entry,
                 archive.read(file).decode(), metrics) for file, entry in payload["results"].items()]
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = [row for group in pool.map(score, jobs) for row in group]
    if args.output:
        args.output.write_text(json.dumps(rows, indent=2) + "\n")
    print(f"submitted {len(rows)}/{data['function_count']}")
    for metric in metrics:
        values = [r[metric] for r in rows if metric in r]
        print(f"{metric}: {values.count(PERFECT[metric])} perfect, {len(values)} measured")
    if "byte_match" in metrics:
        print(f"compiled after fixup: {sum(bool(r.get('compiles')) for r in rows)}")
    union = sum(any(r.get(m) == PERFECT[m] for m in metrics) for r in rows)
    print(f"perfect on at least one requested metric: {union}/{data['function_count']}")


if __name__ == "__main__":
    main()
