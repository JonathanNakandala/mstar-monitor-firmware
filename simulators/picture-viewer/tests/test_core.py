import copy
import json
import math

import pytest
from mstarfw.picture import compare, loader, references as ref, schema
from mstarfw.picture.model import Curve1D, Matrix3, OverdriveGrid, Primaries, Opaque

import synth


def sets():
    return [loader.from_document(d) for d in synth.trio()]


def test_schema_accepts_synthetic_and_rejects_damage():
    assert schema.validate(synth.make_set("a", "A")) == []
    bad = synth.make_set("a", "A")
    del bad["tables"][0]["raw"]
    bad["tables"][1]["dtype"] = "u64"
    bad["firmware"]["application_sha256"] = "xyz"
    errs = schema.validate(bad)
    assert any("raw" in e for e in errs) and any("dtype" in e or "u64" in e for e in errs) and any("sha" in e.lower() or "pattern" in e for e in errs)
    assert schema.validate({"kind": "x"})  # missing everything


def test_schema_files_are_valid_json_with_ids():
    for name in ("picture_set.schema.json", "picture_table.schema.json"):
        s = schema.load_schema(name)
        assert s["$schema"].startswith("https://json-schema.org/") and s["$id"]


def test_typed_tables():
    ps = sets()[0]
    t = ps.tables
    assert isinstance(t["gamma_2.2"], Curve1D) and t["gamma_2.2"].role == "encode" and t["gamma_2.2"].family == "gamma_encode"
    assert t["degamma_2.2"].role == "decode"
    assert isinstance(t["gamut_panel"], Primaries) and isinstance(t["ycc_set_00"], Matrix3)
    assert isinstance(t["overdrive_grid"], OverdriveGrid)
    assert t["pq_eotf_lut0"].role == "pq_eotf" and t["pq_eotf_lut0"].inputs is not None
    assert not isinstance(t["gamut_panel"], Opaque)


def test_loader_rejects_bad_document_and_unknown_kind(tmp_path):
    d = synth.make_set("a", "A")
    d["kind"] = "something"
    with pytest.raises(loader.LoadError):
        loader.from_document(d)
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"kind": "other"}))
    with pytest.raises(loader.LoadError):
        loader.load_document(p)


def test_mstarfw_directory_roundtrip(tmp_path):
    d = tmp_path / "UP2718Q-extract"
    (d / "tables").mkdir(parents=True)
    docs = synth.base_tables()
    for t in docs:
        (d / "tables" / f"{t['id']}.json").write_text(json.dumps(t))
    (d / "manifest.json").write_text(json.dumps({"kind": "mstarfw.tables_manifest", "image_sha256": "cd" * 32, "application_size": 5, "not_found": {"x": "y"}}))
    ps = loader.load(d)
    assert ps.firmware.label == "Dell UP2718Q" and len(ps.tables) == len(docs) and ps.not_found == {"x": "y"}
    with pytest.raises(loader.LoadError):
        loader.load(tmp_path)  # a directory without manifest.json


def test_guess_label():
    from pathlib import Path
    assert loader.guess_label(Path("spectrum_one_es07d03_scaler_fw_108.zip"))[0] == "Dough ES07 v108"
    assert loader.guess_label(Path("Coolermaster GP27U.bin"))[0] == "Cooler Master GP27U"
    assert loader.guess_label(Path("mystery.bin")) == ("mystery", "")


def test_references():
    assert ref.pq_oetf(1.0) == pytest.approx(1.0) and ref.pq_eotf(0.0) == 0.0
    assert ref.pq_eotf(ref.pq_oetf(0.01)) == pytest.approx(0.01)
    assert ref.srgb_eotf(ref.srgb_oetf(0.2)) == pytest.approx(0.2)
    assert ref.hlg_oetf(1.0) == pytest.approx(1.0, abs=1e-6)
    m = ref.rgb_to_xyz_matrix(list(ref.PRIMARIES["BT.709"]))
    assert m[1] == pytest.approx([0.2126390, 0.7151687, 0.0721923], abs=1e-4)  # BT.709 luminance row
    assert {w: (x, y) for w, x, y in ref.spectral_locus()}[520] == (0.0743, 0.8338)
    area = {n: ref.triangle_area(list(v[:3])) for n, v in ref.PRIMARIES.items()}
    assert area["BT.709"] < area["DCI-P3 (D65)"] < area["BT.2020"]
    assert ref.nearest_primaries(list(ref.PRIMARIES["BT.2020"][:3]))[0] == "BT.2020"


def test_compare_variants_and_status():
    cmp = compare.compare(sets())
    rows = {r.id: r for r in cmp.rows}
    assert rows["gamma_2.2"].status == "identical" and len(rows["gamma_2.2"].variants) == 1
    assert rows["ycc_set_00"].status == "differs" and [v.members for v in rows["ycc_set_00"].variants] == [["a", "c"], ["b"]]
    assert rows["pq_eotf_lut0"].status == "partial" and rows["pq_eotf_lut0"].absent == ["c"]
    assert rows["gamut_panel"].max_diff == pytest.approx(0.01, abs=1e-6)
    assert rows["overdrive_grid"].max_diff > 0
    assert rows["ycc_set_00"].variant_of("b") == 1 and rows["ycc_set_00"].variant_of("zzz") is None
    fams = [r.family for r in cmp.rows]
    assert fams == sorted(fams, key=compare.FAMILY_ORDER.index)


def test_deviation_from_reference():
    ps = sets()[0]
    d = compare.deviation(ps.tables["gamma_2.2"])
    assert d["gamma 1/2.2"][0] < 1e-4 and d["sRGB OETF"][0] > 0.005
    assert compare.best_reference(ps.tables["gamma_2.4"])[0] == "gamma 1/2.4"
    assert compare.best_reference(ps.tables["degamma_2.2"])[0] == "gamma 2.2"
    assert compare.best_reference(ps.tables["pq_eotf_lut0"])[0] == "ST 2084 PQ EOTF"
    assert compare.best_reference(ps.tables["fald_identity"]) is None


def test_summary_lines_name_the_differences():
    text = " ".join(s for _, s in compare.summary(compare.compare(sets())))
    assert "ycc_set_00 has 2 variants" in text and "Firmware C lacks 2 tables" in text and "Panel primaries of Firmware A" in text
    assert all(t in ("C", "I", "U") for t, _ in compare.summary(compare.compare(sets())))


def test_matrix_delta():
    a, b = sets()[0].tables["ycc_set_00"], sets()[1].tables["ycc_set_00"]
    d = compare.matrix_delta(a, b)
    assert d[0][0] == pytest.approx(0.02) and d[1][1] == pytest.approx(-0.03) and math.isclose(d[2][2], 0)


def test_schema_validator_does_not_mutate():
    d = synth.make_set("a", "A")
    before = copy.deepcopy(d)
    schema.validate(d)
    assert d == before


def test_weak_finder_confidence_downgrades_the_summary_tag():
    docs = synth.trio()
    for t in docs[1]["tables"]:
        if t["id"] == "ycc_set_00":
            t["source"]["confidence"] = "ambiguous"
    lines = compare.summary(compare.compare([loader.from_document(d) for d in docs]))
    line = next(x for x in lines if x[1].startswith("ycc_set_00"))
    assert line[0] == "U" and "not established" in line[1]
