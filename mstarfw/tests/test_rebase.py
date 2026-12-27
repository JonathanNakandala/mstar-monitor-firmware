"""`mstarfw rebase` (build/rebase.py, commands/rebase.py), the window-hash anchor kind, and the mandatory manifest `base`.

Synthetic images only (`mstarfw.synthetic`); no vendor image is read. Golden: tests/golden/rebase/ (UPDATE_GOLDEN=rebase)."""

import copy
import hashlib
import json
import os
import random
from pathlib import Path

import jsonschema
import pytest
import typer
from typer.testing import CliRunner

from mstarfw import protected, synthetic
from mstarfw.build import assemble as asm
from mstarfw.build import fields
from mstarfw.build import manifest as man
from mstarfw.build import rebase as rb
from mstarfw.commands import rebase as rebase_cmd
from mstarfw.core.errors import FormatError, RefusedError
from mstarfw.image import anchor, patchfile
from mstarfw.report import render

GOLDEN = Path(__file__).parent / "golden" / "rebase"
SRC = Path(__file__).resolve().parents[1] / "src" / "mstarfw"
SCHEMA = json.loads((SRC / "schemas" / "rebase.report.schema.json").read_text())
CANARY = bytes.fromhex("c3a1f00d5e77b9042d6e8a13") * 3
TEXT = b"Brightness/Contrast\x00"  # the edited string (20 bytes)
NEW = b"Brightnes5/Contrast\x00"
AT = 1000

runner = CliRunner()
app = typer.Typer()
app.callback()(lambda: None)
rebase_cmd.register(app)


def _filler(seed: int, n: int = 3000) -> bytearray:
    rnd = random.Random(seed)
    return bytearray(rnd.randrange(256) for _ in range(n))


def content_0820(*, shift: int = 0, ctx_seed: int | None = None, with_text: bool = True) -> bytes:
    """A 0820 stand-in: filler with TEXT at AT (+shift). `ctx_seed` changes the bytes around the text; `shift` inserts bytes before it."""
    body = _filler(7 if ctx_seed is None else ctx_seed)
    if with_text:
        body[AT:AT + len(TEXT)] = TEXT
    if shift:
        body[500:500] = bytes(range(1, shift + 1))  # inserted well before the text, so its own context is intact
    return bytes(body)


def build(c0820: bytes, *, soc: bytes = b"MST9U4", canary: bytes = CANARY, app_size: int = 6000) -> bytes:
    parts = {0x110: synthetic.make_font(0), 0x111: synthetic.make_font(6), 0x810: synthetic.make_bitmaps(), 0x820: c0820}
    raw = synthetic.build_image(parts, secret=soc + b" synthetic boot", app_size=app_size, signature=True, raw_partitions={0x817: b"\x00" * 16 + canary + b"\x00" * 16})
    return fields.apply(raw)


def patch_for(base: bytes, *, anchor_text: str | None = None, family_id: str = "fam-a", extra: str = "") -> patchfile.PatchFile:
    sha = hashlib.sha256(base).hexdigest()
    anc = f'anchor = "{anchor_text}"\n' if anchor_text else ""
    text = ('name = "demo"\nreason = "t"\nevidence = "[C]"\n[applies-to]\nfamily = "MST9U4"\n'
            + (f'family-id = "{family_id}"\n' if family_id else "") + f'image-sha256 = ["{sha}"]\n'
            + f'[[edit]]\ntarget = "0820"\noffset = {AT}\nold = "{TEXT.hex()}"\nnew = "{NEW.hex()}"\nevidence = "[C]"\n{anc}{extra}')
    return patchfile.parse(text)


def window(content: bytes, **kw) -> str:
    e = patchfile.Edit("0820", AT, TEXT, NEW)
    return anchor.make_window_anchor(content, e, **kw)


META = rb.BaseMeta(version="2", library_id="lib-2", family_id="fam-a")


