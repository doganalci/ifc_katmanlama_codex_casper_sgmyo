"""Command-line entry point for one Arm A IFC model."""

from __future__ import annotations

import argparse
import traceback
from pathlib import Path

from .pipeline import run_model, write_failure_outputs
from .util import load_manifest_for, manifest_match


DEFAULT_CORPUS = Path(r"C:\Users\Casper\OneDrive\Masaüstü\katlanlama\corpus\real_world_ifc")


def parser() -> argparse.ArgumentParser:
    """Build the single-model CLI parser."""
    result = argparse.ArgumentParser(description="Natural geometric graph-cut of an IFC building (Arm A)")
    result.add_argument("model", type=Path, help="IFC model to process")
    result.add_argument("--output", type=Path, required=True, help="Per-model result directory")
    result.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS, help="Corpus directory (used for manifest verification)")
    result.add_argument("--budget", type=int, default=12)
    result.add_argument("--layer2-method", choices=("betweenness", "leiden"), default="betweenness")
    result.add_argument("--element-timeout", type=float, default=30.0)
    return result


def main() -> int:
    """Run one model, always emitting failure artifacts on an exception."""
    args = parser().parse_args()
    try:
        summary = run_model(args.model, args.output, args.corpus, args.budget, args.layer2_method, args.element_timeout)
        print(f"{args.model.name}: {summary['status']} in {summary['runtime_s']:.2f}s")
        return 0
    except BaseException as error:
        _, index = load_manifest_for(args.corpus)
        manifest_ok = manifest_match(args.model, index) if args.model.exists() else False
        write_failure_outputs(
            args.model, args.output, args.corpus.name, manifest_ok,
            args.budget, args.layer2_method, error, traceback.format_exc(),
        )
        print(f"{args.model.name}: failed ({type(error).__name__}: {error})")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
