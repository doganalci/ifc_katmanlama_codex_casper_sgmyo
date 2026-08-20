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
