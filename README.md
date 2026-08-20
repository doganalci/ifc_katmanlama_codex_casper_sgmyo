# Natural Graph-Cut of IFC Buildings — Arm A

Arm A builds a space-access graph from IFC geometry and decomposes it at the
building's own bridges, articulation points, and low-connectivity seams. It is
the geometry-rich reference implementation in a three-arm experiment.

| Arm | Agent | Parser | Connectivity source |
|---|---|---|---|
| A | Codex | IfcOpenShell | Geometry (`ifcopenshell.geom`) |
| B | Cursor | IfcOpenShell | IFC relationships only |
| C | Claude Code | Own STEP parser | IFC relationships only |

Arm A is intentionally allowed full geometry. This is expected to recover more
connections while exposing more meshing and malformed-file failure modes. The
batch results quantify both effects.

## Natural cuts

A bridge is a connection whose removal disconnects a graph. An articulation
point is a space or access element whose removal does the same. Biconnected
blocks and their block-cut tree therefore expose the building's structural
seams without imposing storeys, zones, or room types as partitions.

These elements are accessibility-critical: failure of a critical door,
corridor, stair, ramp, or lift isolates part of the reachable building. Layer 1
uses those parameter-free seams; Layer 2 divides only blocks exceeding the
space budget.

## Method

| Rule | IFC entities used | Result |
|---|---|---|
| Space footprint | `IfcSpace` geometry | Plan polygon, centroid, geometric area |
| Door matching | `IfcDoor` / passable `IfcOpeningElement` geometry | Up to two intersecting spaces; one match connects to `EXTERIOR` |
| Vertical matching | stairs, ramps, transport geometry | Landing-space connections across touched storeys |
| Corroboration | `IfcRelSpaceBoundary` | Agreement/disagreement audit, never the primary geometric match |
| Derived spaces | walls, columns, slabs and storey hull | Enclosed polygons when represented spaces are absent or inadequate |

Layer 1 finds bridges, articulation points, biconnected components, and the
block-cut tree. Layer 2 uses weighted Girvan–Newman by default (Leiden is
optional) only on oversized blocks. The sole tunable method parameter is the
maximum number of spaces per final subgraph (`--budget`, default 12).

## How to run

Pause OneDrive sync during runs if Git reports `index.lock` or corrupted-index
errors.

```powershell
conda create -n ngc_a python=3.11 -y
conda activate ngc_a
conda install -c conda-forge ifcopenshell networkx shapely numpy matplotlib plotly pandas scipy scikit-learn python-igraph leidenalg psutil pytest lark -y
python -c "import ifcopenshell, ifcopenshell.geom; print(ifcopenshell.version)"
python -m ngc_ifc.cli "C:\path\to\model.ifc" --output results\model --budget 12
python scripts\run_batch.py --corpus "C:\Users\Casper\OneDrive\Masaüstü\katlanlama\corpus\real_world_ifc"
python scripts\run_batch.py --corpus "C:\Users\Casper\OneDrive\Masaüstü\katlanlama\corpus\stress_ifc"
```

Expected runtime is model-dependent and bounded by 600 seconds per model by
default. Remaining result, comparison, repository-map, and reproduction detail
is filled from the executed corpus at the end of the autonomous run.

## Corpus

The corpus is read-only and verified against
`C:\Users\Casper\OneDrive\Masaüstü\katlanlama\corpus\corpus_manifest.json`.
The models actually processed are listed in the final batch report.

## Results at a glance

Generated after the batch run in `results/batch/BATCH_REPORT.md`.

## What this arm could and could not recover

Generated after the batch run from measured coverage and robustness results.

## How to compare with the other arms

Join `C3_decomposition.json` by model filename and GlobalId. Compare `edges` as
sets of `(space1, space2, connecting_element)` triples and compare partitions
over common space GlobalIds with ARI. See the shared schema in the prompt.

## Repository map

- `ngc_ifc/` — implementation.
- `scripts/` — crash-contained batch entry point.
- `tests/` — deterministic graph, unit, and geometry tests.
- `results/` — committed JSON, CSV, Markdown, and PNG evidence.
- `NOTES.md` — assumptions, deviations, and unanswered questions.
- `WORKLOG.md` — chronological execution record.
- `AGENT_RULES.md` — experiment constraints preserved with the code.

## Reproduction elsewhere

Clone this repository, create the `ngc_a` environment with the commands above,
point `--corpus` at a corpus with the same manifest layout, and run both batch
commands. Each batch verifies hashes before parsing.
