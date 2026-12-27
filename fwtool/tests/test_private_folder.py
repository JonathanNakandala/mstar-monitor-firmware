"""The private folder: made for its owner only, and refused where private files would leave the computer."""

import json
import os
import stat

import pytest

from fwtool import private

BAD_PLACES = ["Dropbox", "OneDrive - Work", "Google Drive", "iCloud Drive", "Nextcloud", "pCloud Drive"]


def test_the_folder_and_its_files_are_for_the_owner_only(tmp_path):
    old = os.umask(0)
    try:
        folder = private.of("desk", tmp_path / "private")
        made = folder.create("flash")
        private.write_new(made / "x", b"1")
    finally:
        os.umask(old)
    for path in (folder.root.parent, folder.root, made):
        assert stat.S_IMODE(path.stat().st_mode) == 0o700
    assert stat.S_IMODE((made / "x").stat().st_mode) == 0o600
    assert "KEEP IT PRIVATE" in (folder.root / "README.txt").read_text()


def test_a_folder_others_can_read_is_refused(tmp_path):
    (tmp_path / "open").mkdir(mode=0o755)
    (tmp_path / "open" / "desk").mkdir()
    (tmp_path / "open" / "desk").chmod(0o755)
    with pytest.raises(private.PlaceRefused, match="other users"):
        private.of("desk", tmp_path / "open").create("flash")


@pytest.mark.parametrize("name", BAD_PLACES)
def test_a_cloud_folder_is_refused(tmp_path, name):
    with pytest.raises(private.PlaceRefused, match="cloud"):
        private.of("desk", tmp_path / name / "backups")


def test_mac_cloud_places_are_refused(tmp_path):
    for place in ("Library/Mobile Documents/com~apple~CloudDocs/x", "Library/CloudStorage/Any-me/x"):
        assert "cloud" in private.place_problem(tmp_path / place, home=tmp_path)
    (tmp_path / "Library/Mobile Documents/com~apple~CloudDocs/Desktop").mkdir(parents=True)
    assert "cloud" in private.place_problem(tmp_path / "Desktop" / "x", home=tmp_path)


def test_a_git_repository_and_an_unpacked_zip_of_this_project_are_refused(tmp_path):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    (tmp_path / "zip" / "mstarfw" / "src" / "mstarfw").mkdir(parents=True)
    (tmp_path / "zip" / "fwtool").mkdir()
    for place, why in (("repo", "git repository"), ("zip", "copy of this project")):
        with pytest.raises(private.PlaceRefused, match=why):
            private.of("desk", tmp_path / place / "a" / "b")
    with pytest.raises(private.PlaceRefused, match="git repository|copy of this project"):  # a clone, or an unpacked ZIP
        private.of("desk", private.PROJECT / "backups")


def test_a_link_into_a_repository_is_followed(tmp_path):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    (tmp_path / "link").symlink_to(tmp_path / "repo")
    with pytest.raises(private.PlaceRefused, match="git repository"):
        private.of("desk", tmp_path / "link")


@pytest.mark.parametrize("label", [None, "", "Desk", "a b", "../x", "x" * 33, "unit-1234567", "deadbeef01", "my-serial", "sn-4"])
def test_labels_that_are_unsafe_or_look_like_a_serial_number(label, tmp_path):
    with pytest.raises(private.PlaceRefused):
        private.of(label, tmp_path / "private")


def test_option_then_environment_then_home(tmp_path):
    env = {private.ENV: str(tmp_path / "env")}
    assert private.base(tmp_path / "option", env) == (tmp_path / "option").resolve()
    assert private.base(None, env) == (tmp_path / "env").resolve()
    assert private.base(None, {}) == private.Path(private.DEFAULT).expanduser().resolve()


def test_nothing_is_written_over(tmp_path):
    (tmp_path / "x").write_bytes(b"old")
    with pytest.raises(FileExistsError):
        private.write_new(tmp_path / "x", b"new")
    assert (tmp_path / "x").read_bytes() == b"old"


# -- taking over an existing record folder -----------------------------------------------------------

RECORD = {"experiment": "E0", "outcome": "pass", "at": "2026-01-01T00:00:00Z", "session_sha256": "a" * 64,
          "image_sha256": "a" * 64}


def _old(tmp_path, *labels):
    old = tmp_path / "old"
    old.mkdir(exist_ok=True)
    units = [{"label": n, "family": "dell-up2718q", "jedec": "c22018", "size": 1 << 24, "records": [RECORD]} for n in labels]
    (old / "ledger.json").write_text(json.dumps({"schema": "mstarfw.ledger/1", "units": units}))
    return old


def test_records_are_copied_and_the_old_folder_stays(tmp_path):
    old, folder = _old(tmp_path, "desk"), private.of("desk", tmp_path / "private")
    before = (old / "ledger.json").read_bytes()
    (new,) = private.copy_records(old, folder)
    assert new.read_bytes() == before == (old / "ledger.json").read_bytes()
    assert stat.S_IMODE(new.stat().st_mode) == 0o600
    with pytest.raises(private.PlaceRefused, match="not replaced"):
        private.copy_records(old, folder)


@pytest.mark.parametrize("labels, why", [(("other",), "not for 'desk'"), (("desk", "other"), "more than one")])
def test_records_of_another_monitor_are_not_taken(tmp_path, labels, why):
    folder = private.of("desk", tmp_path / "private")
    with pytest.raises(private.PlaceRefused, match=why):
        private.copy_records(_old(tmp_path, *labels), folder)
    assert not folder.root.exists()