def run(pf, new, **kw):
    kw.setdefault("catalogue", {})
    kw.setdefault("new_meta", META)
    return rb.rebase_patch(pf, new, recipe_sha256="a" * 64, **kw)


def check_schema(r: rb.Rebase) -> None:
    jsonschema.Draft202012Validator(SCHEMA).validate(r.report)


@pytest.fixture(scope="module")
def base():
    return build(content_0820())


# ---------------------------------------------------------------- window anchors


def test_window_anchor_round_trips_and_is_independent_of_the_edit_bytes():
    c = content_0820()
    a = window(c)
    assert a.startswith("win:16:16:") and anchor.parse_window(a)[:2] == (16, 16)
    swapped = bytearray(c)
    swapped[AT:AT + len(TEXT)] = NEW
    assert anchor.window_hash(bytes(swapped), AT, len(TEXT), 16, 16) == anchor.parse_window(a)[2]


@pytest.mark.parametrize("bad", ["win:", "win:1:1", "win:0:0:" + "a" * 16, "win:16:16:xyz", "win:16:16:" + "A" * 16, "win:-1:4:" + "a" * 16])
def test_malformed_window_anchor_is_refused(bad):
    with pytest.raises(ValueError):
        anchor.parse_window(bad)


def test_patch_file_accepts_a_window_anchor_and_rejects_a_bad_one(base):
    a = window(content_0820())
    pf = patch_for(base, anchor_text=a)
    assert pf.edits[0].anchor == a and patchfile.parse(patchfile.to_toml(pf)).edits[0].anchor == a
    with pytest.raises(FormatError):
        patch_for(base, anchor_text="win:16:16:nothex")
    assert patchfile.parse(patchfile.to_toml(patch_for(base))).family_id == "fam-a"


def test_anchor_rebase_relocates_by_window_and_not_without_context():
    c0 = content_0820()
    e = patchfile.Edit("0820", AT, TEXT, NEW, anchor=window(c0))
    moved = content_0820(shift=37)
    assert anchor._relocate_window(moved, e, radius=None).found_offset == AT + 37
    r = anchor._relocate_window(moved, e, radius=None)
    assert r.rebased and r.score == 1.0
    other = anchor._relocate_window(content_0820(shift=37, ctx_seed=99), e, radius=None)
    assert not other.rebased and other.found_offset is not None  # the old bytes are there, the context is not
    assert not anchor._relocate_window(content_0820(with_text=False), e, radius=None).rebased


# ---------------------------------------------------------------- classes


def test_same_base_is_unchanged_location_for_every_row(base):
    for pf in (patch_for(base), patch_for(base, anchor_text=window(content_0820()))):
        r = run(pf, base)
        check_schema(r)
        assert [p["class"] for p in r.report["patches"]] == ["unchanged-location"] and r.report["counts"]["unchanged-location"] == 1
        assert r.report["outcome"] == "patch-written" and r.exit_code == 0 and r.recipe_text
        assert all(g["status"] == "pass" for g in r.report["gates"]) and [g["id"] for g in r.report["gates"]] == ["family", "image-kind", "layout", "protected"]


def test_moved_edit_gets_the_new_offset_a_fresh_anchor_and_both_base_hashes(base):
    new = build(content_0820(shift=37))
    r = run(patch_for(base, anchor_text=window(content_0820())), new)
    check_schema(r)
    row = r.report["patches"][0]
    assert row["class"] == "moved" and row["delta"] == 37 and row["new_offset"] == hex(AT + 37) and row["old_bytes_at_new_site"] == "equal"
    assert row["anchor"]["window_sha256_16_old"] == row["anchor"]["window_sha256_16_new"]
    new_pf = patchfile.parse(r.recipe_text)
    assert new_pf.edits[0].offset == AT + 37 and anchor.is_window(new_pf.edits[0].anchor)
    assert set(new_pf.image_sha256) == {hashlib.sha256(base).hexdigest(), hashlib.sha256(new).hexdigest()}
    again = run(new_pf, new)  # the rebased recipe is itself unchanged-location on the new base
    assert again.report["patches"][0]["class"] == "unchanged-location"


