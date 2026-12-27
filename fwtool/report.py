"""Reports that fwtool reads before it writes a built image.

The reports are plain JSON: fwtool does not import mstarfw. The preflight report
(`mstarfw.preflight-usb/1`, mstarfw `preflight --target usb`) is the reviewed statement of what the
write will do: which sectors, in which class and order. This module re-checks it against the plan
fwtool computes itself from the chip and the target, with fwtool's own classifier (layout.write_class):
two independent classifiers, and a disagreement means no erase. The reports only ever refuse; they
never authorise anything the planner would refuse, and they carry no sealed or key bytes (offsets,
lengths and hashes only).

Optional extra evidence, enforced when given: the build report of `mstarfw build run` (the built image's
hash, size and footprint) and the verifier report of `mstarfw.build.verify` (image hash, no failed check).
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

from .firmware import sha256

PREFLIGHT_SCHEMA = "mstarfw.preflight-usb/1"
VERIFY_SCHEMA = "mstarfw.verify-report/1"
FAMILY = "dell-up2718q"
GATES = ("G0", "G1", "G2", "G3", "G4", "G5", "G6")
REQUIRED = ("schema", "family", "inputs", "verdict", "plan_id", "sectors", "write_order", "gates", "offline_ok")

PARTITION_ONLY, TRAILER_COMMIT, BOOT_CRITICAL = "partition-only", "partition+trailer-commit", "boot-critical"
NO_CHANGE = "no-change"


class ReportError(Exception):
    """A report file cannot be read or is not JSON."""


def _load(path: Path) -> tuple[dict, str]:
    try:
        raw = path.read_bytes()
        doc = json.loads(raw)
    except (OSError, ValueError) as e:
        raise ReportError(f"{path}: {e}") from e
    if not isinstance(doc, dict):
        raise ReportError(f"{path}: not a JSON object")
    return doc, sha256(raw)


def _unwrap(doc: dict, key: str) -> dict:
    """The mstarfw commands wrap their data in an envelope (`data`); accept either form."""
    if key not in doc and isinstance(doc.get("data"), dict):
        return doc["data"]
    return doc


def own_verdict(classes: dict[int, str], boot_checked: set[int]) -> str:
    """The level of a plan, from fwtool's own classes (same order of precedence as the report)."""
    if not classes:
        return NO_CHANGE
    if any(k == "refuse" for k in classes.values()):
        return "programmer-only"
    if boot_checked:
        return BOOT_CRITICAL
    if any(k in ("locked-span", "commit-last") for k in classes.values()):
        return TRAILER_COMMIT
    return PARTITION_ONLY


