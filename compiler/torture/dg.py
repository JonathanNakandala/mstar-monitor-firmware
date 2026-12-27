"""Read the test instructions ("dg- directives") that GCC's tests carry in comments, and the small .x files beside
some tests, and decide how our compiler should be called for a test, or why the test does not apply.

Only the parts that the C torture tests use are understood. Anything else makes the test "not applicable" with a
reason that names it; it is never skipped silently. Nothing from a test file is executed here: the Tcl syntax is read
by the small parser below.
"""
import ast
import fnmatch
import re
from dataclasses import dataclass, field

TRIPLET = "aeon-unknown-elf"
STACK_BYTES = 64 * 1024 * 1024   # at least this much is free below the initial stack pointer (torture.py, SP)

# What our compiler, runtime and emulator offer, by GCC's names for it ("effective targets").
# True, or the reason why not.
TARGET_HAS = {
    "int32": True, "int32plus": True, "longlong64": True, "double64": True, "double64plus": True, "size20plus": True,
    "size32plus": True, "stdint_types": True, "label_values": True, "indirect_jumps": True, "indirect_calls": True,
    "return_address": True, "nonlocal_goto": True, "alias": True, "weak": True,
    "freestanding": True,
    "run_expensive_tests": True,
    "trampolines": "clang has no nested functions",
    "untyped_assembly": "clang has no __builtin_apply",
    "int128": "no 128-bit integers on a 32-bit target",
    "dfp": "no decimal floating point", "dfprt": "no decimal floating point",
    "c99_runtime": "no C99 maths library",
    "fileio": "no files", "mmap": "no mmap", "signal": "no signals", "unwrapped": "no files",
    "newlib_nano_io": "not newlib", "vxworks_kernel": "not VxWorks", "ia32": "not x86", "fpic": "no position-independent code",
    "nvptx_softstack": "not nvptx", "ti_c67x": "not tic6x", "coldfire_fpu": "not ColdFire", "hard_float": "soft float only",
}

# Options that name one optimisation pass of GCC. They choose how GCC reaches the same result, so they are left out,
# and the result file lists them.
GCC_PASSES = re.compile(
    r"-f(no-)?(tree-[a-z-]+|ipa-[a-z-]+|ira-[a-z-]+|modulo-sched|tracer|vect-cost-model|early-inlining|optimize-strlen|"
    r"expensive-optimizations|dce|dse|ivopts|gcse)$")
# Options that clang has too, with the same meaning.
SHARED = re.compile(
    r"-(O[0123sgz]?|std=[a-z0-9]+|D\w+(=.*)?|ffast-math|fgnu89-inline|finput-charset=utf-8|finstrument-functions|"
    r"fnon-call-exceptions|f(no-)?(wrapv|strict-overflow|strict-aliasing|common|inline|inline-functions|omit-frame-pointer|"
    r"trapping-math|builtin|builtin-\w+))$")
NO_EFFECT = {"dg-prune-output", "dg-final", "dg-xfail-if", "dg-xfail-run-if", "dg-warning", "dg-message", "dg-bogus"}


class NotUnderstood(Exception):
    """The test uses something this file does not handle; the text is the reason."""


@dataclass
class Plan:
    flags: list = field(default_factory=list)      # compiler options from the test
    left_out: list = field(default_factory=list)   # GCC-only options that were dropped
    skip: str = ""                                 # not empty: not applicable, and why
    time_factor: float = 1.0
    xfail: str = ""                                # GCC itself expects a failure for this target


def tcl_words(text):
    """Split like a Tcl list: words, "quoted words" and {braced words}. Braces and quotes are removed one level deep.
    [command words] stay whole, brackets included."""
    words, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif c in "{[":
            close, depth, j = {"{": "}", "[": "]"}[c], 0, i
            while j < n:
                if text[j] == "\\":
                    j += 1
                elif text[j] == c:
                    depth += 1
                elif text[j] == close:
                    depth -= 1
                    if not depth:
                        break
                j += 1
            if j >= n:
                raise NotUnderstood("unbalanced brackets in a test instruction")
            words.append(text[i + 1:j] if c == "{" else text[i:j + 1])
            i = j + 1
        elif c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            if j >= n:
                raise NotUnderstood("unbalanced quotes in a test instruction")
            words.append(text[i + 1:j])
            i = j + 1
        else:
            j = i
            while j < n and not text[j].isspace():
                j += 1
            words.append(text[i:j])
            i = j
    return words


