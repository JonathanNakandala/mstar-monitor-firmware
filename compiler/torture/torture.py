#!/usr/bin/env python3
"""Run GCC's C torture tests with the AEON clang and the emulator.

  torture.py run                      all tests at -O0, -Os and -O2
  torture.py run 20000112-1 'ieee/*'  only these
  torture.py compare OLD.json NEW.json

README.md explains the outcomes.
"""
import argparse
import concurrent.futures
import fnmatch
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import dg
import toolchain as tc

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCHEMA = "aeon.torture/1"
GCC_VERSION = "16.2.0"
TESTS = "gcc/testsuite/gcc.c-torture/execute"
LEVELS = ("O0", "O1", "Os", "O2", "O3")
# No warnings, as in GCC's own scripts. GCC accepts all these tests; clang makes some of its warnings errors, even with
# -w, so those are named. -fhosted: for this target clang assumes a freestanding program, where falling off the end of
# main returns garbage.
BASE = ["-w", "-fhosted", "-Wno-implicit-function-declaration", "-Wno-implicit-int", "-Wno-int-conversion",
        "-Wno-incompatible-pointer-types", "-Wno-return-type", "-Wno-return-mismatch", "-Wno-parentheses"]
# GCC 16 reads C as gnu23 and still accepts old-style function definitions there. Clang has no version with both, so a
# test that names no version is tried with the first, and with the second if clang refuses it.
STANDARDS = ("-std=gnu17", "-std=gnu23")
# What GCC's scripts add for the two sub-folders (ieee.exp, builtins.exp).
GROUP_FLAGS = {
    "ieee": ["-fno-inline"],
    "builtins": ["-fno-tree-dse", "-fno-tree-loop-distribute-patterns", "-fno-tracer", "-fno-ipa-ra", "-fno-inline-functions"],
}
BAD = [o for o in tc.OUTCOMES if o not in (tc.PASS, tc.NOT_APPLICABLE)]


# ---- which tests ----

def find_tests(folder):
    """{name: [sources]}. A name is the path without `.c`. A test in builtins has two helper files."""
    tests = {}
    for path in sorted(folder.glob("*.c")) + sorted(folder.glob("ieee/*.c")) + sorted(folder.glob("builtins/*.c")):
        name = path.relative_to(folder).with_suffix("").as_posix()
        if name.startswith("builtins/"):
            if name.endswith("-lib"):
                continue
            tests[name] = [path, path.with_name(f"{path.stem}-lib.c"), path.parent / "lib/main.c"]
        else:
            tests[name] = [path]
    return tests


def select(tests, patterns):
    if not patterns:
        return tests
    patterns = [re.sub(r"\.c$", "", p) for p in patterns]
    for p in patterns:
        if not fnmatch.filter(tests, p):
            raise tc.ToolError(f"no test matches {p!r}")
    return {n: s for n, s in tests.items() if any(fnmatch.fnmatchcase(n, p) for p in patterns)}


# ---- one test ----

def make_plan(name, sources, level):
    plan = dg.Plan()
    dg.add_options(plan, GROUP_FLAGS.get(name.partition("/")[0], []) if "/" in name else [])
    x = sources[0].with_suffix(".x")
    parts = [dg.plan_from_source(sources[0].read_text(encoding="utf-8", errors="replace"), f"-{level}")]
    if x.exists():
        parts.append(dg.plan_from_x(x.read_text(encoding="utf-8", errors="replace")))
    for part in parts:
        plan.flags += part.flags
        plan.left_out += part.left_out
        plan.skip = plan.skip or part.skip
        plan.xfail = plan.xfail or part.xfail
        plan.time_factor *= part.time_factor
    return plan


def refine(step):
    """Two failures that look like something else: a header that is missing, and a GCC built-in that clang does not have."""
    header = re.match(r"'([^']+)' file not found", step.detail)
    if step.outcome == tc.REFUSED and header:
        what = header.group(1)
        why = (f"needs the file {what} from another GCC test folder" if what.startswith("..") else
               f"needs <{what}>, which the small runtime here does not have")
        return tc.Step(tc.NOT_APPLICABLE, why)
    builtins = re.findall(r"\b__builtin_\w+", step.detail)
    if step.outcome == tc.LINK and builtins:
        return tc.Step(tc.REFUSED, f"clang has no {', '.join(builtins)}")
    return step


