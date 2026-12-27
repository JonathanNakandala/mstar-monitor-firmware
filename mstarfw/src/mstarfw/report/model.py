"""The Report model: what every analysis command returns. Renderers (text, JSON, Markdown, HTML) live beside it.

A command builds a `Report`, hands it to `commands._common.emit` and returns. Nothing here prints or touches files.

Severity ladder: `ok` < `info` < `warn` < `fail`. Evidence tag: "[C]" confirmed, "[I]" inferred, "[U]" unknown/untested
(the project's convention), or "" when not applicable.

Exit codes (see `exit_code`): 0 ok (no warn/fail findings), 1 findings (any warn or fail), 2 usage error, 3 input error
(file missing, not an image, refused), 4 the file is not firmware at all (`identify` and `triage`, set with `exit_override`). `exit_policy="ladder"` is the one legacy exception, kept for `mstarfw check`:
0 ok, 1 warnings, 2 failures.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SEVERITIES = ("ok", "info", "warn", "fail")
RANK = {s: i for i, s in enumerate(SEVERITIES)}
EXIT_OK, EXIT_FINDINGS, EXIT_USAGE, EXIT_INPUT, EXIT_NOT_FIRMWARE = 0, 1, 2, 3, 4
SCHEMA_ID = "mstarfw.report/1"


@dataclass
class Finding:
    severity: str
    code: str
    message: str
    evidence: str = ""  # "[C]", "[I]", "[U]" or ""
    location: str = ""  # "0x1234", "partition 0820", ...

    def __post_init__(self) -> None:
        if self.severity not in RANK:
            raise ValueError(f"severity must be one of {SEVERITIES}, not {self.severity!r}")

    def as_dict(self) -> dict[str, Any]:
        return {"severity": self.severity, "code": self.code, "message": self.message, "evidence": self.evidence,
                "location": self.location}


@dataclass
class Table:
    columns: list[str]
    rows: list[list[Any]]
    caption: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"columns": list(self.columns), "rows": [list(r) for r in self.rows], "caption": self.caption}


@dataclass
class Section:
    title: str
    text: str = ""
    tables: list[Table] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    pre: bool = False  # `text` is preformatted (keep line breaks): Markdown fences it, HTML uses <pre>

    def as_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"title": self.title, "text": self.text, "tables": [t.as_dict() for t in self.tables],
                             "findings": [f.as_dict() for f in self.findings]}
        if self.pre:
            d["pre"] = True
        return d


@dataclass
class Report:
    command: str  # "check", "compare summary"
    title: str  # one line; the first line of text output
    subject: str = ""  # what was analysed (a path, a label list)
    findings: list[Finding] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # plain lines after the findings
    data: dict[str, Any] = field(default_factory=dict)  # machine payload (JSON only); must be JSON serialisable
    result: str = ""  # final text line ("result: ok"); optional
    exit_policy: str = "standard"  # "standard" or "ladder"
    legacy_text: str | None = None  # transitional: a command's pre-Report text output, used for --format text

    exit_override: int | None = None  # the command decided the exit code itself

    def add(self, severity: str, code: str, message: str, evidence: str = "", location: str = "") -> Finding:
        f = Finding(severity, code, message, evidence, location)
        self.findings.append(f)
        return f

    def section(self, title: str, text: str = "") -> Section:
        s = Section(title, text)
        self.sections.append(s)
        return s

    def all_findings(self) -> list[Finding]:
        return self.findings + [f for s in self.sections for f in s.findings]

    @property
    def worst(self) -> str:
        return max((f.severity for f in self.all_findings()), key=RANK.__getitem__, default="ok")

    @property
    def exit_code(self) -> int:
        if self.exit_override is not None:
            return self.exit_override
        w = RANK[self.worst]
        if self.exit_policy == "ladder":
            return 0 if w <= RANK["info"] else (1 if w == RANK["warn"] else 2)
        return EXIT_FINDINGS if w >= RANK["warn"] else EXIT_OK

    def as_dict(self) -> dict[str, Any]:
        return {"schema": SCHEMA_ID, "command": self.command, "title": self.title, "subject": self.subject,
                "exit_code": self.exit_code, "worst": self.worst, "result": self.result,
                "findings": [f.as_dict() for f in self.findings], "sections": [s.as_dict() for s in self.sections],
                "notes": list(self.notes), "data": self.data}