def has(name):
    """True or False for an effective target; raises for a name that is not in the table."""
    if name not in TARGET_HAS:
        raise NotUnderstood(f"unknown effective target {name}")
    return TARGET_HAS[name] is True


def why_not(name):
    has(name)
    return TARGET_HAS[name] if TARGET_HAS[name] is not True else ""


def boolean(tokens, atom):
    """Evaluate `! a && b || c` over a token list. Every atom is looked at, so an unknown name always raises."""
    def either():
        value = both()
        while tokens and tokens[0] == "||":
            tokens.pop(0)
            right = both()
            value = value or right
        return value

    def both():
        value = single()
        while tokens and tokens[0] == "&&":
            tokens.pop(0)
            right = single()
            value = value and right
        return value

    def single():
        if not tokens:
            raise NotUnderstood("incomplete condition")
        token = tokens.pop(0)
        return not single() if token == "!" else atom(token)

    value = either()
    if tokens:
        raise NotUnderstood(f"condition not understood near {tokens[0]!r}")
    return value


def selector(text):
    """Does a GCC target selector, such as `{ ! size20plus }` or `avr-*-* nvptx-*-*`, match our target?"""
    words = tcl_words(text)
    if not words:
        return False
    if any(w in ("!", "&&", "||") for w in words):
        return boolean(words, selector)
    if len(words) > 1:
        return any([selector(w) for w in words])
    word = words[0]
    if word != text.strip():
        return selector(word)
    if "-" in word:
        return fnmatch.fnmatchcase(TRIPLET, word)
    return has(word)


def applies(words):
    """The optional last word `target SELECTOR` of a directive. True if it is absent or matches."""
    if not words:
        return True
    kind, _, rest = words[0].strip().partition(" ")
    if kind != "target":
        raise NotUnderstood(f"selector {kind!r}")
    return selector(rest)


def number(text):
    """A size such as `128 * 128 * 4 + 1024`."""
    def value(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return node.value
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mult)):
            left, right = value(node.left), value(node.right)
            return left + right if isinstance(node.op, ast.Add) else left * right
        raise NotUnderstood(f"size {text!r}")
    try:
        return value(ast.parse(text.strip(), mode="eval").body)
    except SyntaxError:
        raise NotUnderstood(f"size {text!r}") from None


def flags_match(flags, patterns):
    """GCC's rule for option lists: "*" matches always, "" never, otherwise all options of one entry must be present."""
    for pattern in patterns:
        want = pattern.split()
        if want and all(p == "*" or any(fnmatch.fnmatchcase(f, p) for f in flags) for p in want):
            return True
    return False


def condition_lists(words, flags):
    """The `{ selector } { include options } { exclude options }` tail of dg-skip-if and dg-xfail-if."""
    if not words or not selector(words[0]):
        return False
    include = tcl_words(words[1]) if len(words) > 1 else ["*"]
    exclude = tcl_words(words[2]) if len(words) > 2 else []
    return flags_match(flags, include or ["*"]) and not flags_match(flags, exclude)


def add_options(plan, options):
    for option in options:
        # Warnings are off, and torture.py already asks clang to accept old C, so these two cannot matter.
        if option == "-fpermissive" or option.startswith("-W") and not option.startswith("-Wl,"):
            plan.left_out.append(option)
        elif GCC_PASSES.match(option):
            plan.left_out.append(option)
        elif SHARED.match(option):
            plan.flags.append(option)
        else:
            raise NotUnderstood(f"option {option}")


def directives(source):
    """[(name, [words])] in file order. As in GCC, a directive is on one line."""
    found = []
    for line in source.splitlines():
        for m in re.finditer(r"\{\s*(?=dg-[a-z-]+\s)", line):
            words = tcl_words(line[m.start():])
            inner = tcl_words(words[0])
            found.append((inner[0], inner[1:]))
    return found


