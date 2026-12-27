"""`mstarfw publish-check`: lists git-tracked files that must not be published.

Reads names and bytes of tracked files only (`git ls-files`); never opens a device and never prints file content, only names and counts.
A finding is one of: a binary extension, an image-like file under firmware-library/, a large high-entropy file, a run of 33+ hex characters that is
not a declared hash. Synthetic test fixtures are listed in an allowlist file (one glob per line, `#` comments).
"""

from __future__ import annotations

import fnmatch
import hashlib
import math
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from mstarfw.core.errors import MstarfwError
from mstarfw.image import anchorpolicy, hdcpscan

BINARY_EXT = (".bin", ".dat", ".dmg", ".exe", ".zip", ".7z", ".rom", ".img", ".module")
TEXT_OK_IN_LIBRARY = (".json", ".md")
ENTROPY_MIN_SIZE = 64 * 1024
ENTROPY_BITS = 7.5
HASH_WORD = re.compile(r"sha-?256|sha_?256|image-sha256|base_sha256|output_sha256|sha1|sha-?1\b|md5|hash|digest|parent|children|sha\b|shasum|fingerprint|checksum|sha_|member_of", re.I)
HEX_RUN = re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{33,}(?![0-9A-Fa-f])")
# A key or column name that declares its value a digest (rule 2): exactly 64 hex characters bound to such a name are a declared sha256.
DIGEST_NAME = re.compile(r"sha-?256|sha_?256|hash|digest|checksum|fingerprint|artifact$|artifact_", re.I)
DIGEST_PAIR = re.compile(r"(?:[\"']([^\"'\n]{1,60})[\"']|\b([A-Za-z_][A-Za-z0-9_]*))\s*[:=]\s*[\"']([0-9A-Fa-f]{64})[\"']")  # "key": "<64>" or NAME = "<64>"
# A line that says the 40 hex characters are a git commit id (rule 3): `commit`, `llvm`, `changelist`, `rev-parse` or the `git:` form.
GIT_COMMIT_LINE = re.compile(r"\bcommit\b|\bllvm\b|\bchangelist\b|rev-parse|\bgit:", re.I)
BARE_ITEM = re.compile(r"^\s*[\"']?[0-9A-Fa-f]{40,64}[\"']?,?\s*$")
HASHED_TEXT = (".md", ".json", ".toml", ".tsv", ".txt", ".csv", ".yml", ".yaml", ".py", ".rs", ".sh", ".cfg", ".ini", ".html")


@dataclass
class Finding:
    path: str
    rule: str  # binary-extension | library-image | high-entropy | hex-run | hdcp-shape | hdcp-tripwire | anchor-cap | allowlist-stale
    detail: str
    line: int = 0  # 1-based line of the block (hdcp-shape); 0 when the finding is about the whole file


def entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = [0] * 256
    for b in data:
        counts[b] += 1
    n = len(data)
    return -sum(c / n * math.log2(c / n) for c in counts if c)


def tracked_files(repo: Path) -> list[str]:
    try:
        r = subprocess.run(["git", "-C", str(repo), "ls-files", "-z"], capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as e:
        raise MstarfwError(f"publish-check needs a git repository at {repo}: {e}") from e
    return sorted(p for p in r.stdout.decode("utf-8", "surrogateescape").split("\0") if p)


def load_allowlist(path: Path | None) -> list[str]:
    if path is None or not path.is_file():
        return []
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.lstrip().startswith("#")]


def _allowed(rel: str, allow: list[str]) -> bool:
    return any(fnmatch.fnmatch(rel, g) for g in allow)


def _hash_context(lines: list[str], i: int) -> bool:
    """True when line `i` names a hash itself, or sits in a table or list that does.

    Looked at: the line, the two lines above it (a JSON key naming an array of hashes), the header of a Markdown table (`|` rows),
    and the first line of a tab-separated file.
    """
    if HASH_WORD.search(lines[i]):
        return True
    if any(HASH_WORD.search(x) for x in lines[max(0, i - 2):i]):
        return True
    if BARE_ITEM.match(lines[i]):  # an item of a list of bare values: the line above the list names it
        j = i
        while j > 0 and BARE_ITEM.match(lines[j - 1]):
            j -= 1
        if j > 0 and HASH_WORD.search(lines[j - 1]):
            return True
    if lines[i].lstrip().startswith("|"):
        j = i
        while j > 0 and lines[j - 1].lstrip().startswith("|"):
            j -= 1
        return any(HASH_WORD.search(x) for x in lines[j:j + 2])
    return "\t" in lines[i] and bool(HASH_WORD.search(lines[0]))


def _digest_header(lines: list[str]) -> list[str]:
    """Column names of a tab-separated file: its first line that is not a `#` comment, when it has tabs (else empty)."""
    for ln in lines:
        if ln.strip() and not ln.lstrip().startswith("#"):
            return [c.strip() for c in ln.split("\t")] if "\t" in ln else []
    return []


