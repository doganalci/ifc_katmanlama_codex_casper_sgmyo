# Worklog

## 2026-08-20

- Verified the workspace and corpus paths without inspecting sibling arms.
- Found the `ngc_a` environment and Git metadata absent.
- Created `ngc_a` with Python 3.11 and the requested conda-forge geometry,
  graph, plotting, metrics, and Leiden dependencies.
- Verified IfcOpenShell 0.8.5 and `ifcopenshell.geom` import successfully.
- Inspected only the shared manifest and one real corpus model for basic counts.
- Implemented metre-normalised mesh slicing, perpendicular door expansion,
  geometric endpoint matching, relationship corroboration, vertical matching,
  derived-space fallback, bipartite/collapsed graph views, and Stage A figures.
- Corrected IFC storey lookup after an evidence audit showed Archicad spaces are
  aggregated under storeys rather than spatially contained.
- Added and passed unit-normalisation and two-room geometric matching tests.
- Diagnosed a reproducible native Matplotlib crash with a one-line plot,
  replaced the mixed-channel package with conda-forge Matplotlib 3.10.8, and
  confirmed rendering works when the conda environment is activated.
- Repaired the missing conda-forge `libsqlite` runtime DLL and verified Python's
  SQLite module again.
- Implemented Layer 1 bridge/articulation/block-cut analysis, weighted
  Girvan–Newman and optional Leiden refinement, shared C3 serialization,
  partition/storey metrics, ten-repeat door-removal stability, all B/C figures,
  model reports, failure artifacts, and subprocess-isolated batch execution.
- Completed a full dry run on `AC20-FZK-Haus.ifc`; all required A1–C3 files,
  metrics, and report were generated in 4.36 seconds of worker runtime.
- Ran the four real models (4/4 usable) and the first full stress pass (20 ran,
  12 failed, including four avoidable empty-geometry failures on truncations).
- Hardened derived-space geometry against empty GEOS components before rerun.