def run_one(chain, name, sources, level, limit, folder):
    plan = make_plan(name, sources, level)
    if plan.skip:
        result = {"outcome": tc.NOT_APPLICABLE, "detail": plan.skip}
    else:
        elf, first = Path(folder) / f"{name.replace('/', '_')}.{level}.elf", None
        for standard in STANDARDS:
            step = chain.build(sources, elf, [f"-{level}", *BASE, standard, *plan.flags])
            if step is None or step.outcome != tc.REFUSED:
                if standard != STANDARDS[0]:
                    plan.flags.insert(0, standard)
                break
            first = first or step
        else:
            step = first
        if step is None:
            step = chain.run(elf, int(limit * plan.time_factor))
        step = refine(step)
        result = {"outcome": step.outcome, "detail": step.detail}
        if step.instructions is not None:
            result["instructions"] = step.instructions
        if step.console:
            result["console"] = step.console[:500]
    if plan.flags:
        result["options"] = plan.flags
    if plan.left_out:
        result["options_left_out"] = plan.left_out
    if plan.xfail:
        result["gcc_expects_failure"] = plan.xfail
    return result


# ---- known failures ----

def read_known(path):
    """[(pattern, levels, outcome, reason)] from lines `NAME LEVELS OUTCOME REASON...`; LEVELS is `*` or `O0,Os`."""
    known = []
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split(None, 3)
        if len(fields) != 4 or fields[2] not in BAD:
            raise tc.ToolError(f"{path.name}:{n}: expected NAME LEVELS OUTCOME REASON")
        known.append((fields[0], LEVELS if fields[1] == "*" else tuple(fields[1].split(",")), fields[2], fields[3]))
    return known


def lookup(known, name, level):
    return next((k for k in known if level in k[1] and fnmatch.fnmatchcase(name, k[0])), None)


def judge(results, known):
    """(new failures, known failures that now pass or fail in another way), each [(name, level, result, known entry)]."""
    new, changed = [], []
    for name, levels in results.items():
        for level, r in levels.items():
            entry = lookup(known, name, level)
            if r["outcome"] in BAD:
                if entry is None or entry[2] != r["outcome"]:
                    new.append((name, level, r, entry))
            elif entry and r["outcome"] == tc.PASS:
                changed.append((name, level, r, entry))
    return new, changed


# ---- output ----

def count(results, levels):
    return {o: {lv: sum(t.get(lv, {}).get("outcome") == o for t in results.values()) for lv in levels} for o in tc.OUTCOMES}


def table(results, levels):
    lines = [f"{'':18}" + "".join(f"{'-' + lv:>8}" for lv in levels)]
    for outcome, row in count(results, levels).items():
        lines.append(f"{outcome:18}" + "".join(f"{row[lv]:8}" for lv in levels))
    lines.append(f"{'total':18}" + "".join(f"{sum(lv in t for t in results.values()):8}" for lv in levels))
    return "\n".join(lines)


def load(path):
    try:
        doc = json.loads(Path(path).read_text())
    except (OSError, ValueError) as e:
        raise tc.ToolError(f"{path}: {e}") from None
    if doc.get("schema") != SCHEMA:
        raise tc.ToolError(f"{path} is not a result file of this runner")
    return doc


def compare(old, new):
    """Print what changed. True if something that passed does not pass any more."""
    worse, better, other, compared = [], [], [], 0
    for name, levels in new["tests"].items():
        for level, r in levels.items():
            before = old["tests"].get(name, {}).get(level)
            if before is None:
                continue
            compared += 1
            a, b = before["outcome"], r["outcome"]
            if a != b:
                line = f"{name} -{level}: {a} -> {b}" + (f" ({r['detail']})" if r["detail"] else "")
                (worse if a == tc.PASS else better if b == tc.PASS else other).append(line)
    for title, lines in (("No longer pass", worse), ("Pass now", better), ("Changed in another way", other)):
        print(f"{title}: {len(lines)}")
        for line in lines:
            print(f"  {line}")
    print(f"Compared: {compared} results in both files")
    return bool(worse)


# ---- commands ----