def test_moved_without_an_anchor_is_missing_not_guessed(base):
    r = run(patch_for(base), build(content_0820(shift=37)))
    assert r.report["patches"][0]["class"] == "missing" and r.report["outcome"] == "stopped-missing" and r.recipe_text is None and r.exit_code == 1


def test_changed_context_stops_with_the_report_only(base):
    a = window(content_0820())
    r = run(patch_for(base, anchor_text=a), build(content_0820(ctx_seed=99)))
    check_schema(r)
    assert r.report["patches"][0]["class"] == "changed-context" and r.report["outcome"] == "stopped-changed-context" and r.recipe_text is None
    assert r.report["patches"][0]["anchor"]["window_sha256_16_old"] != r.report["patches"][0]["anchor"]["window_sha256_16_new"]


def test_old_context_comes_from_the_old_base_when_the_recipe_has_no_anchor(base):
    r = run(patch_for(base), build(content_0820(ctx_seed=99)), old_data=base)
    assert r.report["patches"][0]["class"] == "changed-context"


def test_missing_when_no_site_holds_the_old_bytes(base):
    r = run(patch_for(base), build(content_0820(with_text=False)))
    assert r.report["patches"][0]["class"] == "missing" and r.report["patches"][0]["new_offset"] is None and r.report["outcome"] == "stopped-missing"


# ---------------------------------------------------------------- gates


def test_family_id_mismatch_is_refused_with_exit_3(base):
    r = run(patch_for(base), base, new_meta=rb.BaseMeta(family_id="fam-b"))
    check_schema(r)
    assert r.report["outcome"] == "refused-gate" and r.exit_code == rb.REFUSED_EXIT and r.recipe_text is None
    assert next(g for g in r.report["gates"] if g["id"] == "family")["status"] == "fail" and r.report["patches"] == []


def test_a_recipe_with_a_family_id_needs_the_new_bases_family_id(base):
    assert run(patch_for(base), base, new_meta=rb.BaseMeta()).exit_code == rb.REFUSED_EXIT


def test_soc_string_mismatch_is_a_family_refusal(base):
    other = build(content_0820(), soc=b"MST9X9")
    r = run(patch_for(base), other)
    assert r.exit_code == rb.REFUSED_EXIT and "SoC" in r.report["gates"][0]["detail"]


def test_a_recipe_without_family_id_still_checks_soc_and_says_so(base):
    r = run(patch_for(base, family_id=""), base, new_meta=rb.BaseMeta())
    assert r.exit_code == 0 and "no family_id" in r.report["gates"][0]["detail"]


def test_signature_family_change_against_the_old_base_is_refused(base, monkeypatch):
    other = build(content_0820(), soc=b"MST9U4 other")
    shapes = {id(base): None, id(other): type("S", (), {"family": "some-signature-family"})()}  # the detector itself is tested elsewhere
    monkeypatch.setattr(rb.image_preflight, "signature_shape", lambda data: shapes[id(data)])
    r = run(patch_for(base), other, old_data=base)
    assert r.exit_code == rb.REFUSED_EXIT and "signature family" in r.report["gates"][0]["detail"]
    assert r.report["new_base"]["signature_family"] == "some-signature-family"


def test_a_manifest_needs_a_full_dump_base(base):
    doc = man.from_image(base, "m", family="dell-up2718q", family_id="fam-a", version="1", library_id="lib-1")
    r = rb.rebase_manifest(doc, base[:-4096], recipe_sha256="b" * 64, new_meta=META, catalogue={})
    check_schema(r)
    assert r.exit_code == rb.REFUSED_EXIT and next(g for g in r.report["gates"] if g["id"] == "image-kind")["status"] == "fail"
    assert r.report["new_base"]["image_kind"] == "update-image"
    explicit = rb.rebase_manifest(doc, base, recipe_sha256="b" * 64, new_meta=rb.BaseMeta(version="2", library_id="l", family_id="fam-a", image_kind="update-image"), catalogue={})
    assert explicit.exit_code == rb.REFUSED_EXIT