@dataclass
class Review:
    """The reviewed reports for one write. `preflight` is required; the others are optional evidence."""
    preflight: dict
    preflight_sha256: str
    build: dict | None = None
    build_sha256: str | None = None
    verify: dict | None = None
    verify_sha256: str | None = None
    sources: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, preflight: Path, build: Path | None = None, verify: Path | None = None) -> "Review":
        pre, pre_hash = _load(preflight)
        review = cls(preflight=_unwrap(pre, "plan_id"), preflight_sha256=pre_hash,
                     sources={"preflight": str(preflight)})
        if build is not None:
            doc, review.build_sha256 = _load(build)
            review.build = _unwrap(doc, "output_sha256")
            review.sources["build"] = str(build)
        if verify is not None:
            review.verify, review.verify_sha256 = _load(verify)
            review.sources["verify"] = str(verify)
        return review

    # -- before anything is opened ----------------------------------------------------------

    def check_images(self, base: bytes, target: bytes) -> list[str]:
        """Reasons to refuse that need only the two images. Empty: go on."""
        base_hash, target_hash = sha256(base), sha256(target)
        doc, bad = self.preflight, []
        if missing := [k for k in REQUIRED if k not in doc]:
            return [f"preflight report: missing key {k!r}" for k in missing]
        if doc["schema"] != PREFLIGHT_SCHEMA:
            bad.append(f"preflight report: schema {doc['schema']!r}, expected {PREFLIGHT_SCHEMA!r}")
        fam = doc["family"] if isinstance(doc["family"], dict) else {}
        if fam.get("declared") != FAMILY or fam.get("known") is not True:
            bad.append(f"preflight report: family {fam.get('declared')!r}, fwtool writes only {FAMILY!r}")
        inputs = doc["inputs"] if isinstance(doc["inputs"], dict) else {}
        for name, mine in (("base", base_hash), ("target", target_hash)):
            if (inputs.get(name) or {}).get("sha256") != mine:
                bad.append(f"preflight report was made for a different {name} image "
                           f"(report {str((inputs.get(name) or {}).get('sha256'))[:16]}, "
                           f"given {mine[:16]})")
        gates = doc["gates"] if isinstance(doc["gates"], list) else []
        if [g.get("id") for g in gates] != list(GATES):
            bad.append("preflight report: the gate list is not G0-G6")
        for g in gates:
            if g.get("status") in ("fail", "not-evaluated"):
                bad.append(f"preflight report: gate {g.get('id')} is {g.get('status')}")
        if doc["offline_ok"] is not True:
            bad.append("preflight report: offline_ok is not true")
        if doc["verdict"] == NO_CHANGE:
            # The rehearsal (E1) and the identity rewrite (E5): accepted only when nothing can change.
            if not (base == target and doc["sectors"] == [] and doc["write_order"] == []):
                bad.append("preflight report: verdict 'no-change' is accepted only for byte-identical images with "
                           "an empty write plan")
        elif doc["verdict"] not in (PARTITION_ONLY, TRAILER_COMMIT, BOOT_CRITICAL):
            bad.append(f"preflight report: verdict {doc['verdict']!r} cannot be written over USB")
        if not isinstance(doc["plan_id"], str) or not doc["plan_id"]:
            bad.append("preflight report: no plan id")
        if self.build is not None:
            bad += self._check_build(base, target)
        if self.verify is not None:
            bad += self._check_verify(base_hash, target_hash)
        return bad

    def _check_build(self, base: bytes, target: bytes) -> list[str]:
        from .builder import changed_sectors

        b, bad = self.build or {}, []
        if b.get("output_sha256") != sha256(target):
            bad.append("build report: output_sha256 differs from the target image")
        if b.get("size") not in (None, len(target)):
            bad.append("build report: size differs from the target image")
        fp = b.get("footprint") or {}
        if "offsets" in fp:
            try:
                theirs = sorted(int(o, 16) if isinstance(o, str) else int(o) for o in fp["offsets"])
            except ValueError:
                theirs = None
            mine = sorted(changed_sectors(base, target))
            if theirs != mine:
                bad.append(f"build report: footprint is {len(fp['offsets'])} sector(s), the images differ "
                           f"in {len(mine)} (or in other places)")
        return bad

    def _check_verify(self, base_hash: str, target_hash: str) -> list[str]:
        v, bad = self.verify or {}, []
        if v.get("schema") != VERIFY_SCHEMA:
            bad.append(f"verifier report: schema {v.get('schema')!r}, expected {VERIFY_SCHEMA!r}")
        if (v.get("image") or {}).get("sha256") != target_hash:
            bad.append("verifier report: made for a different image than the target")
        stock = (v.get("inputs") or {}).get("stock_sha256")
        if stock not in (None, base_hash):
            bad.append("verifier report: its stock image is not the base given")
        if v.get("verdict") == "fail" or (v.get("summary") or {}).get("fail"):
            bad.append("verifier report: a verifier failed")
        return bad

    # -- against fwtool's own plan -----------------------------------------------------------

    def check_plan(self, plan: list[int], classes: dict[int, str], boot_checked: set[int],
                   ordered: bool = True, repair: bool = False) -> list[str]:
        """Compare the report with the plan fwtool computed from the chip and the target (before the
        first erase). `plan` is in write order, `classes` the planner's class per sector. `ordered`:
        False when slot-header commit sectors were added, which the report does not know. `repair`: the
        caller proved that base and target are the unit's own E0 read (flasher.apply); a 'no-change'
        report of that image against itself cannot list what has since gone wrong on the chip."""
        doc, bad = self.preflight, []
        theirs: dict[int, str] = {}
        theirs_boot: set[int] = set()
        if repair and doc["verdict"] == NO_CHANGE and doc["sectors"] == [] and doc["write_order"] == []:
            return []
        if doc["verdict"] == NO_CHANGE and plan:
            bad.append("the report says 'no-change' but fwtool's own plan writes sectors")
        for row in doc["sectors"]:
            try:
                at = int(row["address"])
            except (KeyError, TypeError, ValueError):
                return bad + ["preflight report: a sector row has no address"]
            theirs[at] = row.get("class")
            if row.get("boot_checked"):
                theirs_boot.add(at)
        if set(theirs) != set(plan):
            only_r, only_f = sorted(set(theirs) - set(plan)), sorted(set(plan) - set(theirs))
            bad.append(f"the report lists {len(theirs)} sector(s), fwtool's own plan has {len(plan)} "
                       f"(only in the report: {[hex(s) for s in only_r[:4]]}, "
                       f"only in fwtool's plan: {[hex(s) for s in only_f[:4]]}); the chip may differ "
                       "from the report's base")
        for s in sorted(set(theirs) & set(classes)):
            if theirs[s] != classes[s]:
                bad.append(f"sector {s:#x}: the report says class {theirs[s]!r}, fwtool says {classes[s]!r}")
        if theirs_boot != boot_checked and set(theirs) == set(plan):
            bad.append("the boot-checked sectors of the report and of fwtool differ")
        if ordered and list(doc["write_order"]) != plan:
            bad.append("the write order of the report differs from fwtool's")
        mine = own_verdict(classes, boot_checked)
        if doc["verdict"] != mine:
            bad.append(f"the report's verdict is {doc['verdict']!r}, fwtool's own is {mine!r}")
        return bad

    def table(self, plan: list[int], classes: dict[int, str]) -> list[str]:
        return [f"{s:#08x} {classes.get(s, '?')}" for s in plan]

    def journal_fields(self) -> dict:
        out = {"preflight_sha256": self.preflight_sha256, "plan_id": self.preflight.get("plan_id")}
        if self.build_sha256:
            out["build_report_sha256"] = self.build_sha256
        if self.verify_sha256:
            out["verify_report_sha256"] = self.verify_sha256
        return out

