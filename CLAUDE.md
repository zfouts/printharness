# printharness (the harness itself)

This repo is the shared tooling, not designs. Design workspaces install it
(`pip install -e /path/to/printharness`) and copy `templates/CLAUDE.md` to
their root; the rules for designing, checking and rendering prints live there.

## Working on the harness

- Keep it generic: no project designs, no personal details (names, printer
  names, hostnames, home paths) in code, docs or examples.
- `printharness/` is the package; `printharness/blender_scene.py` is a script
  Blender runs (not imported), shipped as package data.
- App paths go through `printharness/apps.py` (env overrides, macOS defaults).
- Every check needs a test that proves it catches a known-bad case
  (`tests/`). Run `.venv/bin/python -m pytest -q tests`.
- `examples/slide_box/build.py` runs the whole pipeline (export, checks, 3MF,
  slice, renders); run it after changes that touch more than one module.
  `examples/slide_box_cad/build.py` is the same box as a SolidCraft model;
  run it after changes to `solidcraft`. The SolidCraft tests skip when
  SolidCraft can't start.
- Renders: one Blender at a time, never from parallel agents.
- Reviewing a PR on this repo: follow `.claude/skills/reviewing-printharness-prs`.
- When a lesson comes out of a design session, put the reusable part here
  (a helper, a check, a gotcha in `templates/CLAUDE.md`), not the design.
