# Notes and decisions

## 2026-08-20

- The specified local directory was not a Git worktree and the GitHub remote
  advertised no refs. Decision: initialize this existing directory and attach
  the specified empty remote, preserving `PROMPT_arm_A_codex.md`.
- The required `ngc_a` environment did not exist. Decision: create it exactly
  as requested and add only `psutil`, `pytest`, and `lark` for required memory
  accounting, tests, and IfcOpenShell's optional stream parser support.
- The corpus contains four real-world filenames with identical SHA-256 values.
  They are processed and reported separately because filenames are experimental
  identities in the manifest.
- Sibling arm directories have not been listed, opened, read, copied, fetched,
  or referenced. All implementation conventions are derived independently from
  the prompt.
- Geometry is primary evidence. IFC relationship entities are used only for the
  mandated boundary corroboration and metadata such as spatial containment.
- Per-element native geometry calls cannot be forcibly interrupted safely from
  Python on Windows without a subprocess per element. Decision: record elapsed
  time and classify calls exceeding the configured limit as timed-out failures;
  model-level isolation uses subprocess timeouts and prevents batch abortion.
- A horizontal triangle/mesh slice is used at storey mid-height; degenerate or
  incomplete slices fall back to the union of projected mesh triangles and are
  tagged `triangle_projection` in memory.
- Door expansion follows the short axis of its minimum rotated rectangle. If an
  intersection finds no spaces, a logged geometric nearest-footprint fallback
  accepts spaces within 0.45 m. This remains geometry-only and prevents tiny
  authoring tolerances from turning valid doors into zero-endpoint doors.
- Space containment in the corpus is expressed through decomposition as well as
  spatial containment. Storey lookup therefore checks both IFC mechanisms;
  neither mechanism is used to infer access connectivity.
- Derived spaces receive deterministic IDs beginning `DERIVED_` because no IFC
  GlobalId exists for geometry-created regions. Verbatim GlobalIds are retained
  for every represented IFC entity.
- Multiple access elements between the same two spaces are retained in an
  `elements` edge list; their width capacities sum in the simple collapsed view.
  This prevents parallel doors from being misclassified as a single bridge.
- The initial conda solve mixed default-channel Matplotlib with conda-forge
  binary dependencies; every PNG render terminated in native code. Decision:
  reinstall Matplotlib 3.10.8 and its base from conda-forge with strict channel
  priority. On Windows, commands must use `conda run -n ngc_a` or an activated
  prompt so dependency DLL directories are on `PATH`; invoking the environment's
  `python.exe` directly is insufficient for rendering.
- The strict-channel repair exposed a missing `sqlite3.dll` from `libsqlite`;
  IfcOpenShell continued with a harmless "No SQL support" warning. A forced
  conda-forge reinstall of `libsqlite=3.53.4` restored the DLL and removed the
  warning. This affected only optional IfcOpenShell SQL support, not graph data.
- Layer 1 assigns a shared articulation space to the incident block with the
  most internal edges, then the smaller block, then a stable index tie. Any
  components exposed by that ownership choice are split, guaranteeing that
  every candidate handed to Layer 2 is connected.
- `EXTERIOR` participates in structural analysis and quotient edges but is not
  a reported space subgraph. Exterior doors appear in the cut set with
  `EXTERIOR` as one side, preserving the accessibility interpretation.
- A physical access is called a bridge only when its collapsed node pair is a
  NetworkX bridge and exactly one physical element realizes that pair. Parallel
  doors are retained but no individual parallel door is falsely called critical.
- The first stress batch exposed a `GEOSException` while sorting an empty
  polygon produced from a truncated model's incomplete geometry. Decision: empty
  and zero-area pieces are explicitly filtered before centroid access, then the
  affected fault class is rerun rather than accepting an avoidable implementation
  failure as parser brittleness.
- `A3_graph_stats.json` includes a complete `access_elements` audit list. Each
  access node records each endpoint and its geometric rule explicitly; a
  one-sided match records the generated per-storey EXTERIOR endpoint separately.
