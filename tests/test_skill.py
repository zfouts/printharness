"""The plugin's skill names only functions the package really has, so the
skill can't drift from the code."""
import importlib
import os
import re

import pytest

SKILL = os.path.join(os.path.dirname(__file__), "..", "skills", "designing-3d-prints")
MODULES = ["openscad", "meshcheck", "project3mf", "slicecheck", "strength", "render",
           "flat_sign", "solidcraft"]


def named_calls():
    """(module, name) for every `module.name` / `module.a/b/c` in the skill and
    every name in a module-index row of reference.md."""
    found = set()
    for fname in ("SKILL.md", "reference.md"):
        text = open(os.path.join(SKILL, fname)).read()
        for mod, names in re.findall(r"\b(%s)\.([A-Za-z_][\w/]*)" % "|".join(MODULES), text):
            found |= {(mod, n) for n in names.split("/")}
        for mod, cells in re.findall(r"^\| `(%s)` \| (.+) \|$" % "|".join(MODULES), text, re.M):
            # calls `f(...)`, CONSTANTS, and bare names listed with commas
            found |= {(mod, n) for n in re.findall(
                r"`([A-Za-z_]\w*)\(|`([A-Z][A-Z_]+)`|`([a-z_]\w*)`(?=[,.]|$)", cells)
                for n in n if n}
    return sorted(found)


def test_found_names():
    calls = named_calls()
    assert ("project3mf", "write_project") in calls and ("strength", "ACROSS_DERATE") in calls
    assert len(calls) >= 35


@pytest.mark.parametrize("mod,name", named_calls())
def test_named_call_exists(mod, name):
    if mod == "solidcraft":
        pytest.importorskip("solidcraft")
    assert hasattr(importlib.import_module(f"printharness.{mod}"), name), f"{mod}.{name}"


def test_named_materials_exist():
    from printharness.strength import MATERIALS
    text = open(os.path.join(SKILL, "reference.md")).read()
    row = re.search(r"`MATERIALS` \(([^)]+)\)", text).group(1)
    assert {m.strip() for m in row.split(",")} == set(MATERIALS)