def _fake_ranges(monkeypatch, *ranges):
    monkeypatch.setattr(protected, "ranges_for_image", lambda sha: ("fam-t", list(ranges), "image"))


def _app_range(domain, rid="r1", row="DELL-015"):
    return protected.Range("fam-t", "img", domain, "image", "app-offset", rid, 90, 120, "test range", catalogue_row=row if domain == "dangerous" else None)


def _app_patch(base):
    from mstarfw.image.model import FirmwareImage

    old = FirmwareImage.parse(base).app.content[100:104]
    sha = hashlib.sha256(base).hexdigest()
    return patchfile.parse(f'name="p"\nreason="t"\nevidence="[C]"\n[applies-to]\nfamily="MST9U4"\nfamily-id="fam-a"\nimage-sha256=["{sha}"]\n'
                           f'[[edit]]\ntarget="app"\noffset=100\nold="{old.hex()}"\nnew="{bytes(x ^ 255 for x in old).hex()}"\n')


def test_hdcp_range_fails_the_protected_gate_and_has_no_override(base, monkeypatch):
    _fake_ranges(monkeypatch, _app_range("hdcp", "k1"))
    pf = _app_patch(base)
    for approvals in ((), (("DELL-015", "OX8-test"),)):
        r = run(patchfile_with(pf, approvals), base)
        check_schema(r)
        assert r.report["outcome"] == "refused-gate" and r.recipe_text is None
        assert next(g for g in r.report["gates"] if g["id"] == "protected")["status"] == "fail"
        assert r.report["patches"][0]["protected"] == "hdcp" and r.report["patches"][0]["anchor"]["window_sha256_16_new"] is None


def patchfile_with(pf, approvals):
    from dataclasses import replace

    return replace(pf, approvals=tuple(approvals))


def test_dangerous_range_needs_a_valid_approval(base, monkeypatch):
    _fake_ranges(monkeypatch, _app_range("dangerous"))
    pf = _app_patch(base)
    r = run(pf, base)
    assert r.report["outcome"] == "refused-gate" and r.report["patches"][0]["protected"] == "dangerous:DELL-015"
    cat = {"DELL-015": {"firmware": "fam-t", "safe_to_patch": "YES", "evidence": "[C]", "reason": "approved OX8-test, see KE-001"}}
    ok = run(patchfile_with(pf, [("DELL-015", "OX8-test")]), base, catalogue=cat)
    assert ok.report["outcome"] == "patch-written" and next(g for g in ok.report["gates"] if g["id"] == "protected")["status"] == "pass"
    assert "DELL-015" in next(g for g in ok.report["gates"] if g["id"] == "protected")["detail"] and "[[approval]]" in ok.recipe_text
    wrong = run(patchfile_with(pf, [("DELL-015", "OX8-test")]), base, catalogue={**cat, "DELL-015": {**cat["DELL-015"], "safe_to_patch": "NO"}})
    assert wrong.report["outcome"] == "refused-gate"


def test_a_partition_with_a_key_id_fails_the_gate_and_its_bytes_never_reach_the_report(base):
    sha = hashlib.sha256(base).hexdigest()
    e = patchfile.Edit("0817", 16, CANARY[:4], bytes(4))
    pf = patchfile.PatchFile("keyedit", "t", "[C]", "MST9U4", (e,), image_sha256=(sha,), family_id="fam-a")
    r = run(pf, base)
    check_schema(r)
    assert r.report["outcome"] == "refused-gate" and r.report["patches"][0]["protected"] == "hdcp"
    text = rb.render_json(r.report) + render(rebase_cmd.to_report(r.report), "text")
    assert CANARY.hex()[:8] not in text and hashlib.sha256(CANARY).hexdigest()[:16] not in text


