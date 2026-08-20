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
