"""Apply a language pack to a firmware image in one rebuild (library side of `mstarfw strings import`).

Every language of every string partition is edited in memory (`StringSet.apply`), then each partition whose serialised
bytes changed goes through `image.edit.replace_partition` (stock gzip 1.3.3 compressor, partition kept in its slot,
sizes and CRCs fixed by the writer). Partitions without a change are not touched, so an import with no edits returns the
original image and `to_bytes()` is byte-identical. Signatures are never recomputed; opaque partitions are never read.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from mstarfw.core.errors import MstarfwError, RefusedError
from mstarfw.core.io import sha256
from mstarfw.formats import langpack as lp
from mstarfw.formats import stringformats as sf
from mstarfw.formats.stringset import StringSet
from mstarfw.image import edit, langcost
from mstarfw.image.model import FirmwareImage, Part


@dataclass
class ImportPlan:
    ss: StringSet
    validation: lp.Validation
    apply_report: dict | None = None
    image: FirmwareImage | None = None
    changes: list[dict] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)  # reasons nothing may be written
    coverage_before: list[dict] = field(default_factory=list)
    coverage_after: list[dict] = field(default_factory=list)
    missing_languages: list[str] = field(default_factory=list)
    cost: dict | None = None  # langcost.analyse: per-edit marginal bytes and the slot budget
    suggestions: dict[str, dict] = field(default_factory=dict)  # per over-budget partition: shortening candidates
    growth: dict[str, dict] = field(default_factory=dict)  # per over-budget partition: can the slot grow
    encoders: dict[str, list] = field(default_factory=dict)  # per over-budget partition: equivalent encodings
    dropped: list[dict] = field(default_factory=list)  # edits `fit` left out
    encoder: str = "stock"


def _replace(img: FirmwareImage, label: str, data: bytes, ack: bool, encoder: str) -> edit.EditResult:
    if encoder == "stock":
        return edit.replace_partition(img, int(label, 16), data, acknowledge_possible_signature=ack)
    edit._signature_guard(img, ack)  # smallest: the best equivalent raw DEFLATE stream, same slot rules [U: firmware acceptance]
    p = edit._part(img, int(label, 16))
    new = Part(p.ident, p.flags, p.address, p.slot, None, langcost.smallest_stream(data), data)
    try:
        new.blob()
    except RefusedError:
        raise RefusedError(f"even the smallest stream needs {len(new.stream) + langcost.OVERHEAD} bytes, the slot is {p.slot}") from None
    ch = edit.Change("partition-replace", p.label(), 0, len(p.content or b""), len(data), sha256(p.content or b""), sha256(data),
                     f"stored {p.length} -> {new.length} bytes (smallest-stream encoder, not stock)")
    return edit.EditResult(edit._swap(img, new), (ch,))


def plan_import(img: FirmwareImage, cat: sf.Catalog, *, fonts: dict | None = None, max_chars: int | None = None,
                allow_missing_glyphs: bool = False, languages: list[str] | None = None,
                acknowledge_possible_signature: bool = False, cost: bool = False, fit: bool = False,
                priority: list | None = None, encoder: str = "stock") -> ImportPlan:
    """Validate, apply and rebuild without writing anything. `plan.blockers` empty means the image is safe to write."""
    ss = lp.string_set_of(img, languages)
    val = lp.validate(ss, cat, fonts, max_chars)
    plan = ImportPlan(ss, val, coverage_before=lp.coverage(ss, fonts), missing_languages=lp.missing_languages(ss, cat))
    for i in val.issues:
        if i.severity != "error":
            continue
        if i.kind == "glyph" and allow_missing_glyphs:
            continue
        plan.blockers.append(f"{i.kind} {i.column or ''} id {i.key}: {i.message}".replace("  ", " "))
    if plan.blockers:
        return plan  # reported BEFORE anything is applied or written
    plan.encoder = encoder
    cells = None
    if fit or cost:
        cells = langcost.cells_of(img, cat)
        if fit:
            cells, plan.dropped = langcost.fit(img, cells, priority)
            cat = langcost.subcat(cells)
    before = {p.label(): p.content for p in img.parts if p.kind == "mst-strings" and not p.opaque}
    plan.apply_report = ss.apply(cat)
    plan.coverage_after = lp.coverage(ss, fonts)
    out, changes = img, []
    datas = {label: d for label, d in ss.serialise().items() if d != before[label]}
    refused = None
    try:
        for label, data in datas.items():
            res = _replace(out, label, data, acknowledge_possible_signature, encoder)
            out, changes = res.image, changes + [c.as_dict() for c in res.changes]
    except MstarfwError as e:
        refused = e
        plan.blockers.append(f"rebuild refused: {e}")
    if cost or refused:  # a refusal always comes with its cost, suggestions and growth options
        _explain(plan, img, cat, cells, datas)
    if refused:
        return plan
    plan.image, plan.changes = out, changes
    return plan


def _explain(plan: ImportPlan, img: FirmwareImage, cat: sf.Catalog, cells: list[dict] | None, datas: dict[str, bytes]) -> None:
    cells = cells if cells is not None else langcost.cells_of(img, cat)
    plan.cost = langcost.analyse(img, cat, cells)
    for label, g in plan.cost["groups"].items():
        if not g["over"]:
            continue
        plan.suggestions[label] = langcost.suggest(img, cells, label)
        plan.encoders[label] = langcost.encoders(datas[label])
        plan.growth[label] = langcost.slot_growth(img, label, datas[label], g["together_stream"])