def test_the_manifest_protected_gate_refuses_an_authored_key_partition(base):
    doc = man.from_image(base, "m", family="dell-up2718q", family_id="fam-a", version="1", library_id="lib-1")
    sealed_817 = next(s for s in doc["sealed"] if s["id"] == "partition-0817")
    doc["sealed"].remove(sealed_817)
    doc["payload"].append({"id": "partition-0817", "kind": "partition", "start": sealed_817["start"], "length": sealed_817["length"], "source": "key.bin", "slot": "keep"})
    r = rb.rebase_manifest(doc, base, recipe_sha256="c" * 64, new_meta=META, catalogue={})
    assert r.report["outcome"] == "refused-gate" and "HDCP partition id" in next(g for g in r.report["gates"] if g["id"] == "protected")["detail"]


# ---------------------------------------------------------------- manifests


@pytest.fixture(scope="module")
def mdoc(base):
    return man.from_image(base, "m", family="dell-up2718q", family_id="fam-a", version="1", library_id="lib-1")


def test_manifest_rebase_to_the_same_base_is_unchanged_everywhere(base, mdoc):
    r = rb.rebase_manifest(mdoc, base, recipe_sha256="d" * 64, new_meta=META, catalogue={})
    check_schema(r)
    assert set(p["class"] for p in r.report["patches"]) == {"unchanged-location"} and r.report["outcome"] == "manifest-written"
    new = json.loads(r.recipe_text)
    assert man.validate(new) == [] and new["base"] == {"family_id": "fam-a", "version": "2", "sha256_image": hashlib.sha256(base).hexdigest(), "library_id": "lib-2"}
    assert any("never read" in u for u in r.report["unknowns"])
    sealed_ids = {s["id"] for s in mdoc["sealed"]}
    assert all(p["old_bytes_at_new_site"] == "n/a" for p in r.report["patches"] if p["id"] in sealed_ids)


def test_manifest_with_a_resized_application_is_another_image_kind(base, mdoc):
    bigger = fields.apply(synthetic.build_image(secret=b"MST9U4 synthetic boot", app_size=9000, signature=True, raw_partitions={0x817: b"\x00" * 16 + CANARY + b"\x00" * 16}))
    assert len(bigger) != len(base)
    r = rb.rebase_manifest(mdoc, bigger, recipe_sha256="d" * 64, new_meta=META, catalogue={})
    assert r.exit_code == rb.REFUSED_EXIT and r.report["outcome"] == "refused-gate"


def test_manifest_with_a_moved_partition_table_stops_or_moves_never_passes_silently(base, mdoc):
    doc = copy.deepcopy(mdoc)
    p = next(p for p in doc["payload"] if p["id"] == "partition-0810")
    p["start"] = hex(man.num(p["start"]) + 0x1000)
    r = rb.rebase_manifest(doc, base, recipe_sha256="d" * 64, new_meta=META, catalogue={})
    row = next(x for x in r.report["patches"] if x["id"] == "partition-0810")
    assert row["class"] == "moved" and row["delta"] == -0x1000  # a base-sourced payload follows the new base's table
    assert json.loads(r.recipe_text)["payload"][[x["id"] for x in doc["payload"]].index("partition-0810")]["start"] == hex(man.num(p["start"]) - 0x1000)


# ---------------------------------------------------------------- report: stability, canary, schema


def test_report_is_byte_stable_and_carries_no_key_bytes(base):
    pf = patch_for(base, anchor_text=window(content_0820()))
    new = build(content_0820(shift=37))
    a, b = run(pf, new), run(pf, new)
    assert rb.render_json(a.report) == rb.render_json(b.report) and a.report["rebase_id"] == b.report["rebase_id"] and a.recipe_text == b.recipe_text
    body = {k: v for k, v in a.report.items() if k != "rebase_id"}
    assert a.report["rebase_id"] == hashlib.sha256(rb.canonical(body)).hexdigest()
    blob = rb.render_json(a.report) + render(rebase_cmd.to_report(a.report), "text") + render(rebase_cmd.to_report(a.report), "json")
    for needle in (CANARY.hex(), CANARY.hex()[:12], hashlib.sha256(CANARY).hexdigest()[:16], hashlib.sha256(CANARY).hexdigest()):
        assert needle not in blob
    assert "/" not in json.dumps(a.report["new_recipe"]) and "tmp" not in blob


