import json
import struct

import pytest
from mstarfw.picture import loader, references as ref
from mstarfw.picture.export import cube, clf, export, icc

import synth


def ps():
    return loader.from_document(synth.make_set("a", "Firmware A"))


def test_cube_roundtrip_and_resample(tmp_path):
    g = ps().tables["gamma_2.2"]
    back = cube.read_cube_1d(cube.to_cube(g))
    assert len(back) == 64 and back == pytest.approx(list(g.values), abs=1e-7)
    pq = ps().tables["pq_eotf_lut0"]  # non-uniform inputs: resampled onto a uniform grid
    txt = cube.to_cube(pq)
    assert "LUT_1D_SIZE 1024" in txt and len(cube.read_cube_1d(txt)) == 1024
    with pytest.raises(ValueError):
        cube.read_cube_1d("LUT_1D_SIZE 3\n0 0 0\n")


def test_resample_is_exact_on_linear_data():
    out = cube.resample([0, 0.5, 1], [0, 0.5, 1], 11)
    assert out == pytest.approx([i / 10 for i in range(11)])


def test_clf_curve_and_matrix():
    s = ps()
    dim, vals = clf.read_clf_values(clf.curve_to_clf(s.tables["gamma_2.2"]))
    assert dim == (64, 1) and vals == pytest.approx(list(s.tables["gamma_2.2"].values), abs=1e-7)
    xml = clf.matrix_to_clf(s.tables["ycc_set_00"])
    dim, vals = clf.read_clf_values(xml)
    assert dim == (3, 3, 3) and vals == [1, 0, 0, 0, 1, 0, 0, 0, 1]
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml)
    assert root.tag.endswith("ProcessList") and root.attrib["compCLFversion"] == "3.0"


def test_icc_profile_structure():
    s = ps()
    blob = icc.build_profile(s.tables["gamut_srgb"], s.tables["degamma_2.2"], "test")
    info = icc.read_profile(blob)
    assert info["size"] == len(blob) and info["magic"] == "acsp" and info["class"] == "mntr" and info["space"] == "RGB " and info["pcs"] == "XYZ "
    assert info["version"] == 4 and len(blob) % 4 == 0
    assert set(info["tags"]) == {"desc", "cprt", "wtpt", "chad", "rXYZ", "gXYZ", "bXYZ", "rTRC", "gTRC", "bTRC"}
    # the three colorants add up to the D50 white of the PCS (to s15Fixed16 precision)
    total = [sum(icc.xyz_of(info["tags"][k])[i] for k in ("rXYZ", "gXYZ", "bXYZ")) for i in range(3)]
    assert total == pytest.approx(list(ref.D50_XYZ), abs=2e-4)
    n, = struct.unpack(">I", info["tags"]["rTRC"][8:12])
    assert n == 64 and info["tags"]["rTRC"] == info["tags"]["gTRC"]
    assert blob == icc.build_profile(s.tables["gamut_srgb"], s.tables["degamma_2.2"], "test")  # deterministic


def test_icc_encode_table_is_inverted_to_a_decode_curve():
    s = ps()
    dec = icc.decode_curve(s.tables["gamma_2.2"], 256)
    assert dec[128] == pytest.approx((128 / 255) ** 2.2, abs=2e-3)


def test_export_dispatch(tmp_path):
    s = ps()
    cubes = export(s, "cube", tmp_path / "c")
    assert any(p.name == "a.gamma_2.2.cube" for p in cubes) and not any("ycc_set" in p.name for p in cubes)
    clfs = export(s, "clf", tmp_path / "l", ids={"ycc_set_00", "gamma_2.2"})
    assert {p.name for p in clfs} == {"a.ycc_set_00.clf", "a.gamma_2.2.clf"}
    iccs = export(s, "icc", tmp_path / "i")
    assert {p.name for p in iccs} == {"a.gamut_srgb.degamma_2.2.icc", "a.gamut_panel.degamma_2.2.icc"}
    with pytest.raises(ValueError):
        export(s, "icc", tmp_path / "i2", trc="nope")


def test_json_export_roundtrips_to_identical_tables(tmp_path):
    s = ps()
    (path,) = export(s, "json", tmp_path)
    again = loader.load(path)
    assert again.tables.keys() == s.tables.keys()
    assert all(again.tables[k].raw == s.tables[k].raw and again.tables[k].shape == s.tables[k].shape for k in s.tables)
    assert json.loads(path.read_text())["kind"] == "picture-viewer.picture_set"
