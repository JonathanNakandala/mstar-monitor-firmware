"""No routine of the runtime may end up calling itself.

LLVM recognises what a routine computes and may replace it with a call to the routine of that name. `__muldi3` once became a call to
itself that way, which never ends. That is why aeon_rt.ll is compiled without LLVM's optimisation passes.
"""
import re
import subprocess

import aeon_run as ar
import pytest
from clang_run import cc, needs_clang

LEVELS = ("O0", "O1", "O2", "O3", "Os", "Oz")
SOURCES = ("aeon_rt.ll", "memlib.c", "libc_extra.c", "softfloat.c")


def call_graph(obj) -> dict[str, set[str]]:
    """Edges from every `jal`, and from a `j` that leaves its function. Loops inside a function are not edges."""
    return graph_of(subprocess.run([ar.tool("llvm-objdump"), "-dr", "--no-show-raw-insn", obj], capture_output=True, text=True, check=True).stdout)


def graph_of(listing: str) -> dict[str, set[str]]:
    graph: dict[str, set[str]] = {}
    starts = {int(m[1], 16): m[2] for m in re.finditer(r"^([0-9a-f]+) <(\S+)>:", listing, re.M)}
    function, last = "", None
    for line in listing.splitlines():
        if m := re.match(r"[0-9a-f]+ <(\S+)>:", line):
            function, last = m.group(1), None
            graph.setdefault(function, set())
        elif m := re.search(r"R_AEON_\S+\s+(\S+?)(?:\+0x([0-9a-f]+))?$", line):
            target = m.group(1).removeprefix(".text.")
            if target == ".text":  # a place in the section: the function that starts there or before it
                target = starts[max(a for a in starts if a <= int(m.group(2) or "0", 16))]
            if last == "jal" or (last == "j" and target != function):
                graph[function].add(target)
            last = None
        else:
            kind = re.search(r"\bb[gnt]\.(jal|j)\s", line)
            last = kind.group(1) if kind else None
            # inside one section a call can be resolved without a relocation: the target's name is printed with it
            if last and (t := re.search(r"<([^>+]+)>\s*$", line)) and (last == "jal" or t.group(1) != function):
                graph[function].add(t.group(1))
    return graph


def cycles(graph: dict[str, set[str]]) -> list[str]:
    """Functions that can reach themselves."""
    found = []
    for start in graph:
        seen, todo = set(), list(graph[start])
        while todo:
            f = todo.pop()
            if f == start:
                found.append(start)
                break
            if f not in seen:
                seen.add(f)
                todo.extend(graph.get(f, ()))
    return sorted(found)


@needs_clang
@pytest.mark.parametrize("level", LEVELS)
@pytest.mark.parametrize("source", SOURCES)
def test_no_runtime_routine_calls_itself(source, level, tmp_path):
    obj = tmp_path / "r.o"
    flags = ["-ffreestanding", "-fno-builtin", "-ffunction-sections"]
    if source.endswith(".ll"):
        flags = ["-Wno-override-module", "-Xclang", "-disable-llvm-passes"]
    r = cc(ar.RUNTIME / source, obj, level, ["-w", *flags])
    assert r.returncode == 0, r.stderr
    graph = call_graph(obj)
    assert graph, "no functions read from the object: the check would pass on anything"
    assert cycles(graph) == []
    if source == "aeon_rt.ll":  # a known call, so calls are still being read
        assert "__umulhisi3" in graph["__muldi3"]