def cmd_run(a):
    folder = Path(a.tests) / TESTS if (Path(a.tests) / TESTS).is_dir() else Path(a.tests)
    if not folder.is_dir():
        raise tc.ToolError(f"{folder} not found; run setup.sh first")
    levels = [lv.lstrip("-") for lv in a.levels.split(",")]
    if set(levels) - set(LEVELS):
        raise tc.ToolError(f"--levels knows {','.join(LEVELS)}")
    known = [] if a.no_known else read_known(Path(a.known))
    old = load(a.compare) if a.compare else None
    tests = select(find_tests(folder), a.names)
    if not tests:
        raise tc.ToolError(f"no tests in {folder}")
    chain = tc.Toolchain(a.llvm, a.emu, a.runtime, a.board)

    results = {name: {} for name in tests}
    with tempfile.TemporaryDirectory(prefix="torture_") as tmp:
        chain.build_runtime(tmp)
        out = Path(a.keep) if a.keep else Path(tmp)
        out.mkdir(parents=True, exist_ok=True)

        def job(name, level):
            r = run_one(chain, name, tests[name], level, a.max_insns, out)
            if not a.keep:
                (out / f"{name.replace('/', '_')}.{level}.elf").unlink(missing_ok=True)
            return name, level, r

        with concurrent.futures.ThreadPoolExecutor(a.jobs) as pool:
            jobs = [pool.submit(job, name, level) for name in tests for level in levels]
            try:
                for i, f in enumerate(concurrent.futures.as_completed(jobs), 1):
                    name, level, r = f.result()
                    results[name][level] = r
                    if sys.stderr.isatty():
                        print(f"\r{i}/{len(jobs)}", end="", file=sys.stderr)
            except BaseException:
                pool.shutdown(cancel_futures=True)
                raise
        if sys.stderr.isatty():
            print("\r", end="", file=sys.stderr)
    results = {n: {lv: r[lv] for lv in levels} for n, r in results.items()}

    doc = {"schema": SCHEMA, "gcc": GCC_VERSION if folder.parts[-len(Path(TESTS).parts):] == Path(TESTS).parts else None,
           "compiler": chain.version(), "board": a.board, "levels": levels, "max_insns": a.max_insns,
           "summary": count(results, levels), "tests": results}
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")

    if len(tests) <= 10 or a.verbose:
        for name, by_level in results.items():
            for level, r in by_level.items():
                print(f"{name} -{level}: {r['outcome']}" + (f" ({r['detail']})" if r["detail"] else ""))
        print()
    print(table(results, levels))
    new, fixed = judge(results, known)
    failures = sum(r["outcome"] in BAD for t in results.values() for r in t.values())
    print(f"\nFailures: {failures}, of which known: {failures - len(new)}, new: {len(new)}")
    if new:
        print("\nNew failures, in the format of known_failures.txt:")
        for name, level, r, entry in new:
            note = f" [listed as {entry[2]}]" if entry else ""
            print(f"{name} {level} {r['outcome']} {r['detail']}{note}")
    if fixed:
        print("\nListed as known failures, but they pass now. Please remove them from the list:")
        for name, level, r, entry in fixed:
            print(f"{name} {level} (listed as {entry[2]})")
    worse = False
    if old:
        print()
        worse = compare(old, doc)
    return 1 if new or worse else 0


def cmd_compare(a):
    return 1 if compare(load(a.old), load(a.new)) else 0


def arguments(argv):
    env = os.environ.get
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="compile, link and run tests",
                       epilog="Exit status: 0 no new failure, 1 a new failure, 2 the runner could not work.")
    r.add_argument("names", nargs="*", help="test names or patterns, such as 'pr2*'; default: all")
    r.add_argument("--levels", default="O0,Os,O2", help=f"from {','.join(LEVELS)}; default %(default)s")
    r.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1), help="tests at the same time; default %(default)s")
    r.add_argument("--max-insns", type=int, default=500_000_000, help="instruction limit of one test; default %(default)s")
    r.add_argument("--json", metavar="FILE", help="write all results to FILE")
    r.add_argument("--compare", metavar="OLD", help="compare with an earlier result file")
    r.add_argument("--known", default=str(HERE / "known_failures.txt"), metavar="FILE", help="list of known failures")
    r.add_argument("--no-known", action="store_true", help="treat every failure as new")
    r.add_argument("--keep", metavar="DIR", help="keep the linked programs in DIR")
    r.add_argument("-v", "--verbose", action="store_true", help="print every result")
    r.add_argument("--tests", default=env("TORTURE_DIR", str(HERE / f"downloads/gcc-{GCC_VERSION}")), metavar="DIR",
                   help="where setup.sh put the tests (or TORTURE_DIR)")
    r.add_argument("--llvm", default=env("AEON_LLVM_BIN", str(ROOT / "toolchain-work/llvm-build/bin")), metavar="DIR",
                   help="folder with clang and ld.lld (or AEON_LLVM_BIN)")
    r.add_argument("--emu", default=env("EMU_BIN", str(ROOT / "emulator-rs/target/release/emu")), metavar="FILE",
                   help="the emulator program (or EMU_BIN)")
    r.add_argument("--runtime", default=env("AEON_RUNTIME", str(HERE.parent / "runtime")), metavar="DIR",
                   help="folder with aeon_rt.ll and memlib.c (or AEON_RUNTIME)")
    r.add_argument("--board", default=tc.COMPILER_BOARD, help="the compiler's board, which decides the allowed instructions; default %(default)s")
    r.set_defaults(run=cmd_run)
    c = sub.add_parser("compare", help="compare two result files", epilog="Exit status: 1 if a test that passed does not pass now.")
    c.add_argument("old")
    c.add_argument("new")
    c.set_defaults(run=cmd_compare)
    a = p.parse_args(argv)
    if a.command == "run" and a.jobs < 1:
        p.error("--jobs must be at least 1")
    return a


def main(argv=None):
    a = arguments(argv)
    try:
        return a.run(a)
    except tc.ToolError as e:
        print(f"torture: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\ntorture: stopped", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
