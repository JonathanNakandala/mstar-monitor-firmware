"""`mstarfw publish-check`: synthetic tracked files in a temporary git repository; no real firmware."""

from __future__ import annotations

import json
import os
import subprocess

import pytest
from typer.testing import CliRunner

from mstarfw.cli import app
from mstarfw.image import publishcheck

runner = CliRunner()
SHA = "ab12" * 16


def put(root, rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data if isinstance(data, bytes) else data.encode())


def add(repo, rel, data):
    put(repo, rel, data)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)


@pytest.fixture()
def repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    put(tmp_path, "README.md", "plain text\n")
    put(tmp_path, "firmware-library/monitors.json", json.dumps({"sha256": SHA}))
    put(tmp_path, "firmware-library/.gitignore", "*.bin\n")
    put(tmp_path, "notes.md", f"| base | sha256 {SHA} |\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    return tmp_path


def run(repo, *a):
    r = runner.invoke(app, ["publish-check", "--repo", str(repo), "--json", *a])
    return r.exit_code, json.loads(r.stdout)


def test_clean_repo_passes(repo):
    code, doc = run(repo)
    assert code == 0 and doc["data"]["findings"] == [] and doc["data"]["checked"] == 4


def test_binary_extension_library_image_entropy_and_hex(repo):
    add(repo, "dump/backup.bin", b"\x00" * 16)
    add(repo, "firmware-library/mstar/x/y/image.dat", b"\x00" * 16)
    add(repo, "firmware-library/mstar/x/y/blob", b"\x01" * 16)
    add(repo, "data/random.dat2", os.urandom(80 * 1024))
    add(repo, "doc.md", "key: " + "ab12" * 10 + "\n")  # 40 hex, no hash word
    add(repo, "doc2.md", f"the value {SHA}\n")  # 64 hex without a hash word
    code, doc = run(repo)
    got = {(f["path"], f["rule"]) for f in doc["data"]["findings"]}
    assert code == 1
    assert ("dump/backup.bin", "binary-extension") in got and ("firmware-library/mstar/x/y/image.dat", "binary-extension") in got
    assert ("firmware-library/mstar/x/y/blob", "library-image") in got and ("data/random.dat2", "high-entropy") in got
    assert ("doc.md", "hex-run") in got and ("doc2.md", "hex-run") in got
    assert not any(p in ("README.md", "notes.md", "firmware-library/monitors.json") for p, _ in got)


def test_allowlist_and_no_content_in_output(repo):
    add(repo, "tests/fixtures/synthetic.bin", b"\x00" * 16)
    (repo / "publish_allowlist.txt").write_text("# synthetic\ntests/fixtures/*.bin\n")
    code, doc = run(repo)
    assert code == 0 and doc["data"]["findings"] == []
    add(repo, "k.md", "secret " + "cd12" * 10 + "\n")
    code, _ = run(repo)
    r = runner.invoke(app, ["publish-check", "--repo", str(repo)])
    assert code == 1 and "cd12cd12" not in r.stdout


def test_not_a_git_repo_is_an_input_error(tmp_path):
    r = runner.invoke(app, ["publish-check", "--repo", str(tmp_path), "--json"])
    assert r.exit_code == 3


def test_entropy_helper():
    assert publishcheck.entropy(b"") == 0 and publishcheck.entropy(bytes(range(256)) * 4) == pytest.approx(8.0)


def sha_of(data):
    import hashlib
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def reviewed(repo, rel, text, rules="hex-run", reason="synthetic fixture holding a plain run"):
    """Write publish_reviewed.tsv pinning `rel` at its current content."""
    (repo / "publish_reviewed.tsv").write_text(f"# reviewed\npath\trules\tsha256\treason\n{rel}\t{rules}\t{sha_of((repo / rel).read_bytes())}\t{reason}\n")


def test_rule_false_positives_are_not_flagged(repo):
    add(repo, "map.txt", "[" + "BBBBDDAAAARRRRPPPPCCCCEEEEFFFFABCDEF" + "] legend\n")  # letters only: a map bar
    add(repo, "url.md", "see https://example.invalid/blob/" + "1a2b3c4d5e" * 4 + "/file.c\n")  # git commit id in a URL
    add(repo, "table.md", f"| name | sha256 |\n|---|---|\n| a | {SHA} |\n| b | {SHA} |\n")  # header names the hash
    add(repo, "list.json", '{"children": [\n"' + "ab12" * 10 + '",\n"' + "cd34" * 10 + '"\n]}\n')  # array named by the line above
    add(repo, "sums.tsv", f"file\tsha256\n{SHA}\tx.bin\n")
    code, doc = run(repo)
    assert code == 0, doc["data"]["findings"]


def test_rule_still_flags_unlabelled_runs(repo):
    add(repo, "a.md", "| name | size |\n|---|---|\n| a | " + SHA + " |\n")  # table that does not name a hash
    add(repo, "b.md", "ref https://example.invalid/x " + "ab12" * 20 + "\n")  # 80 hex in a URL line: not a commit id
    add(repo, "c.md", "words\n" + "ab12" * 8 + "ab1\n")  # 35 hex, no hash word
    code, doc = run(repo)
    assert code == 1 and {f["path"] for f in doc["data"]["findings"]} == {"a.md", "b.md", "c.md"}


def test_reviewed_exception_suppresses_pins_and_goes_stale(repo):
    add(repo, "doc.md", "value " + "ab12" * 10 + "\n")
    reviewed(repo, "doc.md", "")
    code, doc = run(repo)
    d = doc["data"]
    assert code == 0 and d["gate"] == "pass" and d["findings"] == [] and d["allowed"][0]["path"] == "doc.md" and d["allowed"][0]["reason"]
    add(repo, "doc.md", "value " + "ab12" * 10 + " and more\n")  # content changed after review
    code, doc = run(repo)
    assert code == 1 and {f["rule"] for f in doc["data"]["findings"]} == {"allowlist-stale", "hex-run"}
    assert doc["data"]["by_rule"] == {"allowlist-stale": 1, "hex-run": 1} and doc["data"]["gate"] == "fail"


def test_reviewed_exception_covers_only_its_rules_and_reports_unused(repo):
    add(repo, "x/blob.bin", b"\x00" * 16)
    reviewed(repo, "x/blob.bin", "", rules="hex-run")  # does not name binary-extension
    code, doc = run(repo)
    assert code == 1 and [f["rule"] for f in doc["data"]["findings"]] == ["binary-extension"] and doc["data"]["unused_allowlist"] == ["x/blob.bin"]


@pytest.mark.parametrize("line", ["a*.md\thex-run\t" + "0" * 64 + "\tglob entries are refused", "a.md\tnope\t" + "0" * 64 + "\tunknown rule name here",
                                  "a.md\thex-run\t" + "0" * 64 + "\t", "a.md\thex-run\tabc\tbad pin for the file", "a.md\thex-run"])
def test_malformed_reviewed_entries_are_input_errors(repo, line):
    (repo / "publish_reviewed.tsv").write_text(line + "\n")
    r = runner.invoke(app, ["publish-check", "--repo", str(repo), "--json"])
    assert r.exit_code == 3


def test_reviewed_duplicate_path_is_an_input_error(repo):
    e = "a.md\thex-run\t" + "0" * 64 + "\tfirst reason is long enough"
    (repo / "publish_reviewed.tsv").write_text(e + "\n" + e + "\n")
    assert runner.invoke(app, ["publish-check", "--repo", str(repo), "--json"]).exit_code == 3


def test_gate_exit_codes_and_quiet(repo):
    assert runner.invoke(app, ["publish-check", "--repo", str(repo), "--quiet"]).exit_code == 0
    add(repo, "k.md", "k " + "ab12" * 10 + "\n")
    r = runner.invoke(app, ["publish-check", "--repo", str(repo), "--quiet"])
    assert r.exit_code == 1 and r.stdout.strip() == ""


def test_declared_digest_keys_and_columns_are_not_flagged(repo):
    add(repo, "ledger.json", json.dumps({"rows": [{"artifact": SHA, "artifact_path": "x.tsv"}, {"body_sha256": SHA}, {"tiers_file_hash": SHA}]}, indent=1))
    add(repo, "ledger.tsv", f"# comment line\nfunction\tstate\tbody_sha256\naddr\tpass\t{SHA}\n")
    add(repo, "consts.py", f'DELL_SHA256 = "{SHA}"\nother_digest: "{SHA}"\n')
    add(repo, "commit.md", "| commit | `" + "6532c215" * 5 + "` |\nllvm pin " + "1a2b3c4d" * 5 + "\ngit: " + "ab12" * 10 + "\n")
    code, doc = run(repo)
    assert code == 0, doc["data"]["findings"]


def test_declared_digest_rule_still_flags_real_byte_runs(repo):
    run66 = "ab12" * 16 + "cd"  # 66 hex under a digest-looking key: not a 64 character digest
    add(repo, "a.json", json.dumps({"artifact": run66}))
    add(repo, "b.json", json.dumps({"sha256": "ab12" * 20}))  # 80 hex under a hash key, never a bare 64 value
    add(repo, "c.tsv", f"function\tname\tbytes\nf\t{SHA}\t{SHA}\n")  # 64 hex under columns not named like a digest
    add(repo, "d.json", json.dumps({"note": SHA}))  # 64 hex under an ordinary key
    add(repo, "g.py", f'DELL_FULL = "{SHA}"\n')  # a constant not named like a digest
    add(repo, "e.md", "code bytes " + "ab12" * 10 + "\n")  # 40 hex with no commit wording
    add(repo, "f.tsv", f"function\tbody_sha256\nf\t{SHA}{SHA[:10]}\n")  # longer than 64 in a digest column
    code, doc = run(repo)
    assert code == 1 and {f["path"] for f in doc["data"]["findings"]} == {"a.json", "b.json", "c.tsv", "d.json", "e.md", "f.tsv", "g.py"}
    # the column rule on its own: only the cell under a digest-named header qualifies
    line = f"f\t{SHA}\t{SHA}"
    m = list(publishcheck.HEX_RUN.finditer(line))
    assert [publishcheck._declared_digest(line, x, ["function", "body_sha256", "bytes"]) for x in m] == [True, False]


def test_mixed_file_flags_only_the_real_run(repo):
    mixed = json.dumps({"artifact": SHA, "body_sha256": SHA}, indent=1).replace("}", ',\n "payload": "' + "ab12" * 17 + '"\n}')
    add(repo, "mixed.json", mixed)
    code, doc = run(repo)
    assert code == 1 and [(f["path"], f["detail"][:6]) for f in doc["data"]["findings"]] == [("mixed.json", "1 run(")]


# ---- HDCP key-shape scan, tripwire and anchor-cap. Every key-shaped input is built at run time from a seeded
# generator; no key-shaped literal and no real key byte exists in this file.

import base64  # noqa: E402
import random  # noqa: E402

from mstarfw.image import hdcpscan  # noqa: E402


def fake(n, seed=1):
    """n random-looking bytes (synthetic, deliberately fake)."""
    rng = random.Random(seed)
    return bytes(rng.randrange(256) for _ in range(n))


def kinds(doc):
    return {(f["path"], f["rule"]) for f in doc["data"]["findings"]}


@pytest.mark.parametrize("n", sorted(hdcpscan.BLOCK_SIZES))
def test_shape_flags_each_key_length_as_plain_hex(repo, n):
    add(repo, "notes/blob.md", "see\n" + fake(n).hex() + "\n")
    code, doc = run(repo)
    f = [x for x in doc["data"]["findings"] if x["rule"] == "hdcp-shape"]
    assert code == 1 and len(f) == 1 and f[0]["path"] == "notes/blob.md" and f[0]["line"] == 2 and f"{n} bytes" in f[0]["detail"]


@pytest.mark.parametrize("spell", ["spaced", "colon", "c0x", "escaped", "dump", "upper"])
def test_shape_flags_byte_spellings(repo, spell):
    b = fake(289, 2)
    text = {"spaced": " ".join(f"{x:02x}" for x in b), "colon": ":".join(f"{x:02x}" for x in b), "c0x": "unsigned char t[] = {" + ", ".join(f"0x{x:02x}" for x in b) + "};",
            "escaped": '"' + "".join(f"\\x{x:02x}" for x in b) + '"', "upper": b.hex().upper(),
            "dump": "\n".join(f"{i:08x}  " + " ".join(f"{x:02x}" for x in b[i:i + 16]) for i in range(0, len(b), 16))}[spell]
    add(repo, "notes/spelled.txt", text + "\n")
    code, doc = run(repo)
    assert ("notes/spelled.txt", "hdcp-shape") in kinds(doc), doc["data"]["findings"]


def test_shape_flags_base64_and_pem_like(repo):
    b64 = base64.b64encode(fake(289, 3)).decode()
    add(repo, "a.md", "blob: " + b64 + "\n")
    add(repo, "b.txt", "\n".join([b64[i:i + 64] for i in range(0, len(b64), 64)]) + "\n")
    code, doc = run(repo)
    assert {("a.md", "hdcp-shape"), ("b.txt", "hdcp-shape")} <= kinds(doc)


def test_shape_flags_ksv_and_device_key_tables(repo):
    rng = random.Random(4)
    add(repo, "ksv.txt", "\n".join(f"{i:02d} " + "".join(f"{rng.randrange(256):02x}" for _ in range(5)) + "x" for i in range(40)) + "\n")
    add(repo, "dev.txt", "\n".join("".join(f"{rng.randrange(256):02x}" for _ in range(7)) for _ in range(40)) + "\n")
    code, doc = run(repo)
    assert {("ksv.txt", "hdcp-shape"), ("dev.txt", "hdcp-shape")} <= kinds(doc)
    assert all("40 rows" in f["detail"] for f in doc["data"]["findings"] if f["rule"] == "hdcp-shape")


def test_lc128_needs_context_and_a_key_like_shape(repo):
    h = fake(16, 5).hex()
    add(repo, "plain.md", f"value {h}\n")  # 32 hex with no key word: any md5
    add(repo, "ctx.md", f"lc128 = {h}\n")
    add(repo, "hashed.md", f"lc128 md5 {h}\n")
    add(repo, "flat.md", "lc128 = " + "00" * 16 + "\n")
    code, doc = run(repo)
    assert {p for p, r in kinds(doc) if r == "hdcp-shape"} == {"ctx.md"}


def test_shape_negatives(repo):
    add(repo, "wrong_len.md", fake(290, 6).hex() + "\n")  # not a key structure length (and flagged by hex-run, not by the shape rule)
    add(repo, "flat.md", "00" * 289 + "\n")  # right length, not key-like
    add(repo, "pattern.md", ("ab12" * 100)[:578] + "\n")  # repeating pattern
    add(repo, "hashes.tsv", "name\tsha256\n" + "\n".join(f"f{i}\t" + fake(32, 100 + i).hex() for i in range(10)) + "\n")  # ten sha256 rows = 320 bytes
    add(repo, "prose.md", "A line of ordinary prose with no bytes at all, " * 30 + "\n")
    add(repo, "dec.txt", "\n".join(str(1000000000 + i) for i in range(60)) + "\n")  # decimal column
    code, doc = run(repo)
    assert {p for p, r in kinds(doc) if r == "hdcp-shape"} == set(), doc["data"]["findings"]


def test_shape_output_never_contains_the_match(repo):
    b = fake(289, 7)
    forms = {"hex": b.hex(), "b64": base64.b64encode(b).decode(), "esc": "".join(f"\\x{x:02x}" for x in b)}
    for k, v in forms.items():
        add(repo, f"leak_{k}.md", f"key {v}\n")
    for argv in (["--json"], [], ["--format", "json"]):
        r = runner.invoke(app, ["publish-check", "--repo", str(repo), *argv])
        assert r.exit_code == 1
        out = r.stdout + (r.stderr if r.stderr_bytes is not None else "")
        for v in forms.values():
            assert v not in out and v[:24] not in out and v[-24:] not in out
    r = runner.invoke(app, ["publish-check", "--repo", str(repo), "--out", str(repo / "report.json"), "--json"])
    assert all(v[:24] not in (repo / "report.json").read_text() for v in forms.values())


def test_tripwire_name_and_size(repo):
    add(repo, "x/hdcp_dump.bin", fake(289, 8))  # also a binary-extension finding
    add(repo, "x/ksv_list.txt", fake(284, 9)[:284])  # raw size in the set
    add(repo, "x/lc128.txt", "a" * 32 + "\n")  # hex-encoded 16 bytes with a newline = 33
    add(repo, "x/keys.dat3", b"\0" * 1000)  # key name, size not in the set
    add(repo, "x/monkey.txt", b"\0" * 289)  # the word key inside a longer word is not a key name
    add(repo, "x/readme.txt", b"\0" * 289)  # size in the set, name is not
    code, doc = run(repo)
    wire = {p for p, r in kinds(doc) if r == "hdcp-tripwire"}
    assert wire == {"x/hdcp_dump.bin", "x/ksv_list.txt", "x/lc128.txt"}


def test_tripwire_secure_dir_is_name_only_and_never_opened(repo, monkeypatch):
    add(repo, "boot/secure/anything.txt", "plain text\n")
    add(repo, "other/Secure/other.md", "plain text\n")
    add(repo, "boot/secured/fine.md", "plain text\n")
    opened = []
    real = type(repo).read_bytes
    monkeypatch.setattr(type(repo), "read_bytes", lambda self: (opened.append(str(self)), real(self))[1])
    res = publishcheck.run_full(repo)
    assert {(f.path, f.rule) for f in res.findings} == {("boot/secure/anything.txt", "hdcp-tripwire"), ("other/Secure/other.md", "hdcp-tripwire")}
    assert not any("/secure/" in p.lower() for p in opened)


def test_reviewed_pin_exempts_shape_but_goes_stale(repo):
    add(repo, "doc.md", "see\n" + fake(280, 10).hex() + "\n")
    reviewed(repo, "doc.md", "", rules="hdcp-shape,hex-run")
    code, doc = run(repo)
    assert code == 0 and doc["data"]["allowed"][0]["path"] == "doc.md"
    add(repo, "doc.md", "see\n" + fake(280, 10).hex() + "\nmore\n")
    code, doc = run(repo)
    assert code == 1 and "allowlist-stale" in {f["rule"] for f in doc["data"]["findings"]}


def test_untracked_file_about_to_be_tracked_is_scanned(repo):
    put(repo, "new/untracked.md", "k\n" + fake(304, 11).hex() + "\n")  # not git added
    put(repo, "new/hdcp_key.txt", b"\0" * 289)
    code, doc = run(repo)
    assert {("new/untracked.md", "hdcp-shape"), ("new/hdcp_key.txt", "hdcp-tripwire")} <= kinds(doc)
    assert doc["data"]["checked"] == 4  # candidates are not counted as tracked files


def test_scanner_and_its_tests_do_not_trip_the_scanner():
    from pathlib import Path
    for p in (Path(hdcpscan.__file__), Path(publishcheck.__file__), Path(__file__)):
        assert hdcpscan.scan_text(p.read_text(encoding="utf-8")) == [], p.name
    assert hdcpscan.tripwire("mstarfw/src/mstarfw/image/hdcpscan.py", 9000) is None


def test_anchor_cap_runs_inside_publish_check(repo):
    long_old = " ".join(f"{x:02x}" for x in fake(40, 12))
    add(repo, "mstarfw/patches/p.toml", f'[[patch]]\nold = "{long_old}"\n')
    add(repo, "mstarfw/patches/ok.toml", '[[patch]]\nold = "00 11 22 33"\n')
    code, doc = run(repo)
    f = [x for x in doc["data"]["findings"] if x["rule"] == "anchor-cap"]
    assert code == 1 and [x["path"] for x in f] == ["mstarfw/patches/p.toml"] and "40 bytes, cap 32" in f[0]["detail"] and long_old not in json.dumps(doc)
    add(repo, "mstarfw/patches/bad.toml", "not = = toml\n")
    code, doc = run(repo)
    assert ("mstarfw/patches/bad.toml", "anchor-cap") in kinds(doc)
