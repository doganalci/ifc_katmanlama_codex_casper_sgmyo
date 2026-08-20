# Arm A execution rules

- Objective: decompose real IFC buildings into natural, accessibility-relevant
  subgraphs following graph connectivity rather than predefined spatial labels.
- Environment: conda environment `ngc_a`; never install into `base`; no Torch.
- Method constraint: IfcOpenShell including `ifcopenshell.geom`; connectivity is
  geometric. Relationships may corroborate but do not define connectivity.
- Isolation: never open, read, list, copy, clone, fetch, or reference sibling arm
  folders, code, or results. Only the shared corpus and output schema are common.
- Corpus: read-only. Never write under the shared `corpus` directory.
- Autonomy: run end-to-end without asking questions or pausing for approval;
  record assumptions and deviations in `NOTES.md`.
- Determinism: seed 0 unless explicitly overridden. Results include provenance
  stamps and the size budget.
- Robustness: every shape and every model is isolated; log all fallbacks and
  failures; always emit a decomposition JSON, including on failure.