def test_golden_report(base):
    pf = patch_for(base, anchor_text=window(content_0820()))
    r = run(pf, build(content_0820(shift=37)), recipe_file="rebased.toml")
    got = rb.render_json(r.report)
    path = GOLDEN / "rebase.moved.json"
    if os.environ.get("UPDATE_GOLDEN") == "rebase":
        GOLDEN.mkdir(parents=True, exist_ok=True)
        path.write_text(got, encoding="utf-8")
        (GOLDEN / "rebase.moved.toml").write_text(r.recipe_text, encoding="utf-8")
    assert path.exists(), "missing golden; run with UPDATE_GOLDEN=rebase"
    assert got == path.read_text(encoding="utf-8")
    assert r.recipe_text == (GOLDEN / "rebase.moved.toml").read_text(encoding="utf-8")


def test_schema_rejects_a_tampered_report(base):
    r = run(patch_for(base), base)
    for mutate in (lambda d: d.update(extra=1), lambda d: d["counts"].update(bogus=1), lambda d: d["patches"][0].update({"class": "weird"}),
                   lambda d: d["gates"][0].update(id="dell"), lambda d: d.update(schema="mstarfw.rebase-report/2"), lambda d: d["patches"][0]["anchor"].update(window_sha256_16_new="xyz")):
        bad = copy.deepcopy(r.report)
        mutate(bad)
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.Draft202012Validator(SCHEMA).validate(bad)


def test_schema_is_itself_valid():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


# ---------------------------------------------------------------- generic code


@pytest.mark.parametrize("rel", ["build/rebase.py", "commands/rebase.py"])
def test_rebase_modules_name_no_family_or_updater(rel):
    text = (SRC / rel).read_text(encoding="utf-8").lower()
    for word in ("dell", "updater", "up2718q", "samsung", "odyssey", "ktc", "cooler", "dough", "hp-u28"):
        assert word not in text, f"{rel} mentions {word!r}"


# ---------------------------------------------------------------- command


def _files(tmp_path, base, new):
    (tmp_path / "base.bin").write_bytes(base)
    (tmp_path / "new.bin").write_bytes(new)
    (tmp_path / "r.toml").write_text(patchfile.to_toml(patch_for(base, anchor_text=window(content_0820()))))
    return tmp_path


def test_command_writes_report_and_new_recipe_and_never_overwrites(tmp_path, base):
    d = _files(tmp_path, base, build(content_0820(shift=37)))
    args = ["rebase", str(d / "r.toml"), "--new-base", str(d / "new.bin"), "--new-family-id", "fam-a", "--new-version", "2", "--new-library-id", "lib-2",
            "--new-recipe", str(d / "out.toml"), "--report-file", str(d / "rep.json")]
    res = runner.invoke(app, args)
    assert res.exit_code == 0, res.output
    doc = json.loads((d / "rep.json").read_text())
    jsonschema.Draft202012Validator(SCHEMA).validate(doc)
    assert doc["new_recipe"]["file"] == "out.toml" and doc["new_recipe"]["sha256"] == hashlib.sha256((d / "out.toml").read_bytes()).hexdigest()
    assert patchfile.load(d / "out.toml").edits[0].offset == AT + 37
    again = runner.invoke(app, args)
    assert again.exit_code == 3 and "never overwritten" in again.output


