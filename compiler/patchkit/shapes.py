"""Call shapes that no stock code shows, refused at the boundary between our code and the stock application.

Our clang and the compiler the firmware was made with may agree on them, but nothing in the firmware shows it:

* a struct or union of 8 bytes or less passed or returned by value;
* a named 64-bit argument (`long long`, `double`) that does not start in r3 or r5;
* a `float`, `double` or struct variadic argument, or `va_arg` of one in a function stock code calls.

A call is at the boundary when its function has no body in the patch's C sources (stock code, or assembly) or when it goes through a
function pointer, which may hold a stock address. A function of ours is at the boundary when stock code can reach it: it is named by
a hook or by assembly, or its address is taken. The types come from clang's JSON AST; sizes are lower bounds, so a type that cannot
be sized counts as small.
"""
from __future__ import annotations

import re

QUALIFIERS = re.compile(r"\b(const|volatile|restrict|_Atomic|__unaligned)\b")
ASM_CALL = re.compile(r"\bbg\.(?:jal|j)\s+([A-Za-z_]\w*)")
SCALARS = {1: ("char", "signed char", "unsigned char", "_Bool"), 2: ("short", "unsigned short"),
           4: ("int", "unsigned int", "long", "unsigned long", "float"),
           8: ("long long", "unsigned long long", "double", "long double")}
SIZES = {name: n for n, names in SCALARS.items() for name in names}
FLOATING = ("float", "double", "long double")


def walk(node: dict):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack += reversed([c for c in n.get("inner", []) if c])


def type_of(node: dict) -> str:
    t = node.get("type", {})
    return t.get("desugaredQualType") or t.get("qualType", "")


def split_function(text: str) -> tuple[str, list[str], bool]:
    """(return type, parameter types, variadic) of `RET (params)` or `RET (*)(params)`."""
    text = text.strip()
    depth, start = 0, len(text) - 1
    for start in range(len(text) - 1, -1, -1):
        depth += {")": 1, "(": -1}.get(text[start], 0)
        if not depth:
            break
    params, depth, last = [], 0, ""
    for ch in text[start + 1:-1]:
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if ch == "," and not depth:
            params.append(last.strip())
            last = ""
        else:
            last += ch
    params += [last.strip()] if last.strip() not in ("", "void") else []
    ret = re.sub(r"\(\*[^()]*\)\s*$", "", text[:start].strip()).strip()
    return ret, [p for p in params if p != "..."], bool(params) and params[-1] == "..."


