"""End-to-end single-model execution and failure artifact generation."""

from __future__ import annotations

import time
import traceback
from collections import Counter
from pathlib import Path
from typing import Any

import ifcopenshell
import psutil

from .decomposition import decomposition_payload, decompose
from .graph import build_geometric_graph
from .metrics import partition_metrics, stability_check
from .reports import write_model_report
from .util import git_commit, json_dump, load_manifest_for, manifest_match, stamp
from .visualize import draw_stage_a, draw_stage_bc


def failure_payload(
    model_path: Path,
    corpus_name: str,
    manifest_ok: bool,
    budget: int,
    method: str,
    error: BaseException,
    trace: str,
) -> dict[str, Any]:
    """Build a schema-valid failed C3 payload."""
    return {
        "stamp": stamp(budget), "model": model_path.name, "corpus": corpus_name,
        "manifest_ok": bool(manifest_ok), "method": "natural_geometric",
        "budget": budget, "layer2_method": method, "status": "failed",
        "error": {"type": type(error).__name__, "message": str(error), "traceback": trace},
        "subgraphs": [], "cut_set": [], "quotient_edges": [], "edges": [],
        "unassigned_spaces": [],
        "coverage": {"doors_total": 0, "doors_two_endpoints": 0, "doors_one_endpoint": 0, "doors_zero_endpoints": 0},
    }


def write_failure_outputs(
    model_path: Path,
    output_dir: Path,
    corpus_name: str,
    manifest_ok: bool,
    budget: int,
    method: str,
    error: BaseException,
    trace: str | None = None,
    runtime_s: float = 0.0,
) -> dict[str, Any]:
    """Write C3, A3, summary, and report even when parsing or processing fails."""
    output_dir.mkdir(parents=True, exist_ok=True)
    trace = trace or traceback.format_exc()
    payload = failure_payload(model_path, corpus_name, manifest_ok, budget, method, error, trace)
    json_dump(output_dir / "C3_decomposition.json", payload)
    json_dump(output_dir / "A3_graph_stats.json", {"stamp": payload["stamp"], "model": model_path.name, "status": "failed", "error": payload["error"]})
    summary = {
        "stamp": payload["stamp"], "model": model_path.name, "corpus": corpus_name,
        "file_size_bytes": model_path.stat().st_size if model_path.exists() else 0,
        "manifest_ok": manifest_ok, "status": "failed", "runtime_s": runtime_s,
        "error_type": type(error).__name__, "error": str(error), "schema_version": "",
        "authoring_tool": "", "entity_count": 0, "spaces": 0, "doors": 0,
        "storeys": 0, "unit": "", "peak_memory_mb": 0.0,
        "doors_two_endpoints": 0, "doors_one_endpoint": 0, "doors_zero_endpoints": 0,
        "subgraphs": 0, "size_min": 0, "size_median": 0, "size_max": 0,
        "cut_set_size": 0, "cut_doors": 0, "cut_spaces": 0, "cut_verticals": 0,
        "weighted_modularity": 0.0, "mean_conductance": 0.0,
        "nmi_storey": 0.0, "ari_storey": 0.0, "stability_ari": 0.0,
        "elements_failed_to_mesh": 0, "spaces_derived": 0, "space_boundaries": 0,
        "degraded": True,
    }
    json_dump(output_dir / "run_summary.json", summary)
    report = [
        f"# Report — {model_path.name}", "", "> [!WARNING]", "> Model processing failed; empty schema-valid artifacts were emitted.", "",
        "## Provenance", "", f"Arm A / Codex; commit `{payload['stamp']['commit']}`; manifest verified `{manifest_ok}`; budget `{budget}`.", "",
        "## Error", "", f"**{type(error).__name__}:** {error}", "", "```text", trace, "```", "",
        "No graph or cut claims can be made for this model.",
    ]
    output_dir.joinpath("REPORT.md").write_text("\n".join(report), encoding="utf-8")
    return summary


def _expected_text(corpus_dir: Path, model_path: Path) -> str | None:
    expected = corpus_dir.parent / "expected" / f"{model_path.stem}.md"
    return expected.read_text(encoding="utf-8") if expected.exists() else None


