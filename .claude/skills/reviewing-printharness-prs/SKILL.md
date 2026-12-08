---
name: reviewing-printharness-prs
description: Use when asked to review, approve or merge a pull request on the printharness repo, the shared 3D-print tooling package (OpenSCAD, manifold3d, SolidCraft, project 3MF, OrcaSlicer, Blender helpers) — including a friend's or contributor's PR and "review it and merge if it passes" requests.
---

# Reviewing printharness PRs

## Overview
A green `pytest` is not "passes". Optional extras skip their tests quietly, the documented commands can fail on a fresh clone, and house-rule numbers drift. Review it the way a new user would meet it: fresh clone, every extra installed, every README command run.

## Steps

1. **Be the repo owner before anything else.** Run `gh auth status`. Several accounts may be logged in, and reviews and merges post as the active one. Switch to the account that owns the repo (the owner in its URL) with `gh auth switch -h github.com -u <owner>` before posting anything, then confirm with `gh api user --jq .login`. A submitted review can't be deleted. If one went out from the wrong account, hide it (GraphQL `minimizeComment` on its node_id, classifier `OUTDATED`), dismiss it (`PUT .../reviews/ID/dismissals`), then post it again as the owner.
2. **Read it.** Run `gh pr view N -R <owner>/printharness --json title,body,author,files,commits,mergeable,mergeStateStatus,statusCheckRollup` and `gh pr diff N`. Large diffs land in a saved file; read it with Read. There is no CI here, so you are the CI.
3. **Isolate.** Make a `mktemp -d` folder, clone into it, `git fetch origin pull/N/head:prN && git checkout prN`. Create a new venv there and install **every extra** in `pyproject.toml` (`pip install -e "ph[dev,solidcraft,...]"`). Never use the owner's design-project `.venv`.
4. **Vet new dependencies and binaries.** For each new package, check PyPI and its source repo (owner, stars, licence, whether it downloads binaries). For each binary file in the diff, list its contents (`unzip -l`, `file`).
5. **Tests.** Run `python -m pytest -q -rs tests`. Read every skip reason. A skip on code the PR adds means that code wasn't tested: fix the environment and run again.
6. **Run the README as written,** on the clean clone, in order. That covers every example `build.py` (with slicing), and any `model.py` or setup script the docs tell a first-time user to run. Run renders too, one Blender at a time (`pgrep -fl Blender` first). Record grams, time, clearances and other printed numbers.
7. **Check against house rules.** Compare the new defaults and constants with `templates/CLAUDE.md` and the owner's design-workspace CLAUDE.md. Cover strengths (PLA across layers ≈ 15 MPa), margins, wall counts, gyroid and print-flat. Note any changed default argument that silently alters old callers.
8. **Separate policy from bugs.** Changes to `templates/CLAUDE.md` (a new default tool, a new rule) are the owner's decision. Ask about them, along with the merge question, in one AskUserQuestion. Put the bugs you found in the question text.
9. **Post one friendly review** (`gh pr review --approve|--comment|--request-changes --body-file`). The review is: thanks; what you ran, with real numbers; what you liked (specific); numbered follow-ups (bug, then design concern, then nits, each with the failing command or the scenario); and the owner's policy answer. Don't @-mention anyone except the author.
10. **Merge** with `gh pr merge N --squash` only when the owner said so. Then confirm with `gh pr view N --json state,mergedAt`.

## Common mistakes

| Mistake | Fix |
|---|---|
| Installing only `.[dev]` | Install all extras. Otherwise their tests skip and look green. |
| Running examples whose output already exists | Run them on a fresh clone. Committed artefacts (e.g. `.sc` without its stamp) break first-run commands. |
| Checking design rules (undercuts, bed flare) on tooling code | Check the numbers and defaults the tools apply. |
| Posting from whichever account is active | Step 1: switch to the repo owner first. |
| Treating "if it passes, merge" as permission after finding a bug | Ask: merge now with follow-ups, or wait for a fix. |