class Types:
    """The typedefs and records of one translation unit."""

    def __init__(self, ast: dict) -> None:
        self.typedefs: dict[str, str] = {}
        self.records: dict[str, list[dict]] = {}  # "struct X" -> complete declarations
        names: dict[str, str] = {}  # id of an unnamed record -> the typedef name clang calls it by
        for n in walk(ast):
            if n.get("kind") == "TypedefDecl":
                self.typedefs[n["name"]] = type_of(n)
                for c in walk(n):
                    if c.get("kind") == "RecordType" and "decl" in c:
                        names.setdefault(c["decl"]["id"], n["name"])
        for n in walk(ast):
            if n.get("kind") == "RecordDecl" and n.get("completeDefinition"):
                name = n.get("name") or names.get(n["id"])
                if name:
                    self.records.setdefault(f"{n['tagUsed']} {name}", []).append(n)

    def resolve(self, text: str) -> str:
        seen = set()
        while True:
            text = " ".join(QUALIFIERS.sub(" ", text).split())
            if text not in self.typedefs or text in seen:
                return text
            seen.add(text)
            text = self.typedefs[text]

    def aggregate(self, text: str) -> bool:
        t = self.resolve(text)
        return t.startswith(("struct ", "union ", "_Complex ")) and not t.endswith(("*", "]", ")"))

    def size(self, text: str, seen: tuple = ()) -> int:
        """A lower bound of sizeof; exact for plain scalars, arrays and records of them."""
        t = self.resolve(text)
        if t.startswith("_Complex "):
            return 2 * self.size(t[9:], seen)
        if m := re.fullmatch(r"(.*?)\[(\d*)\](.*)", t):
            return int(m[2] or 0) * self.size(m[1] + m[3], seen)
        if t.endswith("*") or "(*" in t:
            return 4
        if t.startswith("enum "):
            return 4
        if m := re.fullmatch(r"(?:unsigned )?_BitInt\((\d+)\)", t):
            return (int(m[1]) + 7) // 8
        if t.startswith(("struct ", "union ")) and t in self.records and t not in seen:
            return min(self.record(r, t.startswith("union "), (*seen, t)) for r in self.records[t])
        return SIZES.get(t, 0)

    def record(self, decl: dict, union: bool, seen: tuple) -> int:
        packed = any(c.get("kind") in ("PackedAttr", "MaxFieldAlignmentAttr") for c in decl.get("inner", []))
        total, widest, nested = 0, 1, None
        for f in decl.get("inner", []):
            if f.get("kind") == "RecordDecl":
                nested = f  # an unnamed member type is declared just before its field
            if f.get("kind") != "FieldDecl" or f.get("isBitfield"):
                continue
            size, align = self.size(type_of(f), seen), 1 if packed else self.align(type_of(f), seen)
            if nested and not size and re.search(r"\((unnamed|anonymous)[^()]*\)$", type_of(f)):
                size = self.record(nested, nested["tagUsed"] == "union", seen)
            widest = max(widest, align)
            total = max(total, size) if union else (total + align - 1) // align * align + size
        return (total + widest - 1) // widest * widest

    def align(self, text: str, seen: tuple) -> int:
        t = self.resolve(text)
        if "(*" in t or t.endswith("*"):
            return 4
        t = re.sub(r"\[\d*\]", "", t).strip()
        if t in self.records and t not in seen:
            decl = self.records[t][0]
            return max([self.align(type_of(f), (*seen, t)) for f in decl.get("inner", []) if f.get("kind") == "FieldDecl"] or [1])
        return SIZES.get(t, 1)

    def wide(self, text: str) -> bool:
        return not self.aggregate(text) and self.size(text) == 8 and not self.resolve(text).endswith("]")

    def floating(self, text: str) -> bool:
        return self.resolve(text) in FLOATING

    def signature(self, ret: str, args: list[str], named: int) -> list[str]:
        """What of this signature has no stock evidence."""
        out, word = [], 0
        if self.aggregate(ret):
            if self.size(ret) <= 8:
                out.append(f"the result is `{ret}`, a struct or union of 8 bytes or less")
            else:
                word = 1  # the result pointer takes r3
        for i, arg in enumerate(args):
            what = f"argument {i + 1} (`{arg}`)"
            variadic, words = i >= named, 1
            if self.aggregate(arg):
                size = self.size(arg)
                if size <= 8:
                    out.append(f"{what} is a struct or union of 8 bytes or less, passed by value")
                    words = max(1, (size + 3) // 4)
                elif variadic:
                    out.append(f"{what} is a struct passed as a variadic argument")
            elif variadic and self.floating(arg):
                out.append(f"{what} is a floating-point variadic argument")
            elif self.wide(arg):
                words = 2
                if not variadic and word not in (0, 2):
                    out.append(f"{what} is 64 bits wide and does not start in r3 or r5 (it follows {word} argument words)")
            word += words
        return out


def functions(ast: dict):
    return (n for n in walk(ast) if n.get("kind") == "FunctionDecl")


def has_body(decl: dict) -> bool:
    return any(c.get("kind") == "CompoundStmt" for c in decl.get("inner", []) if c)


def strip_casts(node: dict) -> dict:
    """The expression under parentheses, casts, `&` and `*`, which do not change which function is meant."""
    while node.get("kind") in ("ImplicitCastExpr", "ParenExpr", "CStyleCastExpr") or (
            node.get("kind") == "UnaryOperator" and node.get("opcode") in ("*", "&")):
        node = node["inner"][0]
    return node


def direct_callee(call: dict) -> dict | None:
    """The DeclRefExpr of a call of a named function, None for a call through a pointer."""
    node = call["inner"][0]
    if node.get("kind") == "ImplicitCastExpr" and node.get("castKind") not in ("FunctionToPointerDecay", "BuiltinFnToFnPtr"):
        return None  # the value of a variable
    node = strip_casts(node)
    return node if node.get("kind") == "DeclRefExpr" and node["referencedDecl"]["kind"] == "FunctionDecl" else None


def check(units: dict[str, dict], hooked: set[str], assembly: str = "", every_definition: bool = False) -> list[str]:
    """`units` {source name: JSON AST}; `hooked` names our functions that stock code jumps to; `assembly` is the patch's own
    assembly and C text, searched for calls of them; `every_definition` treats every non-static function as reachable from stock."""
    defined = {f["name"] for ast in units.values() for f in functions(ast) if has_body(f)}
    exposed = hooked | set(ASM_CALL.findall(assembly))
    for ast in units.values():
        callees = {id(d) for n in walk(ast) if n.get("kind") == "CallExpr" and (d := direct_callee(n))}
        exposed |= {n["referencedDecl"]["name"] for n in walk(ast) if n.get("kind") == "DeclRefExpr" and id(n) not in callees
                    and n.get("referencedDecl", {}).get("kind") == "FunctionDecl"}
    out = []
    for source, ast in units.items():
        types = Types(ast)
        decls = {f["id"]: f for f in functions(ast)}
        for fn in decls.values():
            if not has_body(fn):
                continue
            name = fn["name"]
            ours = name in exposed or (every_definition and fn.get("storageClass") != "static")
            if ours:
                params = [type_of(p) for p in fn.get("inner", []) if p and p.get("kind") == "ParmVarDecl"]
                ret = split_function(type_of(fn))[0]
                out += [f"{source}: {name}, which stock code can call: {x}" for x in types.signature(ret, params, len(params))]
            for node in walk(fn):
                if ours and node.get("kind") == "VAArgExpr":
                    t = type_of(node)
                    if types.floating(t) or types.aggregate(t):
                        out.append(f"{source}: {name}, which stock code can call, reads a variadic `{t}`")
                if node.get("kind") != "CallExpr":
                    continue
                ref = direct_callee(node)
                if ref:
                    target = ref["referencedDecl"]["name"]
                    if target in defined or target.startswith("__builtin_"):
                        continue
                    who = f"the call of {target}"
                else:
                    who = "a call through a function pointer (which may hold a stock address)"
                args = [type_of(a) for a in node["inner"][1:]]
                _, params, variadic = split_function(type_of(node["inner"][0]))  # the type called, casts included
                found = types.signature(type_of(node), args, len(params) if variadic else len(args))
                out += [f"{source}: {name}: {who}: {x}" for x in found]
    return list(dict.fromkeys(out))
