"""Foreign-family fingerprints and `identify --archive` on synthetic packages (no vendor bytes)."""

import csv
import hashlib
import io
import json
import zipfile

from typer.testing import CliRunner

from mstarfw import synthetic
from mstarfw.cli import app
from mstarfw.image import archive, identify

runner = CliRunner()


def rtd(model=b"ES07E91", ver=b"V1.0.7"):
    return bytes(300) + b"RTD2739LUF-M32E\0" + bytes(16) + ver + bytes(40) + model + bytes(50)


def fresco():
    return bytes(0x5002) + b"DS0523010000" + bytes(2) + b"ES07E2D" + bytes(200) + b"Fresco Logic Inc. Panther 01.00 " + bytes(20)


def test_fingerprints():
    r = identify.identify(rtd())
    assert r.kind == "unknown" and r.details["fingerprint"]["family"] == "realtek-rtd2739"
    assert r.details["fingerprint"]["version"] == "V1.0.7" and r.details["fingerprint"]["parsed"] is False
    f = identify.identify(fresco()).details["fingerprint"]
    assert f["family"] == "8051-fresco-logic" and f["model"] == "ES07E2D" and f["parsed"] is False
    assert "fingerprint" not in identify.identify(bytes(100)).details


def test_zip_without_bin_is_a_named_updater():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("tool.exe", b"MZ" + bytes(10))
        z.writestr("instructions.pdf", b"%PDF")
    r = identify.identify(buf.getvalue())
    assert r.kind == "zip" and r.details["inner"]["family"] == "usb-updater" and r.details["inner"]["parsed"] is False


def make_archive(tmp_path):
    root = tmp_path / "arch"
    (root / "downloads/x").mkdir(parents=True)
    files = {
        "downloads/x/mstar_fw_108.zip": synthetic.build_image(),
        "downloads/x/black_es07e91_fw_1007.zip": rtd(),
        "downloads/x/black_27_fw_005.zip": fresco(),
    }
    rows = []
    for rel, payload in files.items():
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("fw.bin", payload)
        (root / rel).write_bytes(buf.getvalue())
        rows.append({"models": "M", "component": "scaler", "version": "1007" if "e91" in rel else "v1", "local_path": rel, "size_bytes": len(buf.getvalue()),
                     "sha256": hashlib.sha256(buf.getvalue()).hexdigest(), "vendor_sha256": "", "vendor_hash_match": "unpublished"})
    # a corrupted entry: manifest hash does not match
    rows[2]["sha256"] = "0" * 64
    with (root / "MANIFEST.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return root


def test_archive_triage(tmp_path):
    rows = {r["path"].split("/")[-1]: r for r in archive.triage(make_archive(tmp_path))}
    assert rows["mstar_fw_108.zip"]["family"] == "mstar-image" and rows["mstar_fw_108.zip"]["verified"] is True
    assert rows["mstar_fw_108.zip"]["image_checks"] == "ok"
    r = rows["black_es07e91_fw_1007.zip"]
    assert r["family"] == "realtek-rtd2739" and r["version"] == "V1.0.7" and r["parsed"] is False and not r["version_mismatch"]
    bad = rows["black_27_fw_005.zip"]
    assert bad["family"] == "8051-fresco-logic" and bad["verified"] is False
    text = archive.render(list(rows.values()))
    assert "not parsed" in text and "format is not read" in text


def test_archive_cli(tmp_path):
    root = make_archive(tmp_path)
    r = runner.invoke(app, ["identify", "--archive", str(root)])
    assert r.exit_code == 0 and "realtek-rtd2739" in r.output and "3 packages" in r.output
    j = json.loads(runner.invoke(app, ["identify", "--archive", str(root), "--json"]).output)["data"]["items"]
    assert len(j) == 3
    assert runner.invoke(app, ["identify"]).exit_code == 2