def _declared_digest(line: str, m: re.Match[str], header: list[str]) -> bool:
    """True for a 64 character run that is the whole value of a key or column named like a digest (`"artifact": "<64 hex>"`, `DELL_SHA256 = "<64 hex>"`, a TSV cell
    under a header such as `body_sha256`). A run of any other length, or one inside a longer string, never qualifies."""
    if len(m.group()) != 64:
        return False
    for pm in DIGEST_PAIR.finditer(line):
        if pm.start(3) == m.start() and DIGEST_NAME.search(pm.group(1) or pm.group(2)):
            return True
    if header and "\t" in line:
        cells = line.split("\t")
        pos = 0
        for k, cell in enumerate(cells):
            if pos <= m.start() < pos + len(cell):
                return cell.strip() == m.group() and k < len(header) and bool(DIGEST_NAME.search(header[k]))
            pos += len(cell) + 1
    return False


def _hex_runs(text: str) -> int:
    """Number of hex runs of 33+ characters that are not a declared digest.

    Not counted: a run with no decimal digit (a map bar such as `BBBDAAAA`, not data); a 40 or 64 character run (SHA-1, SHA-256)
    where the line, the table or the lines above name a hash; a 40 character run in a URL or on a line naming a git commit (a commit id);
    a 64 character run that is the whole value of a key or TSV column named like a digest (`_declared_digest`).
    """
    bad = 0
    lines = text.splitlines()
    header = _digest_header(lines)
    for i, line in enumerate(lines):
        for m in HEX_RUN.finditer(line):
            run, n = m.group(), len(m.group())
            if not any(c.isdigit() for c in run):
                continue
            if n in (40, 64) and _hash_context(lines, i):
                continue
            if n == 40 and ("://" in line or GIT_COMMIT_LINE.search(line)):
                continue
            if _declared_digest(line, m, header):
                continue
            bad += 1
    return bad


def check_file(rel: str, data: bytes) -> list[Finding]:
    low = rel.lower()
    out: list[Finding] = []
    if low.endswith(BINARY_EXT):
        out.append(Finding(rel, "binary-extension", f"{Path(low).suffix} file"))
    elif low.startswith("firmware-library/") and not low.endswith(TEXT_OK_IN_LIBRARY) and Path(low).suffix not in (".py", ".txt", ".toml") and Path(low).name not in (".gitignore", ".gitkeep"):
        out.append(Finding(rel, "library-image", "firmware-library file that is not json or md"))
    if len(data) > ENTROPY_MIN_SIZE and not out and (e := entropy(data)) > ENTROPY_BITS:
        out.append(Finding(rel, "high-entropy", f"{len(data)} bytes, {e:.2f} bits per byte"))
    if not out and low.endswith(HASHED_TEXT):
        try:
            n = _hex_runs(data.decode("utf-8"))
        except UnicodeDecodeError:
            n = 0
        if n:
            out.append(Finding(rel, "hex-run", f"{n} run(s) of 33+ hex characters outside a declared hash"))
    return out + check_hdcp(rel, data, len(data))


def check_hdcp(rel: str, data: bytes | None, size: int | None) -> list[Finding]:
    """`hdcp-shape` and `hdcp-tripwire` findings (image/hdcpscan.py). Details hold lengths and line numbers only, never matched text.
    `data` None means the content is not to be read (a `secure/` path): only the name and size are judged."""
    out: list[Finding] = []
    why = hdcpscan.tripwire(rel, size)
    if why:
        out.append(Finding(rel, "hdcp-tripwire", why))
        if hdcpscan.in_secure_dir(rel):
            return out
    if data is not None:
        for h in hdcpscan.scan_bytes(data)[:hdcpscan.MAX_PER_FILE]:
            unit = "rows" if h.form == "table" else "bytes"
            out.append(Finding(rel, "hdcp-shape", f"line {h.line}: key-shaped {h.form} block of {h.length} {unit}", h.line))
    return out


def anchor_cap_findings(repo: Path, allow: list[str]) -> list[Finding]:
    """`anchor-cap`: committed recipe literals longer than the cap (image/anchorpolicy.py). Location names and byte counts only."""
    out: list[Finding] = []
    for f in anchorpolicy.recipe_files(repo):
        rel = f.relative_to(repo).as_posix()
        if _allowed(rel, allow):
            continue
        try:
            bad = anchorpolicy.lint_file(f)
        except (ValueError, OSError) as e:  # tomllib.TOMLDecodeError and json.JSONDecodeError are ValueErrors
            out.append(Finding(rel, "anchor-cap", f"recipe file does not parse ({type(e).__name__}); the cap cannot be checked"))
            continue
        out += [Finding(rel, "anchor-cap", f"{where}: {n} bytes, cap {anchorpolicy.MAX_LITERAL_BYTES}") for where, n in bad]
    return out