def test_command_exit_codes_for_stop_and_refusal(tmp_path, base):
    d = _files(tmp_path, base, build(content_0820(ctx_seed=99)))
    stop = runner.invoke(app, ["rebase", str(d / "r.toml"), "--new-base", str(d / "new.bin"), "--new-family-id", "fam-a", "--new-recipe", str(d / "o.toml")])
    assert stop.exit_code == 1 and not (d / "o.toml").exists() and "changed-context" in stop.output
    refused = runner.invoke(app, ["rebase", str(d / "r.toml"), "--new-base", str(d / "new.bin"), "--new-family-id", "other"])
    assert refused.exit_code == 3 and "family" in refused.output
    bad = runner.invoke(app, ["rebase", str(d / "r.toml"), "--new-base", str(d / "new.bin"), "--new-image-kind", "nonsense"])
    assert bad.exit_code == 3


def test_command_json_is_the_report_document(tmp_path, base):
    d = _files(tmp_path, base, base)
    res = runner.invoke(app, ["rebase", str(d / "r.toml"), "--new-base", str(d / "new.bin"), "--new-family-id", "fam-a", "--json"])
    assert res.exit_code == 0
    j = json.loads(res.output)
    assert j["command"] == "rebase" and j["data"]["schema"] == "mstarfw.rebase-report/1"


def test_command_rebases_a_manifest(tmp_path, base, mdoc):
    (tmp_path / "m.json").write_text(json.dumps(mdoc))
    (tmp_path / "b.bin").write_bytes(base)
    res = runner.invoke(app, ["rebase", str(tmp_path / "m.json"), "--new-base", str(tmp_path / "b.bin"), "--new-family-id", "fam-a", "--new-version", "2",
                              "--new-library-id", "lib-2", "--new-recipe", str(tmp_path / "m2.json")])
    assert res.exit_code == 0, res.output
    assert man.load(tmp_path / "m2.json")["base"]["version"] == "2"


# ---------------------------------------------------------------- the mandatory base (assemble, manifest)


class _NoStore:
    def ref(self, sha16):  # pragma: no cover - never reached by these tests
        raise AssertionError


def test_a_manifest_without_base_is_invalid(mdoc):
    d = copy.deepcopy(mdoc)
    del d["base"]
    assert any(p.startswith("base: required") for p in man.validate(d))
    with pytest.raises(FormatError):
        asm.assemble(d, _NoStore(), base=None, no_base=True)


def test_base_needs_all_four_fields_and_a_real_hash(mdoc):
    for k in man.BASE_FIELDS:
        d = copy.deepcopy(mdoc)
        del d["base"][k]
        assert man.validate(d), k
    d = copy.deepcopy(mdoc)
    d["base"]["sha256_image"] = "abc"
    assert man.validate(d)
    jsonschema.Draft202012Validator(man.schema()).validate(mdoc)
    for broken in ({}, {"version": "1"}):
        d = copy.deepcopy(mdoc)
        d["base"] = broken
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.Draft202012Validator(man.schema()).validate(d)


def test_assemble_refuses_without_base_unless_no_base_is_explicit(base, mdoc):
    with pytest.raises(RefusedError, match="--no-base"):
        asm.assemble(mdoc, _NoStore(), base=None)


def test_assemble_checks_the_base_hash_unconditionally(base, mdoc):
    d = copy.deepcopy(mdoc)
    d["base"]["sha256_image"] = "0" * 64
    d["base"].pop("sha256", None)
    out = asm.assemble(d, _NoStore(), base=base)
    assert out.problems == ["base: the base image's sha256 differs from the manifest's"]


def test_a_legacy_base_is_read_with_a_warning(base, mdoc):
    d = copy.deepcopy(mdoc)
    d["base"] = {"sha256": hashlib.sha256(base).hexdigest()}
    assert man.validate(d) == [] and man.base_warnings(d) and man.base_sha256(d) == hashlib.sha256(base).hexdigest()
    d["base"] = {"sha256": "1" * 64}
    assert asm.assemble(d, _NoStore(), base=base).problems
