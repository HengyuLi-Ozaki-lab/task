"""tr/Makefile lists, for each object, the modules its source USEs and the files it INCLUDEs.

gfortran leaves no record of them, and where one is missing a change of a module leaves its user as it was compiled, with
the old constants and array sizes, and the build still ends well: with RKEV doubled in trcomm_const.f90 an incremental
``make -C tr libtrapi.so`` left the stored energy at 1.94 MJ, where a full build gives 3.87 MJ (task-web-client #220).
What make knows is read from ``make -pn``, which builds nothing; the makes of the other modules, which it would enter in a
tree that is not built, are left out (``MAKE=:``).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

import pytest

TR = Path(__file__).resolve().parents[2] / "tr"
FORTRAN = (".f90", ".f", ".F")


def _without_suffix(name: str) -> str:
    return name.rsplit(".", 1)[0]


@lru_cache(maxsize=None)
def _prerequisites() -> dict[str, frozenset[str]]:
    run = subprocess.run(["make", "-pn", "MAKE=:", "tr2", "obj/tr_api.o", "libtrapi.so"], cwd=TR, text=True,
                         errors="replace", env={**os.environ, "LC_ALL": "C", "MAKEFLAGS": ""}, capture_output=True, timeout=60)
    found: dict[str, set[str]] = {}
    for line in run.stdout.splitlines():
        rule = re.match(r"([^#\s=:]+):(?!=)\s*(.*)$", line)
        if rule:
            found.setdefault(rule[1], set()).update(rule[2].split())
    return {target: frozenset(needs) for target, needs in found.items()}


def _reached(target: str) -> set[str]:
    """Everything whose change makes ``target`` again."""
    rules, seen, todo = _prerequisites(), set(), [target]
    while todo:
        new = rules.get(todo.pop(), frozenset()) - seen
        seen |= new
        todo += new
    return seen


@lru_cache(maxsize=None)
def _sources() -> tuple[dict[str, str], dict[str, set[str]], dict[str, set[str]]]:
    """Which source has which module, and what each source USEs and INCLUDEs; names relative to tr/."""
    has, uses, includes = {}, {}, {}
    for path in sorted(p for p in TR.rglob("*") if p.suffix in FORTRAN and "tests" not in p.parts):
        name, text = str(path.relative_to(TR)), path.read_text(errors="replace")
        for module in re.findall(r"^\s*MODULE\s+(\w+)\s*(?:!.*)?$", text, re.I | re.M):
            has.setdefault(module.lower(), set()).add(name)
        uses[name] = {m.lower() for m in re.findall(r"^\s*USE\s*(?:,\s*INTRINSIC\s*)?(?:::)?\s*(\w+)", text, re.I | re.M)}
        includes[name] = set(re.findall(r"^\s*INCLUDE\s*['\"]([^'\"]+)['\"]", text, re.I | re.M))
    return has, uses, includes


@pytest.mark.skipif(shutil.which("make") is None or not (TR.parent / "make.header").is_file(), reason="needs make")
@pytest.mark.parametrize("image, objects, count", [("tr2", "obj/", 80), ("libtrapi.so", "obj/pic/", 70)])
def test_an_object_is_made_again_after_the_modules_and_files_it_needs(image, objects, count):
    has, uses, includes = _sources()
    reached = _reached(image)
    made = {name for name in uses if f"{objects}{_without_suffix(name)}.o" in reached and name in reached}
    assert len(made) >= count
    missing = []
    for name in sorted(made):
        known = _reached(f"{objects}{_without_suffix(name)}.o")
        for module in sorted(uses[name]):
            owners = has.get(module, set()) & made
            if owners and name not in owners and not owners & known:
                missing.append(f"{name} USEs {module}")
        missing += [f"{name} INCLUDEs {file}" for file in sorted(includes[name])
                    if not any(path.split("/")[-1] == file.split("/")[-1] for path in known)]
    assert not missing, f"add to TR_USES in tr/Makefile, for {objects}: " + "; ".join(missing)
