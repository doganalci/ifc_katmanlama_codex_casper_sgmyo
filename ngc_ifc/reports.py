"""Markdown reports for individual models and cross-model batches."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from .decomposition import Decomposition
from .graph import GraphBundle


def _fmt(value: Any, digits: int = 3) -> str:
    if value is None:
        return "unknown"
    return f"{value:.{digits}f}" if isinstance(value, float) else str(value)


def write_model_report(
    output_dir: Path,
    bundle: GraphBundle,
    result: Decomposition,
    payload: dict[str, Any],
    metrics: dict[str, Any],
    warnings: list[str],
    expected_text: str | None = None,
) -> None:
    """Write the complete per-model audit report with explicit cut elements."""
    stats = bundle.stats
    stamp = payload["stamp"]
    lines = [f"# Report — {payload['model']}", ""]
    if warnings:
        lines.extend(["> [!WARNING]", "> " + "  ".join(warnings), ""])
    lines.extend([
        "## Provenance", "",
        "| Field | Value |", "|---|---|",
        f"| Arm / agent | {stamp['arm']} / {stamp['agent']} |",
        f"| Machine | {stamp['machine']} |", f"| Date | {stamp['date']} |",
        f"| Git commit | `{stamp['commit']}` |", f"| Seed / budget | {stamp['seed']} / {stamp['budget']} |",
        f"| Manifest verified | {payload['manifest_ok']} |", f"| Status | **{payload['status']}** |", "",
        "## Model descriptors", "",
        f"Schema `{stats['schema_version']}`; authoring tool `{stats.get('authoring_tool') or 'unknown'}`; "
        f"{stats['entity_count']} entities; {stats['storeys']} storeys; unit `{stats['detected_unit']}` "
        f"(scale {stats['length_scale_to_m']} m/model-unit).", "",
        "## Stage A — geometric graph evidence", "",
        "| Measure | Count |", "|---|---:|",
        f"| Doors/openings considered | {stats['doors_total']} |",
        f"| Two endpoints | {stats['doors_two_endpoints']} |",
        f"| One endpoint (EXTERIOR) | {stats['doors_one_endpoint']} |",
        f"| Zero endpoints | {stats['doors_zero_endpoints']} |",
        f"| IFC spaces / geometrically derived | {stats['spaces_ifc']} / {stats['spaces_derived_geometrically']} |",
        f"| Unconnected spaces | {len(stats['spaces_with_no_connection'])} |",
        f"| Connected components | {stats['connected_components']} |",
        f"| Failed meshes | {stats['elements_failed_to_mesh']} |", "",
        f"Geometry found two interior endpoints for {stats['doors_two_endpoints']} of {stats['doors_total']} access openings; "
        f"{stats['doors_one_endpoint']} were interpreted as exterior access and {stats['doors_zero_endpoints']} remained unmatched.", "",
        "Boundary corroboration: " + ", ".join(f"{key}={value}" for key, value in stats["door_boundary_agreement_counts"].items()) + ".", "",
        "![Whole-building graph](A2_graph_overview.png)",
        "*A2: check storey colours, red EXTERIOR diamonds, and whether isolated spaces are plausible.*", "",
    ])
    for image in sorted(output_dir.glob("A1_storey_graph_*.png")):
        lines.extend([f"![Storey geometry]({image.name})", "*A1: check footprints, door squares, vertical triangles, and centroid connections in real plan coordinates.*", ""])

    lines.extend(["## Layer 1 — bridges and articulation points", ""])
    if result.layer1["bridges"]:
        for bridge in result.layer1["bridges"]:
            lines.append(
                f"- {bridge['kind']} `{bridge['element_id']}` “{bridge['name']}”, "
                f"{_fmt(bridge['width_m'], 2)} m — bridge between `{bridge['between_nodes'][0]}` and `{bridge['between_nodes'][1]}`."
            )
    else:
        lines.append("- No collapsed-graph bridges.")
    lines.append("")
    if result.layer1["articulation_points"]:
        for node in result.layer1["articulation_points"]:
            data = bundle.collapsed.nodes[node]
            lines.append(f"- Articulation `{node}` — {data.get('node_type', 'node')} “{data.get('name', node)}”.")
    else:
        lines.append("- No collapsed-graph articulation points.")
    lines.extend([
        "", "Critical bipartite elements: "
        f"doors={', '.join(f'`{item}`' for item in result.layer1['critical_doors']) or 'none'}; "
        f"verticals={', '.join(f'`{item}`' for item in result.layer1['critical_verticals']) or 'none'}; "
        f"corridors={', '.join(f'`{item}`' for item in result.layer1['critical_corridors']) or 'none'}.", "",
        "![Block-cut tree](B1_blockcut_tree.png)",
        "*B1: squares are biconnected blocks and circles are shared articulation nodes.*", "",
    ])
    for image in sorted(output_dir.glob("B2_storey_blocks_*.png")):
        lines.extend([f"![Layer 1 blocks]({image.name})", "*B2: check block colours, thick red bridges, and hatched articulation spaces.*", ""])

    lines.extend(["## Layer 2 — final connected subgraphs", ""])
    for subgraph in payload["subgraphs"]:
        names = [bundle.collapsed.nodes[space_id].get("name", space_id) for space_id in subgraph["space_ids"]]
        lines.append(f"- **{subgraph['id']}** ({subgraph['n_spaces']} spaces; {', '.join(subgraph['storeys']) or 'no storey'}): " + "; ".join(names))
    lines.extend(["", "### Cut set", "", "| ID | Kind | Name | Width (m) | Between |", "|---|---|---|---:|---|"])
    if payload["cut_set"]:
        for cut in payload["cut_set"]:
            lines.append(f"| `{cut['element_id']}` | {cut['kind']} | {cut['name']} | {_fmt(cut['width_m'], 2)} | {', '.join(cut['between'])} |")
    else:
        lines.append("| — | — | No cut elements | — | — |")
    lines.extend([
        "", f"Weighted modularity {_fmt(metrics['weighted_modularity'])}; mean conductance {_fmt(metrics['mean_conductance'])}; "
        f"NMI vs storey {_fmt(metrics['nmi_storey'])}; ARI vs storey {_fmt(metrics['ari_storey'])}; "
        f"door-removal stability ARI {_fmt(metrics['stability']['mean_ari'])}.", "",
    ])
    for image in sorted(output_dir.glob("C1_storey_final_*.png")):
        lines.extend([f"![Final storey partition]({image.name})", "*C1: check that every colour forms a connected final subgraph and no group exceeds the budget.*", ""])
    lines.extend([
        "![Quotient graph](C2_quotient_graph.png)",
        "*C2: check cluster sizes and the named, width-labelled access elements crossing between them.*", "",
        "## Reference expectation", "",
    ])
    if payload["model"] == "Duplex_A_20110907.ifc":
        names = " ".join(cut["name"].lower() for cut in payload["cut_set"])
        held = "stair" in names and any(cut["kind"] == "door" for cut in payload["cut_set"])
        lines.append("The Duplex sanity expectation **held**." if held else "The Duplex sanity expectation **did not hold**; inspect Stage A endpoint evidence before interpreting the cut.")
    else:
        lines.append("The exact reference file `Duplex_A_20110907.ifc` was not this model, so that named sanity expectation is not applicable.")
    if expected_text is not None:
        lines.extend(["", "### User-authored expectation", ""])
        lines.extend([f"> {line}" if line else ">" for line in expected_text.splitlines()])
        lines.extend(["", "Match assessment: endpoint coverage, explicit bridge list, subgraph membership, and cut-set table above provide the point-by-point evidence; no expectation was silently treated as ground truth."])
    lines.extend(["", "## Warnings and anomalies", ""])
    if warnings:
        lines.extend(f"- {warning}" for warning in warnings)
    else:
        lines.append("- None recorded.")
    if stats["mesh_failures"]:
        for failure in stats["mesh_failures"]:
            lines.append(f"- Mesh failure `{failure['global_id']}` ({failure['class']}): {failure['error']} — {failure['message']}")
    output_dir.joinpath("REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_csv(path: Path) -> list[dict[str, str]]:
    """Read a batch CSV if it exists."""
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_batch_report(batch_dir: Path) -> None:
    """Regenerate the cross-model Markdown report from committed CSV evidence."""
    real = read_csv(batch_dir / "batch_real_world.csv")
    stress = read_csv(batch_dir / "batch_stress.csv")
    robustness = read_csv(batch_dir / "robustness_summary.csv")
    sensitivity = read_csv(batch_dir / "budget_sensitivity.csv")
    lines = ["# Batch report — Arm A", "", "This report is generated from the CSV artifacts in this directory.", ""]
    for title, rows in (("Real-world corpus", real), ("Stress corpus", stress)):
        lines.extend([f"## {title}", ""])
        if rows:
            keys = ["model", "status", "schema_version", "spaces", "doors", "doors_two_endpoints", "subgraphs", "cut_set_size", "weighted_modularity", "nmi_storey", "runtime_s"]
            lines.append("| " + " | ".join(keys) + " |")
            lines.append("|" + "---|" * len(keys))
            for row in rows:
                lines.append("| " + " | ".join(str(row.get(key, "")) for key in keys) + " |")
            lines.append("")
            for row in rows:
                coverage = f"{row.get('doors_two_endpoints', 0)}/{row.get('doors', 0)} doors had two endpoints"
                lines.append(f"- **{row.get('model')}**: {row.get('status')}; {coverage}; {row.get('subgraphs', 0)} subgraphs; {row.get('error_type') or 'no fatal error'}.")
        else:
            lines.append("No rows were available for this corpus.")
        lines.append("")
    lines.extend(["## Robustness by fault type", ""])
    if robustness:
        keys = ["fault_type", "processed", "succeeded", "degraded", "failed", "dominant_error_type"]
        lines.append("| " + " | ".join(keys) + " |")
        lines.append("|" + "---|" * len(keys))
        for row in robustness:
            lines.append("| " + " | ".join(str(row.get(key, "")) for key in keys) + " |")
    else:
        lines.append("Stress results were not available.")
    lines.extend([
        "", "![Batch figures](batch_figures.png)",
        "*Small multiples show subgraph sizes, geometric coverage versus file size, natural-partition modularity versus storey NMI, and stress success/degradation by fault.*", "",
        "## Closing analysis", "",
    ])
    succeeded = [row for row in real if row.get("status") in {"ok", "warning"}]
    failed = [row for row in real if row.get("status") == "failed"]
    lines.append(f"The real corpus produced {len(succeeded)} usable runs and {len(failed)} failures. Geometry coverage and mesh failures are reported per model rather than hidden.")
    if sensitivity:
        lines.append("Budget sensitivity at 8, 12, and 20 is tabulated in `budget_sensitivity.csv`; changes in subgraph count are attributable only to oversized Layer 1 blocks because Layer 1 itself is parameter-free.")
    if robustness:
        survived = [row["fault_type"] for row in robustness if int(row.get("failed", 0)) == 0]
        failed_faults = [row["fault_type"] for row in robustness if int(row.get("failed", 0)) > 0]
        lines.append(f"The geometry arm survived without fatal parse/processing failure for: {', '.join(survived) or 'none'}. Faults causing at least one fatal failure: {', '.join(failed_faults) or 'none'}. Degraded successes are counted separately, so parser survival is not mistaken for a useful graph.")
    lines.append("Presence of boundaries affects only corroboration; geometric space/door meshes and valid units are the direct predictors of useful endpoint recovery. The cost of Arm A is visible in runtime, mesh-failure counts, and malformed-geometry sensitivity.")
    batch_dir.joinpath("BATCH_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