def untracked_files(repo: Path) -> list[str]:
    """Files not yet tracked and not ignored (about to be tracked). Names only."""
    try:
        r = subprocess.run(["git", "-C", str(repo), "ls-files", "-z", "--others", "--exclude-standard"], capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return []
    return sorted(p for p in r.stdout.decode("utf-8", "surrogateescape").split("\0") if p)


RULES = ("binary-extension", "library-image", "high-entropy", "hex-run", "hdcp-shape", "hdcp-tripwire", "anchor-cap")
REVIEWED_COLUMNS = ("path", "rules", "sha256", "reason")


@dataclass
class Reviewed:
    """One reviewed exception: this exact file, with this exact content, is a confirmed false positive of these rules."""
    path: str
    rules: tuple[str, ...]
    sha256: str
    reason: str


@dataclass
class Result:
    findings: list[Finding]
    checked: int
    allowed: list[tuple[Reviewed, list[Finding]]]  # reviewed exceptions that suppressed something
    unused: list[Reviewed]  # reviewed exceptions that suppressed nothing (file gone, or rule no longer fires)


def load_reviewed(path: Path | None) -> list[Reviewed]:
    """Reviewed allowlist: tab-separated `path  rules  sha256  reason`, `#` comments. Exact paths only (no globs), a reason is required,
    and the entry is pinned to the sha256 of the file so a later change to the file needs a new review."""
    if path is None or not path.is_file():
        return []
    out: list[Reviewed] = []
    seen: set[str] = set()
    for n, ln in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        cols = ln.split("\t")
        where = f"{path}:{n}"
        if tuple(c.strip() for c in cols) == REVIEWED_COLUMNS:
            continue
        if len(cols) != 4:
            raise MstarfwError(f"{where}: expected 4 tab-separated columns {', '.join(REVIEWED_COLUMNS)}")
        rel, rules, sha, reason = (c.strip() for c in cols)
        if any(ch in rel for ch in "*?["):
            raise MstarfwError(f"{where}: reviewed entries name one exact path, not a glob")
        bad = [r for r in rules.split(",") if r not in RULES]
        if bad or not rules:
            raise MstarfwError(f"{where}: rules must be a comma list of {', '.join(RULES)}")
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise MstarfwError(f"{where}: sha256 must be 64 lowercase hex characters (the file content hash at review time)")
        if len(reason) < 12:
            raise MstarfwError(f"{where}: a reason is required")
        if rel in seen:
            raise MstarfwError(f"{where}: {rel} is listed twice")
        seen.add(rel)
        out.append(Reviewed(rel, tuple(rules.split(",")), sha, reason))
    return out


def run_full(repo: Path, allowlist: Path | None = None, files: list[str] | None = None, reviewed: Path | None = None) -> Result:
    """Check tracked files. Globs in `allowlist` skip a file entirely; `reviewed` entries suppress named rules while the content hash matches
    (a changed file is reported as `allowlist-stale`). Missing tracked files (deleted in the work tree) are skipped."""
    allow = load_allowlist(allowlist)
    rev = {e.path: e for e in load_reviewed(reviewed)}
    tracked = files is None
    rels = files if files is not None else tracked_files(repo)
    candidates = [r for r in untracked_files(repo) if r not in set(rels)] if tracked else []  # about to be tracked: hdcp rules only
    anchor: dict[str, list[Finding]] = {}
    for f in anchor_cap_findings(repo, allow) if tracked else []:
        anchor.setdefault(f.path, []).append(f)
    findings: list[Finding] = []
    allowed: dict[str, list[Finding]] = {}
    n = 0
    for rel in [*rels, *candidates]:
        if _allowed(rel, allow):
            continue
        p = repo / rel
        if not p.is_file():
            continue
        counted = rel not in candidates
        n += counted
        if hdcpscan.in_secure_dir(rel):  # name and size only: the file is never opened, and a pin cannot cover it
            findings += check_hdcp(rel, None, p.stat().st_size)
            continue
        data = p.read_bytes()
        found = (check_file(rel, data) if counted else check_hdcp(rel, data, len(data))) + anchor.get(rel, [])
        e = rev.get(rel)
        if not found or e is None:
            findings += found
            continue
        covered = [f for f in found if f.rule in e.rules]
        rest = [f for f in found if f.rule not in e.rules]
        if covered and hashlib.sha256(data).hexdigest() != e.sha256:
            findings.append(Finding(rel, "allowlist-stale", "content changed since it was reviewed; review again and update the pin in the reviewed allowlist"))
            findings += found
            continue
        findings += rest
        if covered:
            allowed.setdefault(rel, []).extend(covered)
    return Result(findings, n, [(rev[k], v) for k, v in sorted(allowed.items())], [e for e in rev.values() if e.path not in allowed])


def run(repo: Path, allowlist: Path | None = None, files: list[str] | None = None) -> tuple[list[Finding], int]:
    """(findings, files checked), without the reviewed allowlist."""
    r = run_full(repo, allowlist, files)
    return r.findings, r.checked
