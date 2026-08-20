# Prompt — Natural Graph-Cut of IFC Buildings · Arm A (Codex, geometry-based)

| | |
|---|---|
| **Arm** | A |
| **Agent** | Codex |
| **Method** | ifcopenshell + geometric connectivity |
| **Repo** | `https://github.com/doganalci/ifc_katmanlama_codex_casper_sgmyo.git` |
| **Local path** | `C:\Users\Casper\OneDrive\Masaüstü\katlanlama\ifc_katmanlama_codex_casper_sgmyo` |
| **Conda env** | `ngc_a` |
| **Shared corpus (read-only)** | `C:\Users\Casper\OneDrive\Masaüstü\katlanlama\corpus\` |

You are implementing a research prototype in Python. Read this entire prompt before writing any code, then implement and run EVERYTHING end-to-end **fully autonomously**: do not ask the user questions, do not stop for approval. Make reasonable decisions yourself and record every one of them in `NOTES.md`. When you finish, all code, all results and all reports must already be committed and pushed to GitHub.

**Objective:** decompose real IFC buildings into *natural* subgraphs — partitions that follow the building's own connectivity structure (bridges, articulation points, connectivity density) rather than any predefined spatial rule such as storey, zone or room type — and report, with human-checkable images and tables, which building elements form the cuts and how robust the whole pipeline is.

**This arm's constraint:** you may use ifcopenshell fully, including `ifcopenshell.geom`. Connectivity is established geometrically. You are the reference arm — the one expected to recover the most connections and to be the most brittle. Both halves of that sentence must end up measured in your report.

## 1. This is one arm of a three-arm experiment

Three independent implementations of the same research idea are running in parallel on this machine, in three sibling folders under `C:\Users\Casper\OneDrive\Masaüstü\katlanlama`:

| Arm | Agent | Folder | Parser | Connectivity source |
|---|---|---|---|---|
| A | Codex | `ifc_katmanlama_codex_casper_sgmyo` | ifcopenshell | **Geometry** (`ifcopenshell.geom`: space footprints, door–space intersection) |
| B | Cursor | `ifc_katmanlama_cursor_casper_sgmyo` | ifcopenshell | **IFC relationship entities only** (geometry forbidden) |
| C | Claude Code | `ifc_katmanlama_claudecode_casper_sgmyo` | **own STEP parser** (no ifcopenshell at all) | **IFC relationship entities only** |

You are building **arm A**.

Why three: each pair isolates exactly one variable. **A vs B** measures the cost of giving up geometry (same parser). **B vs C** measures the cost/benefit of our own parser (same method). Together they let a disagreement be attributed to a cause instead of being a mystery.

**Hard isolation rule:** the sibling folders are physically visible on disk. Do NOT open, read, copy, clone, fetch or reference them, their code, or their results — not even "for inspiration", not even to check a convention. If you catch yourself wanting to look, write the question in `NOTES.md` instead and make your own decision. The ONLY thing shared between arms is the output JSON schema in §6 and the corpus in §3.

## 2. Repository, machine, environment

- Work at the repo root `C:\Users\Casper\OneDrive\Masaüstü\katlanlama\ifc_katmanlama_codex_casper_sgmyo` (already cloned, remote `https://github.com/doganalci/ifc_katmanlama_codex_casper_sgmyo.git`).
- **OneDrive warning:** this folder is inside OneDrive and three agents write simultaneously. Keep commits small; if you hit `index.lock` or a corrupted-index error, wait a few seconds and retry, and put a note in `README.md` telling the user to pause OneDrive sync during runs.
- Machine `casper_sgmyo` (Windows). You run commands yourself; write them PowerShell / Anaconda-Prompt safe (no bash-isms, no `&&` chains).
- Conda env **`ngc_a`**, dedicated to this arm. Never install into `base`; never touch the other arms' envs.
  ```
  conda create -n ngc_a python=3.11 -y
  conda activate ngc_a
  conda install -c conda-forge ifcopenshell networkx shapely numpy matplotlib plotly pandas scipy scikit-learn python-igraph leidenalg -y
  ```
  Verify before anything else: `python -c "import ifcopenshell, ifcopenshell.geom; print(ifcopenshell.version)"`. No torch — do not install it.
- ifcopenshell must come from conda-forge; pip wheels are unreliable on Windows.
- Git: `git config user.name casper_sgmyo`. Commit after each stage with a clear message; `git pull --no-edit` then `git push` at the end of every stage. Every result JSON/CSV carries a stamp: `arm, agent, machine, date, git commit, seed, budget`.
- First commit: `README.md`, `NOTES.md`, `WORKLOG.md`, `AGENT_RULES.md` (objective, env name, the method constraint of this arm, the isolation rule, the full-autonomy rule), `.gitignore` (ignore `*.ifc` and any single output > 5 MB; PNG / JSON / CSV / MD results ARE committed so they are readable on GitHub), `results/.gitkeep`.