def plan_from_source(source, level):
    """The plan for one test source at one level (`-Os`). A skip reason wins over everything else."""
    plan = Plan()
    try:
        skips = []
        options, extra = [], []
        for name, words in directives(source):
            if name == "dg-do":
                if words[0] != "run":
                    skips.append(f"the test is only {words[0]}ed, not run")
                elif not applies(words[1:]):
                    skips.append(f"GCC runs it only on: {words[1].strip()}")
            elif name == "dg-options":
                if applies(words[1:]):
                    options = tcl_words(words[0])
            elif name == "dg-additional-options":
                if applies(words[1:]):
                    extra += tcl_words(words[0])
            elif name == "dg-add-options":
                # ieee: always on here. stack_size: our stack is large. c99_runtime: nothing to add.
                if words[0] not in ("ieee", "stack_size", "c99_runtime"):
                    raise NotUnderstood(f"dg-add-options {words[0]}")
            elif name == "dg-require-effective-target":
                if applies(words[1:]) and why_not(words[0]):
                    skips.append(f"needs {words[0]}: {why_not(words[0])}")
            elif name in ("dg-require-alias", "dg-require-weak"):
                pass
            elif name == "dg-require-stack-size":
                if number(words[0]) > STACK_BYTES:
                    skips.append(f"needs a stack of {number(words[0])} bytes")
            elif name == "dg-timeout-factor":
                if applies(words[1:]):
                    plan.time_factor = float(words[0])
            elif name == "dg-skip-if":
                if condition_lists(words[1:], [level, *options, *extra]):
                    skips.append(f"the test skips this target: {words[0] or words[1].strip()}")
            elif name in NO_EFFECT:
                if name.startswith("dg-xfail") and condition_lists(words[1:], [level, *options, *extra]):
                    plan.xfail = words[0] or "expected by GCC"
            else:
                raise NotUnderstood(name)
        if skips:
            plan.skip = "; ".join(dict.fromkeys(skips))
            return plan
        add_options(plan, options + extra)
    except NotUnderstood as e:
        plan.skip = f"not handled by this runner: {e}"
    return plan


# ---- the .x files of the ieee and builtins folders ----

def tcl_commands(text):
    """Split a script into commands (each a list of words) at line ends and semicolons outside braces."""
    text = "\n".join("" if line.lstrip().startswith("#") else line for line in text.splitlines())
    commands, start, depth, i = [], 0, 0, 0
    while i <= len(text):
        c = text[i] if i < len(text) else "\n"
        if c == "\\":
            i += 2
            continue
        depth += (c in "{[") - (c in "}]")
        if depth == 0 and c in "\n;":
            words = tcl_words(text[start:i])
            if words:
                commands.append(words)
            start = i + 1
        i += 1
    if depth:
        raise NotUnderstood("unbalanced brackets in the .x file")
    return commands


def x_condition(text):
    def atom(token):
        m = re.fullmatch(r'\[\s*istarget\s+"?([^"\s]+?)"?\s*\]', token)
        if m:
            return fnmatch.fnmatchcase(TRIPLET, m.group(1).replace("\\", ""))
        m = re.fullmatch(r"\[\s*check_effective_target_(\w+)\s*\]", token)
        if m:
            return has(m.group(1))
        if re.fullmatch(r'\[\s*string[ -]match "[^"]*" \$CFLAGS\s*\]', token):
            return False                        # GCC's own way to pass options to a whole run; not used here
        raise NotUnderstood(f"condition {token!r} in the .x file")
    return boolean(tcl_words(text), atom)


def plan_from_x(text):
    """The plan of a .x file: extra options, or a skip if it returns a value other than 0."""
    plan, options = Plan(), []

    def run(commands):
        for words in commands:
            if words[0] in ("load_lib", "global"):
                continue
            if words[0] == "return":
                return words[1] if len(words) > 1 else "0"
            if words[:2] == ["lappend", "additional_flags"]:
                options.extend(words[2:])
            elif words[:2] == ["set", "additional_flags"]:
                options[:] = words[2].split()
            elif words[:2] == ["set", "torture_eval_before_compile"]:
                # Used only to leave out -flto and -Og, which this runner does not offer.
                if not re.fullmatch(r"\s*if\s*\{\[string match \{\*-(flto|Og)\*\} \"\$option\"\]\}\s*\{\s*continue\s*\}\s*", words[2]):
                    raise NotUnderstood("torture_eval_before_compile in the .x file")
            elif words[0] == "if" and len(words) == 3:
                if x_condition(words[1]):
                    value = run(tcl_commands(words[2]))
                    if value is not None:
                        return value
            else:
                raise NotUnderstood(f"{' '.join(words[:2])} in the .x file")
        return None

    try:
        if (run(tcl_commands(text)) or "0") != "0":
            plan.skip = "the test's .x file skips this target"
            return plan
        add_options(plan, options)
    except NotUnderstood as e:
        plan.skip = f"not handled by this runner: {e}"
    return plan
