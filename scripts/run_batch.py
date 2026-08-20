"""Crash-contained batch execution and aggregation for Arm A."""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
import traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from ngc_ifc import AGENT, ARM, MACHINE, SEED
from ngc_ifc.pipeline import write_failure_outputs
from ngc_ifc.reports import read_csv, write_batch_report
from ngc_ifc.util import git_commit, load_manifest_for, manifest_match


DEFAULT_CORPUS = Path(r"C:\Users\Casper\OneDrive\Masaüstü\katlanlama\corpus\real_world_ifc")


def parse_args() -> argparse.Namespace:
    """Parse the crash-proof batch CLI."""
    parser = argparse.ArgumentParser(description="Run Arm A on every IFC in a corpus")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--output-root", type=Path, default=ROOT / "results")
    parser.add_argument("--budget", type=int, default=12)
    parser.add_argument("--layer2-method", choices=("betweenness", "leiden"), default="betweenness")
    parser.add_argument("--timeout", type=float, default=600.0)
    parser.add_argument("--element-timeout", type=float, default=30.0)
    return parser.parse_args()


def _flat_stamp(row: dict[str, Any], budget: int) -> dict[str, Any]:
    stamp = row.pop("stamp", {}) if isinstance(row.get("stamp"), dict) else {}
    return {
        "arm": stamp.get("arm", ARM), "agent": stamp.get("agent", AGENT),
        "machine": stamp.get("machine", MACHINE),
        "date": stamp.get("date", datetime.now(timezone.utc).isoformat()),
        "git_commit": stamp.get("commit", git_commit(ROOT)),
        "seed": stamp.get("seed", SEED), "budget": stamp.get("budget", budget),
        **row,
    }


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """Write a stamped UTF-8 CSV with a stable union of row columns."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("arm,agent,machine,date,git_commit,seed,budget\n", encoding="utf-8-sig")
        return
    fields = list(rows[0])
    for row in rows[1:]:
        fields.extend(key for key in row if key not in fields)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _run_one(
    model_path: Path,
    output_dir: Path,
    corpus: Path,
    budget: int,
    method: str,
    timeout_s: float,
    element_timeout_s: float,
    manifest_ok: bool,
) -> dict[str, Any]:
    """Run one model in a subprocess so a native crash cannot abort the batch."""
    command = [
        sys.executable, "-u", "-m", "ngc_ifc.cli", str(model_path),
        "--output", str(output_dir), "--corpus", str(corpus),
        "--budget", str(budget), "--layer2-method", method,
        "--element-timeout", str(element_timeout_s),
    ]
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True,
            timeout=timeout_s, errors="replace",
        )
        if completed.stdout.strip():
            print(completed.stdout.strip(), flush=True)
        if completed.stderr.strip():
            print(completed.stderr.strip(), file=sys.stderr, flush=True)
        summary_path = output_dir / "run_summary.json"
        if summary_path.exists():
            return json.loads(summary_path.read_text(encoding="utf-8"))
        error = RuntimeError(f"worker exited {completed.returncode} without run_summary.json")
        return write_failure_outputs(
            model_path, output_dir, corpus.name, manifest_ok, budget, method,
            error, f"stdout:\n{completed.stdout}\n\nstderr:\n{completed.stderr}",
            time.perf_counter() - started,
        )
    except subprocess.TimeoutExpired as error:
        return write_failure_outputs(
            model_path, output_dir, corpus.name, manifest_ok, budget, method,
            error, traceback.format_exc(), time.perf_counter() - started,
        )
    except BaseException as error:
        return write_failure_outputs(
            model_path, output_dir, corpus.name, manifest_ok, budget, method,
            error, traceback.format_exc(), time.perf_counter() - started,
        )


def _fault_for(model: str, manifest_index: dict[str, Any]) -> str:
    return str(manifest_index.get(model, {}).get("fault", "none"))


def _write_robustness(batch_dir: Path, rows: list[dict[str, Any]], index: dict[str, Any], budget: int) -> None:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[_fault_for(str(row["model"]), index)].append(row)
    output = []
    for fault, values in sorted(grouped.items()):
        failed = [row for row in values if row["status"] == "failed"]
        degraded = [row for row in values if row["status"] != "failed" and str(row.get("degraded", "")).lower() == "true"]
        succeeded = len(values) - len(failed) - len(degraded)
        errors = Counter(str(row.get("error_type") or "none") for row in failed)
        dominant = errors.most_common(1)[0][0] if errors else "none"
        output.append(_flat_stamp({
            "fault_type": fault, "processed": len(values), "succeeded": succeeded,
            "degraded": len(degraded), "failed": len(failed),
            "dominant_error_type": dominant,
        }, budget))
    _write_csv(batch_dir / "robustness_summary.csv", output)


def _merge_sensitivity(batch_dir: Path, output_root: Path, summaries: list[dict[str, Any]], budget: int) -> None:
    path = batch_dir / "budget_sensitivity.csv"
    existing = read_csv(path)
    keys_this_run = {(str(row["corpus"]), str(row["model"])) for row in summaries}
    preserved = [row for row in existing if (row.get("corpus", ""), row.get("model", "")) not in keys_this_run]
    new_rows: list[dict[str, Any]] = []
    for summary in summaries:
        metrics_path = output_root / Path(summary["model"]).stem / "metrics.json"
        if not metrics_path.exists():
            continue
        metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        for item in metrics.get("budget_sensitivity", []):
            new_rows.append(_flat_stamp(item, int(item["budget"])))
    _write_csv(path, [*preserved, *new_rows])


def _draw_batch_figures(batch_dir: Path, output_root: Path) -> None:
    """Draw the four required batch small multiples from CSV/JSON results."""
    real = read_csv(batch_dir / "batch_real_world.csv")
    stress = read_csv(batch_dir / "batch_stress.csv")
    rows = [*real, *stress]
    fig, axes = plt.subplots(2, 2, figsize=(14, 10), constrained_layout=True)

    size_data, labels = [], []
    for row in real:
        path = output_root / Path(row["model"]).stem / "C3_decomposition.json"
        if path.exists():
            payload = json.loads(path.read_text(encoding="utf-8"))
            values = [int(item["n_spaces"]) for item in payload.get("subgraphs", [])]
            if values:
                size_data.append(values)
                labels.append(Path(row["model"]).stem[:18])
    if size_data:
        axes[0, 0].boxplot(size_data, tick_labels=labels, showmeans=True)
        axes[0, 0].tick_params(axis="x", rotation=30, labelsize=7)
    axes[0, 0].set_title("Final subgraph-size distributions")
    axes[0, 0].set_ylabel("spaces")

    for collection, label, color in ((real, "real", "#2b8cbe"), (stress, "stress", "#e34a33")):
        x, y = [], []
        for row in collection:
            doors = float(row.get("doors") or 0)
            x.append(float(row.get("file_size_bytes") or 0) / 1e6)
            y.append(float(row.get("doors_two_endpoints") or 0) / doors if doors else 0.0)
        axes[0, 1].scatter(x, y, label=label, alpha=0.65, color=color)
    axes[0, 1].set_title("Geometric two-endpoint coverage vs file size")
    axes[0, 1].set_xlabel("file size (MB)")
    axes[0, 1].set_ylabel("two-endpoint fraction")
    axes[0, 1].legend(frameon=False)

    for collection, label, color in ((real, "real", "#238b45"), (stress, "stress", "#756bb1")):
        axes[1, 0].scatter(
            [float(row.get("weighted_modularity") or 0) for row in collection],
            [float(row.get("nmi_storey") or 0) for row in collection],
            label=label, alpha=0.65, color=color,
        )
    axes[1, 0].set_title("Natural modularity vs agreement with storeys")
    axes[1, 0].set_xlabel("weighted modularity")
    axes[1, 0].set_ylabel("NMI vs storey")
    axes[1, 0].legend(frameon=False)

    robust = read_csv(batch_dir / "robustness_summary.csv")
    if robust:
        faults = [row["fault_type"] for row in robust]
        succeeded = [int(row["succeeded"]) for row in robust]
        degraded = [int(row["degraded"]) for row in robust]
        failed = [int(row["failed"]) for row in robust]
        axes[1, 1].bar(faults, succeeded, label="succeeded", color="#74c476")
        axes[1, 1].bar(faults, degraded, bottom=succeeded, label="degraded", color="#fec44f")
        axes[1, 1].bar(faults, failed, bottom=[a + b for a, b in zip(succeeded, degraded)], label="failed", color="#ef3b2c")
        axes[1, 1].tick_params(axis="x", rotation=35, labelsize=7)
        axes[1, 1].legend(frameon=False, fontsize=8)
    axes[1, 1].set_title("Stress outcomes by injected fault")
    axes[1, 1].set_ylabel("models")
    fig.suptitle("Arm A batch evidence", fontsize=16)
    fig.savefig(batch_dir / "batch_figures.png", dpi=160)
    plt.close(fig)


def main() -> int:
    args = parse_args()
    corpus = args.corpus.resolve()
    if not corpus.exists():
        raise FileNotFoundError(corpus)
    output_root = args.output_root.resolve()
    batch_dir = output_root / "batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    _, manifest_index = load_manifest_for(corpus)
    models = sorted(corpus.rglob("*.ifc"), key=lambda path: str(path.relative_to(corpus)).lower())
    summaries = []
    for index, model_path in enumerate(models, start=1):
        verified = manifest_match(model_path, manifest_index)
        print(f"[{index}/{len(models)}] {model_path.name} manifest_ok={verified}", flush=True)
        summary = _run_one(
            model_path, output_root / model_path.stem, corpus,
            args.budget, args.layer2_method, args.timeout,
            args.element_timeout, verified,
        )
        summary["fault_type"] = _fault_for(model_path.name, manifest_index)
        summaries.append(summary)
    rows = [_flat_stamp(dict(summary), args.budget) for summary in summaries]
    name = "real_world" if corpus.name == "real_world_ifc" else ("stress" if corpus.name == "stress_ifc" else corpus.name)
    _write_csv(batch_dir / f"batch_{name}.csv", rows)
    if corpus.name == "stress_ifc":
        _write_robustness(batch_dir, rows, manifest_index, args.budget)
    _merge_sensitivity(batch_dir, output_root, summaries, args.budget)
    _draw_batch_figures(batch_dir, output_root)
    write_batch_report(batch_dir)
    failed = sum(row["status"] == "failed" for row in rows)
    print(f"Completed {len(rows)} models; failed={failed}; CSV={batch_dir / f'batch_{name}.csv'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