## 3. Corpus — shared, read-only, never modified

- Real buildings: `C:\Users\Casper\OneDrive\Masaüstü\katlanlama\corpus\real_world_ifc\` (recursively, every `*.ifc`).
- Damaged buildings for the robustness test: `C:\Users\Casper\OneDrive\Masaüstü\katlanlama\corpus\stress_ifc\` — fault-injected variants (truncated file, space boundaries removed, fills/voids removed, units removed, spaces removed, bogus schema header, broken references, mojibake encoding) produced from the real ones by a neutral script outside all three arms. Process them exactly like real models; **crashing on some of them is an expected, reportable outcome, not a failure of your work.**
- Integrity: `C:\Users\Casper\OneDrive\Masaüstü\katlanlama\corpus\corpus_manifest.json` holds sha256 of every file. At the start of a batch run, verify each processed file against the manifest and record `manifest_ok: true/false` per model. This is what makes the three arms (and later, other machines) comparable.
- **Never write into `C:\Users\Casper\OneDrive\Masaüstü\katlanlama\corpus\`.** Read only. If `stress_ifc\` does not exist yet, run on the real models, say so in the report, and structure the code so the stress folder can be added later without changes.
- CLI must accept `--corpus <path>` and default to `C:\Users\Casper\OneDrive\Masaüstü\katlanlama\corpus\real_world_ifc`.

## 4. Stage A — build the space-access graph

The graph is the object everything else depends on; most of the difference between arms lives here.

### 4.1 Nodes (bipartite: doors and vertical circulation are nodes, not just edges)
- `space` — one per space. GlobalId, Name, LongName, storey, and area/height **only if stored** in quantities/psets.
- `door` — `IfcDoor` and any passable `IfcOpeningElement`. GlobalId, Name, width and height, the two spaces it connects, and `evidence` (which rule produced each endpoint).
- `vertical` — `IfcStair`, `IfcStairFlight`, `IfcRamp`, `IfcRampFlight`, `IfcTransportElement`. GlobalId, class, storeys touched, `evidence`.
- `EXTERIOR` — one per storey, for doors that lead outside (only one interior endpoint found).
- Keep also a *collapsed* view (spaces as nodes, the door/vertical stored as an edge attribute) for the cut algorithms. Every function's docstring must say which view it expects.

### 4.2 How connectivity is established — geometrically
Connectivity is derived **geometrically**, using the full capability of ifcopenshell. This arm is the reference: it should recover the most connections, at the price of being the most fragile.

1. **Space footprints:** build each space's shape with `ifcopenshell.geom` (use the model's own settings; `USE_WORLD_COORDS` on) and reduce it to a 2D footprint polygon at mid-storey height, plus centroid and area.
2. **Door/opening–space matching:** take the door or opening footprint, buffer it perpendicular to its host wall by ~0.3 m on both sides, intersect with the space footprints of the same storey, and take the two spaces with the largest intersection as endpoints. One interior match → the door leads outside → connect to the storey's `EXTERIOR` node.
3. **Vertical circulation:** match stair/ramp/lift footprints against the spaces at each storey they touch (bottom and top from geometry and from spatial containment) and connect the landing spaces.
4. **Relationship entities as corroboration:** where `IfcRelSpaceBoundary` exists, use it to cross-check the geometric match and record agreement/disagreement per door — this is a genuinely interesting number for the comparison.
5. **Missing or unusable spaces:** if a model has no `IfcSpace`, or spaces cover less than 30 % of the storey area, derive spaces geometrically — slice walls/columns at mid-height, union the footprints, subtract from the storey slab or hull, keep the enclosed polygons over 1 m², treating door openings as wall continuations. Tag them `derived: true` and report how many.
6. **Fragility discipline:** every `create_shape` call in try/except, per-GlobalId failure logging, a per-element time limit; one unmeshable element must never abort a model, and one bad model must never abort the batch. Record how many elements failed to mesh — that count is this arm's contribution to the robustness table.

### 4.3 Units and weights
- Read the model's length unit (`IFCUNITASSIGNMENT` / `IFCSIUNIT`, including prefixes like MILLI) and normalise everything to metres. If the unit is missing or unparseable, assume metres, flag the model, and say so in the report. Millimetre-vs-metre confusion silently destroys the weighting, so add a unit test for it.
- Edge weight = clear passage width in metres, clamped to [0.5, 3.0]; if unknown, 1.0 and logged. Also store `weight_uniform = 1.0` so every algorithm can be run unweighted as an ablation.

### 4.4 Honest accounting (mandatory)
`A3_graph_stats.json` per model: total doors; doors with 2 / 1 / 0 space endpoints; edge count per evidence rule; spaces with no connection; connected components; detected unit; schema version; authoring tool (`IfcApplication`); elements that failed to mesh; spaces derived geometrically; per-door agreement between the geometric match and `IfcRelSpaceBoundary` where both exist. These numbers are a **finding about the method**, not an embarrassment — the whole point of the three-arm design is to quantify what each approach can and cannot recover.

### 4.5 Stage A outputs (per model)
- `A1_storey_graph_<storey>.png` — per storey drawn in real plan coordinates (space footprints filled, doors on the walls, graph edges between centroids) — this arm has geometry, so use it and make the plan readable: spaces as labelled circles, doors as small squares, verticals as triangles, edge width ∝ weight, colour by evidence rule.
- `A2_graph_overview.png` — whole building, coloured by storey, `EXTERIOR` highlighted.
- `A3_graph_stats.json` as above.
Generate and continue; never pause. If a model is pathological (>30 % of doors with fewer than two endpoints, or no space boundaries at all), still continue and write a warning block at the top of that model's `REPORT.md`.

## 5. Stages B and C — the cut (identical in all three arms)

**Stage B — Layer 1, parameter-free structural cut.** On the collapsed graph compute `nx.bridges`, `nx.articulation_points`, `nx.biconnected_components`, and build the block-cut tree. On the bipartite graph additionally identify door nodes that are articulation points (**critical doors**) and space nodes that are articulation points (**critical corridors**) — these are exactly the elements whose failure disconnects part of the building, which is why this cut is accessibility-meaningful. Blocks with ≤ `budget` spaces become candidate subgraphs; an articulation space shared by several blocks goes to the block where it has more edges (tie → the smaller block) and the shared element enters the cut set.
Outputs: `B1_blockcut_tree.png`, `B2_storey_blocks_<storey>.png` (Stage A layout recoloured by block; bridges thick red; articulation nodes hatched), `B3_layer1_report.json`.

**Stage C — Layer 2, split oversized blocks.** Only blocks larger than `budget` are split. Default `betweenness`: Girvan–Newman on the weighted block with distance = 1/weight (narrow doors are "long" and break first), cutting the dendrogram at the first level where every part fits the budget. Option `leiden`: raise resolution until all communities fit; communities must be connected. Assert every final subgraph is connected. Doors on split edges enter the cut set.
Outputs: `C1_storey_final_<storey>.png`, `C2_quotient_graph.png` (node size ∝ spaces; edge label = cut element name and width), `C3_decomposition.json` (§6).

**The size budget is the only tunable parameter in the whole method** — everything else is derived from the graph. Default 12; also sweep `8, 12, 20` on every model and report the sensitivity.

## 6. Shared output schema (the only coupling between arms)

`results/<model_stem>/C3_decomposition.json`:
```json
{
  "stamp": {"arm": "A", "agent": "Codex", "machine": "casper_sgmyo",
            "date": "...", "commit": "...", "seed": 0},
  "model": "Duplex_A_20110907.ifc",
  "corpus": "real_world_ifc",
  "manifest_ok": true,
  "method": "natural_geometric",
  "budget": 12,
  "layer2_method": "betweenness",
  "status": "ok",
  "subgraphs": [
    {"id": "G1", "space_ids": ["..."], "door_ids": ["..."], "storeys": ["Level 1"], "n_spaces": 5}
  ],
  "cut_set": [
    {"element_id": "GlobalId", "kind": "door|space|stair|ramp|lift",
     "name": "...", "width_m": 0.9, "between": ["G1", "G2"]}
  ],
  "quotient_edges": [["G1", "G2", "element_id"]],
  "edges": [["space_globalid_1", "space_globalid_2", "connecting_element_globalid"]],
  "unassigned_spaces": ["..."],
  "coverage": {"doors_total": 0, "doors_two_endpoints": 0, "doors_one_endpoint": 0, "doors_zero_endpoints": 0}
}
```
Conventions must match exactly: GlobalIds verbatim from the IFC, `kind` lowercase, widths in metres, `status` one of `ok | warning | failed`. The `edges` list matters as much as the partition — it is what lets a later script measure which connections one arm found and another missed. On failure, still write the file with `status: "failed"`, the traceback in `error`, and empty lists.

## 7. Batch execution and robustness

- `scripts/run_batch.py` processes every model in a corpus folder into `results/<model_stem>/`. It must be **crash-proof**: each model in its own try/except with a timeout (default 600 s); on failure write `status: failed`, the exception type and traceback, and continue. One bad file must never abort the batch.
- Run both corpora: `real_world_ifc` (accuracy) and `stress_ifc` (robustness). Keep them separated in the outputs (`results/batch/real_world_*` and `results/batch/stress_*`).
- Per model record: file size, schema version, authoring tool, entity count, spaces, doors, storeys, unit, runtime, peak memory if cheap to measure, status, error type.
- `results/batch/` deliverables:
  - `batch_real_world.csv` and `batch_stress.csv` — one row per model with everything above plus coverage, number of subgraphs, size min/median/max, cut-set size and composition, weighted modularity, mean conductance, NMI and ARI vs the storey labelling.
  - `robustness_summary.csv` — per fault type: how many models processed, succeeded, degraded (ran but produced an empty/near-empty graph), failed; with the dominant error type. This table is the evidence for the robustness claim, so it must be honest in both directions: also count cases where the run "succeeded" but produced a useless graph.
  - `budget_sensitivity.csv` — number of subgraphs, modularity and NMI at budgets 8/12/20.
  - `batch_figures.png` — small multiples: subgraph-size distribution per model; coverage vs model size; modularity vs NMI-storey scatter; success rate per fault type.
- Stability check in `metrics.py`: remove one random non-bridge door, recompute, 10 fixed-seed repeats, report mean ARI against the unperturbed partition.

## 8. Reference expectations

If `Duplex_A_20110907.ifc` is in the corpus it is the sanity case: two apartment units, each with its own entrance and internal stair; the cut set should contain the unit entrance doors and the stairs; the quotient graph should show two clusters joined through `EXTERIOR` and/or the stairs. State explicitly in the report whether this held. If it did not, diagnose starting from the Stage A evidence statistics — a wrong graph is far more likely than a wrong cut algorithm.
If `C:\Users\Casper\OneDrive\Masaüstü\katlanlama\corpus\expected\<model_stem>.md` exists (hand-written expectations by the user), quote it in that model's report and say point by point whether the result matched.

## 9. Quality rules

- Deterministic: fix every seed; Leiden and Girvan–Newman runs must reproduce exactly.
- Unit tests: toy graphs (two rooms + one door → exactly one bridge; a ring of rooms → one block, no bridges; a corridor serving five rooms → the corridor is an articulation point); unit conversion (a millimetre model and a metre model give the same widths); a geometry test on a two-room toy IFC where the door must match exactly those two spaces.
- Log, never silently drop: doors with fewer than two endpoints, unattached spaces, missing widths, every fallback used, every failed model.
- `NOTES.md` is updated continuously — every assumption, every deviation from this prompt, every question you would have asked. Nobody is being asked, so the record is the only trace.

## 10. Documentation — a first-class deliverable

Three repos will be read side by side, months from now, by someone reconstructing what was done and why. Write for that reader, not for yourself today.

### 10.1 Root `README.md` of this repo
1. **What this arm is** — the objective in plain words; that this is arm A of three; the table of all three arms from §1; what this arm's specific constraint is (ifcopenshell + geometric connectivity) and *why that constraint exists*.
2. **What natural cut means** — bridges, articulation points, block-cut tree, and why those elements are accessibility-critical. Two short paragraphs, no equations needed.
3. **Method** — the connectivity rules of §4.2 as a table (rule → IFC entities used → what it yields), the two cut layers, the single tunable parameter and its default.
4. **How to run** — exact conda commands, exact CLI lines for a single model and for each corpus, expected runtime.
5. **Corpus** — the models actually processed, with schema version and authoring tool, and a pointer to `corpus_manifest.json`.
6. **Results at a glance** — the key columns of `batch_real_world.csv` inline as a table; the robustness table; three or four embedded figures via relative links.
7. **What this arm could and could not recover** — the honest section: where the method worked, where it degraded, where it failed, and the diagnosed reason for each. State the *cost* of this arm's constraint explicitly.
8. **How to compare with the other arms** — the §6 schema, which fields to join on, and how to compute partition ARI and edge-set overlap between two arms' outputs.
9. **Repo map** — one line per file and folder.
10. **Reproduction elsewhere** — clone, create env, point at the corpus, verify the manifest, run.

### 10.2 `results/<model_stem>/REPORT.md`, one per model
Stamp (arm, agent, machine, date, commit, seed, budget, manifest_ok); model descriptors; the Stage A coverage numbers with a sentence of commentary; Layer 1 findings naming **every bridge and articulation point explicitly** (e.g. "door `2O2Fr$t4X7Zf8NOew3FNr` 'Entry Door A', 0.86 m — bridge between G1 and G3"); the final subgraphs listed with the **names** of the spaces in each; the cut set as a table; whether the reference expectation held; every warning and anomaly. Embed the A1–C2 images inline, each with a caption saying what the reader should check in it.

### 10.3 `results/batch/BATCH_REPORT.md`
The cross-model tables, the figures, one plain-language paragraph per model, and a closing analysis: which models worked and which did not; what predicts success (schema version, authoring tool, presence of space boundaries); how sensitive the results are to the budget; and — for the stress corpus — exactly which fault types this arm survives and which it does not.

Work: Stage A → B → C per model → metrics → batch aggregation → reports → commit and push, in one continuous autonomous session.