def run_model(
    model_path: Path,
    output_dir: Path,
    corpus_dir: Path,
    budget: int = 12,
    method: str = "betweenness",
    element_timeout_s: float = 30.0,
) -> dict[str, Any]:
    """Run Stage A → B → C, metrics, figures, and report for one IFC model."""
    started = time.perf_counter()
    process = psutil.Process()
    initial_rss = process.memory_info().rss
    _, manifest_index = load_manifest_for(corpus_dir)
    manifest_ok = manifest_match(model_path, manifest_index)
    model = ifcopenshell.open(str(model_path))
    bundle = build_geometric_graph(model, model_path, element_timeout_s=element_timeout_s)
    commit = git_commit()
    result_stamp = stamp(budget, commit)
    output_dir.mkdir(parents=True, exist_ok=True)
    stats_payload = {
        "stamp": result_stamp, "manifest_ok": manifest_ok, **bundle.stats,
        "access_elements": [bundle.elements[element_id] for element_id in sorted(bundle.elements)],
    }
    json_dump(output_dir / "A3_graph_stats.json", stats_payload)
    draw_stage_a(bundle, output_dir)
    result = decompose(bundle, budget=budget, method=method)
    json_dump(output_dir / "B3_layer1_report.json", {"stamp": result_stamp, **result.layer1})
    draw_stage_bc(bundle, result, output_dir)

    fewer = bundle.stats["doors_one_endpoint"] + bundle.stats["doors_zero_endpoints"]
    warnings = []
    if bundle.stats["doors_total"] and fewer / bundle.stats["doors_total"] > 0.30:
        warnings.append("Pathological endpoint coverage: more than 30% of doors have fewer than two space endpoints.")
    if bundle.stats["space_boundaries_total"] == 0:
        warnings.append("No IfcRelSpaceBoundary entities exist; geometric matches cannot be corroborated.")
    if bundle.stats["unit_assumed"]:
        warnings.append("Length unit missing or unparseable; metres were assumed.")
    if bundle.stats["elements_failed_to_mesh"]:
        warnings.append(f"{bundle.stats['elements_failed_to_mesh']} elements failed to mesh; see A3_graph_stats.json.")
    if bundle.stats["spaces_meshed"] + bundle.stats["spaces_derived_geometrically"] == 0:
        warnings.append("No usable represented or derived spaces were found.")
    status = "warning" if warnings else "ok"
    payload = decomposition_payload(bundle, result, model_path.name, corpus_dir.name, manifest_ok, budget, method, result_stamp, status)
    json_dump(output_dir / "C3_decomposition.json", payload)
    metrics = partition_metrics(bundle, result)
    metrics["stability"] = stability_check(bundle, result, budget, method, repeats=10, seed=0)
    sensitivity = []
    for sweep_budget in (8, 12, 20):
        sweep = decompose(bundle, budget=sweep_budget, method=method)
        sweep_metrics = partition_metrics(bundle, sweep)
        sensitivity.append({
            "stamp": stamp(sweep_budget, commit), "model": model_path.name,
            "corpus": corpus_dir.name, "budget": sweep_budget,
            "subgraphs": len(sweep.groups), **sweep_metrics,
        })
    metrics["budget_sensitivity"] = sensitivity
    json_dump(output_dir / "metrics.json", {"stamp": result_stamp, **metrics})
    write_model_report(output_dir, bundle, result, payload, metrics, warnings, _expected_text(corpus_dir, model_path))

    runtime = time.perf_counter() - started
    sizes = sorted(len(group) for group in result.groups)
    cut_kinds = Counter(cut["kind"] for cut in payload["cut_set"])
    degraded = not payload["edges"] or not payload["subgraphs"] or (
        bundle.stats["doors_total"] > 0 and bundle.stats["doors_two_endpoints"] / bundle.stats["doors_total"] < 0.2
    )
    summary = {
        "stamp": result_stamp, "model": model_path.name, "corpus": corpus_dir.name,
        "file_size_bytes": model_path.stat().st_size, "manifest_ok": manifest_ok,
        "status": status, "runtime_s": runtime, "error_type": "", "error": "",
        "schema_version": bundle.stats["schema_version"], "authoring_tool": bundle.stats["authoring_tool"],
        "entity_count": bundle.stats["entity_count"], "spaces": len(result.assignment),
        "doors": bundle.stats["doors_total"], "storeys": bundle.stats["storeys"],
        "unit": bundle.stats["detected_unit"],
        "peak_memory_mb": max(initial_rss, process.memory_info().rss) / (1024 * 1024),
        "doors_two_endpoints": bundle.stats["doors_two_endpoints"],
        "doors_one_endpoint": bundle.stats["doors_one_endpoint"],
        "doors_zero_endpoints": bundle.stats["doors_zero_endpoints"],
        "subgraphs": len(result.groups), "size_min": min(sizes, default=0),
        "size_median": sizes[len(sizes) // 2] if sizes else 0, "size_max": max(sizes, default=0),
        "cut_set_size": len(payload["cut_set"]), "cut_doors": cut_kinds["door"],
        "cut_spaces": cut_kinds["space"],
        "cut_verticals": cut_kinds["stair"] + cut_kinds["ramp"] + cut_kinds["lift"],
        **{key: metrics[key] for key in ("weighted_modularity", "mean_conductance", "nmi_storey", "ari_storey")},
        "stability_ari": metrics["stability"]["mean_ari"],
        "elements_failed_to_mesh": bundle.stats["elements_failed_to_mesh"],
        "spaces_derived": bundle.stats["spaces_derived_geometrically"],
        "space_boundaries": bundle.stats["space_boundaries_total"],
        "degraded": degraded,
    }
    json_dump(output_dir / "run_summary.json", summary)
    return summary
